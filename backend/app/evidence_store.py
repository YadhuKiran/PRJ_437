"""Encrypted evidence storage.

Design:
  * Evidence bytes are encrypted with AES-256-GCM before they touch disk.
  * A per-object key is derived from the key-encryption key (KEK) with HKDF,
    so the KEK never leaves the process and no key material is stored in the
    database.
  * The SHA-256 stored in the database is of the ORIGINAL plaintext, so an
    integrity check detects any change to the stored ciphertext or key.
  * Files are named by evidence UUID, never by user-supplied filenames, so
    path traversal and filename collisions are impossible.
  * Redaction re-encodes a copy of the image with opaque rectangles burned
    into the pixels; the original blob is never modified and is preserved.

The object store is a local directory by default; production should point an
S3 adapter at the same interface (`save`/`load`) without changing callers.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import socket
import struct
import tempfile
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import config

try:  # Pillow is required only for image redaction.
    from PIL import Image, ImageDraw
except Exception:  # pragma: no cover - import guard
    Image = None
    ImageDraw = None

try:  # PyMuPDF is required only for PDF redaction.
    import fitz
except Exception:  # pragma: no cover - import guard
    fitz = None

MAGIC = b"SVREV1"
NONCE_LEN = 12
_HKDF_SALT = b"safereport-evidence"
_warned_dev_key = False


class EvidenceError(ValueError):
    """Client-correctable evidence error (maps to HTTP 400/415)."""


# --------------------------------------------------------------------------
# Key handling
# --------------------------------------------------------------------------
def _decode_kek(raw: str) -> bytes:
    raw = (raw or "").strip()
    # Hex (64 chars) first, then standard/url-safe base64.
    if len(raw) == 64:
        try:
            return bytes.fromhex(raw)
        except ValueError:
            pass
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            key = decoder(raw + "=" * (-len(raw) % 4))
            if len(key) == 32:
                return key
        except (binascii.Error, ValueError):
            continue
    raise EvidenceError("EVIDENCE_KEK must be a 32-byte key encoded as hex or base64")


def _kek() -> bytes:
    global _warned_dev_key
    if config.EVIDENCE_KEK:
        return _decode_kek(config.EVIDENCE_KEK)
    # Development/demo fallback: derive from JWT_SECRET so restarts can still
    # decrypt. Production startup refuses to boot without a real EVIDENCE_KEK.
    if not _warned_dev_key:
        print(
            "WARN: EVIDENCE_KEK is unset; deriving a development key from JWT_SECRET. "
            "Set EVIDENCE_KEK in production."
        )
        _warned_dev_key = True
    hkdf = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=_HKDF_SALT, info=b"dev-kek"
    )
    return hkdf.derive((config.JWT_SECRET or "dev-only-secret-change-me").encode())


def _object_key(evidence_id: uuid.UUID | str) -> bytes:
    info = f"evidence:{evidence_id}".encode()
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=_HKDF_SALT, info=info)
    return hkdf.derive(_kek())


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
_EXT_MIME = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "webp": "image/webp",
    "pdf": "application/pdf",
    "mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
    "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "ogg": "audio/ogg",
    "txt": "text/plain", "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_MAGIC_SNIFF = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"%PDF-", "application/pdf"),
    (b"\x1aE\xdf\xa3", "video/webm"),
    (b"ID3", "audio/mpeg"),
]


def _sniff_mime(data: bytes) -> str | None:
    for sig, mime in _MAGIC_SNIFF:
        if data.startswith(sig):
            return mime
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    if data.startswith(b"PK\x03\x04"):
        return "application/zip"  # docx/xlsx containers
    return None


def _category(mime: str) -> str:
    return (mime or "").split("/", 1)[0]


def validate_upload(filename: str, declared_mime: str, data: bytes) -> tuple[str, str]:
    """Return (extension, normalized_mime) or raise EvidenceError."""
    if not data:
        raise EvidenceError("The uploaded file is empty")
    if len(data) > config.EVIDENCE_MAX_BYTES:
        raise EvidenceError(
            f"File is too large ({len(data)} bytes); the limit is {config.EVIDENCE_MAX_BYTES} bytes"
        )
    ext = (Path(filename or "").suffix or "").lstrip(".").lower()
    if ext not in _EXT_MIME:
        raise EvidenceError(
            "Unsupported file type. Allowed: " + ", ".join(sorted(_EXT_MIME))
        )
    declared = (declared_mime or "").split(";", 1)[0].strip().lower()
    expected = _EXT_MIME[ext]
    if declared and declared not in (expected, "application/octet-stream"):
        raise EvidenceError("Declared content type does not match the file extension")
    detected = _sniff_mime(data)
    if detected:
        # Compare coarse categories so image/jpeg vs image/jpg variants match.
        # MP4 and M4A share the ISO-BMFF `ftyp` box, so allow that pairing.
        m4a_pair = detected == "video/mp4" and expected == "audio/mp4"
        if not m4a_pair and _category(detected) != _category(expected) and detected != expected:
            raise EvidenceError(
                "The file contents do not match the declared file type"
            )
        mime = detected if detected != "application/zip" else expected
        if m4a_pair:
            mime = "audio/mp4"
    else:
        mime = expected
    return ext, mime


# --------------------------------------------------------------------------
# Storage (local directory by default; optional S3-compatible bucket)
# --------------------------------------------------------------------------
def _local_path(evidence_id: uuid.UUID | str) -> Path:
    root = Path(config.EVIDENCE_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{evidence_id}.bin"


def _s3_client():
    try:
        import boto3  # optional dependency, only required for S3 storage
    except Exception as exc:  # pragma: no cover - depends on deployment
        raise EvidenceError(
            "S3 storage is configured but boto3 is not installed (pip install boto3)"
        ) from exc
    return boto3.client("s3")


def _s3_key(storage_key: str) -> str:
    prefix = (config.EVIDENCE_S3_PREFIX or "").strip("/")
    return f"{prefix}/{storage_key}" if prefix else storage_key


def _write_blob(evidence_id: uuid.UUID | str, storage_key: str, blob: bytes) -> None:
    if config.EVIDENCE_S3_BUCKET:
        _s3_client().put_object(
            Bucket=config.EVIDENCE_S3_BUCKET, Key=_s3_key(storage_key), Body=blob
        )
        return
    dest = _local_path(evidence_id)
    tmp = dest.with_suffix(".tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(blob)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_blob(evidence_id: uuid.UUID | str, storage_key: str) -> bytes:
    if config.EVIDENCE_S3_BUCKET:
        try:
            obj = _s3_client().get_object(
                Bucket=config.EVIDENCE_S3_BUCKET, Key=_s3_key(storage_key)
            )
            return obj["Body"].read()
        except Exception as exc:  # pragma: no cover - depends on deployment
            raise EvidenceError("Evidence blob could not be read from S3") from exc
    dest = _local_path(evidence_id)
    if not dest.is_file():
        raise EvidenceError("Evidence blob is missing from storage")
    return dest.read_bytes()


def _decrypt(evidence_id: uuid.UUID | str, blob: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + NONCE_LEN:
        raise EvidenceError("Evidence blob is malformed")
    nonce = blob[len(MAGIC):len(MAGIC) + NONCE_LEN]
    ciphertext = blob[len(MAGIC) + NONCE_LEN:]
    try:
        return AESGCM(_object_key(evidence_id)).decrypt(nonce, ciphertext, MAGIC)
    except Exception as exc:  # InvalidTag etc.
        raise EvidenceError("Evidence could not be decrypted (integrity failure)") from exc


def save(evidence_id: uuid.UUID | str, data: bytes) -> tuple[str, str]:
    """Encrypt and persist `data`. Returns (storage_key, sha256_of_plaintext)."""
    digest = hashlib.sha256(data).hexdigest()
    key = _object_key(evidence_id)
    nonce = os.urandom(NONCE_LEN)
    ciphertext = AESGCM(key).encrypt(nonce, data, MAGIC)
    blob = MAGIC + nonce + ciphertext
    storage_key = f"{evidence_id}.bin"
    _write_blob(evidence_id, storage_key, blob)
    return storage_key, digest


def load(evidence_id: uuid.UUID | str, expected_sha256: str) -> bytes:
    """Decrypt a blob and verify its SHA-256. Raises EvidenceError on mismatch."""
    plaintext = _decrypt(evidence_id, _read_blob(evidence_id, f"{evidence_id}.bin"))
    observed = hashlib.sha256(plaintext).hexdigest()
    if expected_sha256 and observed != expected_sha256:
        raise EvidenceError("Evidence integrity check failed: SHA-256 mismatch")
    return plaintext


def materialize(evidence_id: uuid.UUID | str, expected_sha256: str) -> Path:
    """Decrypt + verify to a private temp file for streaming; caller deletes it.

    The integrity check completes before any bytes are served, so a tampered
    blob is never streamed to a client.
    """
    plaintext = load(evidence_id, expected_sha256)
    fd, path = tempfile.mkstemp(prefix="srev-", suffix=".bin")
    with os.fdopen(fd, "wb") as fh:
        fh.write(plaintext)
    return Path(path)


def verify(evidence_id: uuid.UUID | str, expected_sha256: str) -> tuple[bool, str]:
    """Return (ok, observed_sha256). Never raises on a mismatch."""
    try:
        plaintext = load(evidence_id, expected_sha256="")
    except EvidenceError:
        return False, ""
    observed = hashlib.sha256(plaintext).hexdigest()
    return observed == expected_sha256, observed


# --------------------------------------------------------------------------
# Malware scanning
# --------------------------------------------------------------------------
_EICAR = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)


def _clamd_scan(data: bytes) -> None:
    host, port = config.CLAMAV_HOST, config.CLAMAV_PORT
    try:
        with socket.create_connection((host, port), timeout=5) as sock:
            sock.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), 65536):
                chunk = data[start:start + 65536]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            resp = b""
            while True:
                part = sock.recv(4096)
                if not part:
                    break
                resp += part
                if b"\0" in part:
                    break
    except OSError as exc:
        # Fail closed: if a scanner is configured but unreachable, do not
        # silently accept an unscanned upload.
        raise EvidenceError("Malware scanner is unavailable; upload refused") from exc
    if b"FOUND" in resp:
        raise EvidenceError("Upload rejected: malware detected")


def scan_bytes(data: bytes) -> None:
    """Built-in EICAR detection always runs; optional ClamAV when enabled."""
    if _EICAR in data:
        raise EvidenceError("Upload rejected: malware signature detected")
    if config.MALWARE_SCAN_ENABLED and config.CLAMAV_HOST:
        _clamd_scan(data)


# --------------------------------------------------------------------------
# Irreversible redaction (images and PDFs)
# --------------------------------------------------------------------------
_PII_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),  # email
    re.compile(r"(?<!\d)(?:\+?\d[\d\s\-]{7,}\d)(?!\d)"),             # phone-like
    re.compile(r"(?<!\d)\d{12}(?!\d)"),                              # 12-digit ID
]


def redact_image(data: bytes, regions: list[dict], mime: str) -> bytes:
    """Burn opaque rectangles into a COPY of the image and return PNG bytes.

    The rectangle coordinates come from the human reviewer; this function does
    not guess what is sensitive. The output is a freshly encoded raster, so the
    removed pixels are not recoverable from the returned file.
    """
    if Image is None or ImageDraw is None:  # pragma: no cover
        raise EvidenceError("Image redaction is unavailable on this server")
    if not mime.startswith("image/"):
        raise EvidenceError("Only images can be redacted with this function")
    if not regions:
        raise EvidenceError("At least one redaction region is required")
    import io

    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:
        raise EvidenceError("The image could not be opened for redaction") from exc
    draw = ImageDraw.Draw(img)
    width, height = img.size
    cleaned = []
    for region in regions:
        try:
            x = int(region["x"]); y = int(region["y"])
            w = int(region["w"]); h = int(region["h"])
        except (KeyError, TypeError, ValueError) as exc:
            raise EvidenceError("Each region needs integer x, y, w, h") from exc
        if w <= 0 or h <= 0:
            raise EvidenceError("Region width and height must be positive")
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(width, x + w), min(height, y + h)
        if x1 <= x0 or y1 <= y0:
            continue
        draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=(0, 0, 0))
        cleaned.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
    if not cleaned:
        raise EvidenceError("All redaction regions fell outside the image")
    out = io.BytesIO()
    img.save(out, format="PNG")  # re-encoded raster: removed pixels are gone
    return out.getvalue()


def redact_pdf(data: bytes, regions: list[dict], redact_pii: bool) -> bytes:
    """Apply true PDF redactions (content removed, not covered) to a copy.

    PII detection searches the document's text spans for emails, phone-like
    numbers and 12-digit identifiers. Manual regions are PDF points with an
    optional 1-based `page` (default 1).
    """
    if fitz is None:  # pragma: no cover
        raise EvidenceError("PDF redaction is unavailable on this server")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise EvidenceError("The PDF could not be opened for redaction") from exc

    added = 0
    if redact_pii:
        for page in doc:
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = span.get("text", "") or ""
                        if any(p.search(text) for p in _PII_PATTERNS):
                            page.add_redact_annot(span["bbox"], fill=(0, 0, 0))
                            added += 1

    for region in regions:
        try:
            page_no = int(region.get("page", 1))
            x = float(region["x"]); y = float(region["y"])
            w = float(region["w"]); h = float(region["h"])
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise EvidenceError(
                "Each PDF region needs numeric x, y, w, h and an optional page"
            ) from exc
        if page_no < 1 or page_no > len(doc):
            raise EvidenceError("Redaction page is out of range")
        if w <= 0 or h <= 0:
            raise EvidenceError("Region width and height must be positive")
        doc[page_no - 1].add_redact_annot(fitz.Rect(x, y, x + w, y + h), fill=(0, 0, 0))
        added += 1

    if added == 0:
        raise EvidenceError("No PII matches or manual regions were found to redact")

    for page in doc:
        try:
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        except Exception:
            page.apply_redactions()
    out = doc.tobytes(garbage=4, deflate=True, clean=True)
    doc.close()
    return out


def redact_document(
    data: bytes, regions: list[dict], redact_pii: bool, mime: str
) -> tuple[bytes, str]:
    """Return (redacted_bytes, output_mime) for a supported evidence type."""
    if (mime or "").startswith("image/"):
        return redact_image(data, regions, mime), "image/png"
    if mime == "application/pdf":
        return redact_pdf(data, regions, redact_pii), "application/pdf"
    raise EvidenceError("Only images and PDFs can be redacted")

