import { useCallback, useEffect, useRef, useState } from 'react';
import type { PointerEvent as ReactPointerEvent } from 'react';
import { Download, Eye, Scissors, ShieldAlert, ShieldCheck, Upload } from 'lucide-react';
import { api, apiBlob, apiUpload } from '../api';
import type { EvidenceItem, EvidenceList } from '../types';

const CATEGORIES = ['image', 'video', 'audio', 'pdf', 'document', 'other'];

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function integrityLabel(item: EvidenceItem): { text: string; ok: boolean | null } {
  if (item.integrity_ok === true) return { text: 'Integrity verified', ok: true };
  if (item.integrity_ok === false) return { text: 'Integrity FAILED', ok: false };
  return { text: 'Not yet verified', ok: null };
}

type Rect = { x: number; y: number; w: number; h: number };

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function normalise(a: { x: number; y: number }, b: { x: number; y: number }): Rect {
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    w: Math.abs(a.x - b.x),
    h: Math.abs(a.y - b.y),
  };
}

/**
 * Encrypted evidence vault for one case. Only rendered for `admin` and
 * `case_handler` roles by the parent. Files are uploaded over multipart,
 * downloaded with the JWT (no public URLs), and redaction burns opaque pixels
 * into a NEW copy while preserving the original.
 */
export default function EvidenceVault({ reportId }: { reportId: number }) {
  const [items, setItems] = useState<EvidenceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState('image');
  const [description, setDescription] = useState('');
  const [uploading, setUploading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [redactTarget, setRedactTarget] = useState<EvidenceItem | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  const [sel, setSel] = useState<Rect | null>(null);
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [redacting, setRedacting] = useState(false);
  const overlayRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const r = await api<EvidenceList>(`/api/reports/${reportId}/evidence`);
      setItems(r.items || []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Unable to load evidence.');
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    return () => { if (previewUrl) URL.revokeObjectURL(previewUrl); };
  }, [previewUrl]);

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) { setError('Choose a file first.'); return; }
    setUploading(true);
    setError('');
    setNotice('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('category', category);
      fd.append('description', description);
      const created = await apiUpload<EvidenceItem>(`/api/reports/${reportId}/evidence`, fd);
      setItems((prev) => [...prev, created]);
      setFile(null);
      setDescription('');
      if (fileInputRef.current) fileInputRef.current.value = '';
      setNotice(`Uploaded ${created.original_filename} (encrypted, SHA-256 recorded).`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  }

  async function verify(item: EvidenceItem) {
    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      const r = await api<{ ok: boolean; observed_sha256: string }>(
        `/api/evidence/${item.id}/verify`,
        { method: 'POST' },
      );
      setItems((prev) => prev.map((it) => (
        it.id === item.id
          ? { ...it, integrity_ok: r.ok, integrity_verified_at: new Date().toISOString() }
          : it
      )));
      setNotice(r.ok
        ? `Integrity verified for ${item.original_filename}.`
        : `Integrity check FAILED for ${item.original_filename}. Do not rely on this copy.`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Verification failed.');
    } finally {
      setBusyId(null);
    }
  }

  async function download(item: EvidenceItem) {
    setBusyId(item.id);
    setError('');
    try {
      const { blob, filename } = await apiBlob(`/api/evidence/${item.id}/download`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename || item.original_filename || 'evidence';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Download failed.');
    } finally {
      setBusyId(null);
    }
  }

  async function openRedact(item: EvidenceItem) {
    setError('');
    setNotice('');
    setSel(null);
    setNatural(null);
    setRedactTarget(item);
    try {
      const { blob } = await apiBlob(`/api/evidence/${item.id}/download`);
      setPreviewUrl(URL.createObjectURL(blob));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not open the image.');
      setRedactTarget(null);
    }
  }

  function closeRedact() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setRedactTarget(null);
    setSel(null);
    setNatural(null);
  }

  useEffect(() => {
    if (!redactTarget) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') closeRedact(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [redactTarget, previewUrl]);

  function pointer(e: ReactPointerEvent<HTMLDivElement>): { x: number; y: number } {
    const el = overlayRef.current;
    if (!el) return { x: 0, y: 0 };
    const r = el.getBoundingClientRect();
    return { x: clamp(e.clientX - r.left, 0, r.width), y: clamp(e.clientY - r.top, 0, r.height) };
  }

  function onDown(e: ReactPointerEvent<HTMLDivElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = pointer(e);
    setDragStart(p);
    setSel({ x: p.x, y: p.y, w: 0, h: 0 });
  }
  function onMove(e: ReactPointerEvent<HTMLDivElement>) {
    if (!dragStart) return;
    setSel(normalise(dragStart, pointer(e)));
  }
  function onUp(e: ReactPointerEvent<HTMLDivElement>) {
    if (!dragStart) return;
    setSel(normalise(dragStart, pointer(e)));
    setDragStart(null);
  }

  async function applyRedaction() {
    if (!redactTarget || !sel || !natural || !overlayRef.current) return;
    const rect = overlayRef.current.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return;
    const sx = natural.w / rect.width;
    const sy = natural.h / rect.height;
    const region = {
      x: Math.round(sel.x * sx),
      y: Math.round(sel.y * sy),
      w: Math.round(sel.w * sx),
      h: Math.round(sel.h * sy),
    };
    if (region.w < 2 || region.h < 2) {
      setError('Draw a larger rectangle over the area to redact.');
      return;
    }
    setRedacting(true);
    setError('');
    try {
      const created = await api<EvidenceItem>(`/api/evidence/${redactTarget.id}/redact`, {
        method: 'POST',
        body: JSON.stringify({ regions: [region] }),
      });
      setItems((prev) => [...prev, created]);
      setNotice('Redacted copy created. The original evidence is unchanged.');
      closeRedact();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Redaction failed.');
    } finally {
      setRedacting(false);
    }
  }

  return (
    <section className="panel detail-analysis" aria-labelledby="evidence-title">
      <div className="panel-head">
        <h2 id="evidence-title">Evidence vault</h2>
        <span className="card-sub">Encrypted at rest · SHA-256 integrity · access logged</span>
      </div>

      <form className="evidence-upload" onSubmit={upload}>
        <div className="field">
          <label htmlFor="ev-file">Add evidence</label>
          <input
            id="ev-file"
            ref={fileInputRef}
            type="file"
            accept=".jpg,.jpeg,.png,.gif,.webp,.pdf,.mp4,.mov,.webm,.mp3,.wav,.m4a,.ogg,.txt,.doc,.docx"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
        </div>
        <div className="field">
          <label htmlFor="ev-cat">Category</label>
          <select id="ev-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
            {CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="ev-desc">Description (optional)</label>
          <input
            id="ev-desc"
            type="text"
            maxLength={200}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What does this evidence show?"
          />
        </div>
        <button className="btn btn-compact" type="submit" disabled={uploading || !file}>
          <Upload size={16} aria-hidden="true" /> {uploading ? 'Uploading…' : 'Upload encrypted'}
        </button>
      </form>

      {error && <p className="error-text" role="alert">{error}</p>}
      {notice && <p className="card-sub evidence-notice" role="status">{notice}</p>}

      {loading ? (
        <p className="card-sub">Loading evidence…</p>
      ) : items.length === 0 ? (
        <p className="card-sub">No evidence has been added to this case yet.</p>
      ) : (
        <ul className="timeline evidence-timeline">
          {items.map((item) => {
            const badge = integrityLabel(item);
            const canRedact = item.mime_type.startsWith('image/') && !item.is_redacted;
            const canPii = item.mime_type === 'application/pdf' && !item.is_redacted;
  async function redactPii(item: EvidenceItem) {
    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      const created = await api<EvidenceItem>(`/api/evidence/${item.id}/redact`, {
        method: 'POST',
        body: JSON.stringify({ regions: [], redact_pii: true }),
      });
      setItems((prev) => [...prev, created]);
      setNotice('PII redaction applied to a copy. The original evidence is unchanged.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'PII redaction failed.');
    } finally {
      setBusyId(null);
    }
  }

  return (
              <li key={item.id} className={badge.ok ? 'done' : undefined}>
                <span className="t-dot" aria-hidden="true" />
                <div className="evidence-row">
                  <div className="evidence-main">
                    <strong>{item.original_filename}</strong>
                    {item.is_redacted && <span className="badge status-closed">redacted copy</span>}
                    <span className="card-sub">
                      {item.category} · {formatBytes(item.size_bytes)} ·{' '}
                      {item.created_at ? new Date(
                        item.created_at.endsWith('Z') ? item.created_at : `${item.created_at}Z`,
                      ).toLocaleString() : 'unknown time'}
                    </span>
                    {item.description && <span className="card-sub">{item.description}</span>}
                    <span className="card-sub evidence-hash" title={item.sha256}>
                      SHA-256 {item.sha256.slice(0, 16)}…
                    </span>
                  </div>
                  <div className="evidence-side">
                    <span className={`evidence-integrity ${badge.ok === true ? 'ok' : badge.ok === false ? 'bad' : ''}`}>
                      {badge.ok === true
                        ? <ShieldCheck size={14} aria-hidden="true" />
                        : <ShieldAlert size={14} aria-hidden="true" />}
                      {badge.text}
                    </span>
                    <div className="evidence-actions">
                      <button
                        type="button"
                        className="btn ghost btn-compact"
                        onClick={() => verify(item)}
                        disabled={busyId === item.id}
                      >
                        <Eye size={14} aria-hidden="true" /> Verify
                      </button>
                      <button
                        type="button"
                        className="btn ghost btn-compact"
                        onClick={() => download(item)}
                        disabled={busyId === item.id}
                      >
                        <Download size={14} aria-hidden="true" /> Download
                      </button>
                      {canRedact && (
                        <button
                          type="button"
                          className="btn ghost btn-compact"
                          onClick={() => openRedact(item)}
                        >
                          <Scissors size={14} aria-hidden="true" /> Redact
                        </button>
                      )}
                      {canPii && (
                        <button
                          type="button"
                          className="btn ghost btn-compact"
                          onClick={() => redactPii(item)}
                          disabled={busyId === item.id}
                        >
                          <Scissors size={14} aria-hidden="true" /> Redact PII
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {redactTarget && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="redact-title">
          <div className="modal-card">
            <div className="panel-head">
              <h2 id="redact-title">Redact {redactTarget.original_filename}</h2>
            </div>
            <p className="card-sub">
              Drag a rectangle over the area to remove. The redacted copy is a new
              file; the original is preserved unchanged.
            </p>
            {previewUrl ? (
              <div
                className="redact-stage"
                ref={overlayRef}
                onPointerDown={onDown}
                onPointerMove={onMove}
                onPointerUp={onUp}
              >
                <img
                  src={previewUrl}
                  alt="Evidence preview"
                  draggable={false}
                  onLoad={(e) => setNatural({
                    w: e.currentTarget.naturalWidth,
                    h: e.currentTarget.naturalHeight,
                  })}
                />
                {sel && sel.w > 0 && sel.h > 0 && (
                  <span
                    className="redact-selection"
                    style={{ left: sel.x, top: sel.y, width: sel.w, height: sel.h }}
                    aria-hidden="true"
                  />
                )}
              </div>
            ) : (
              <p className="card-sub">Loading preview…</p>
            )}
            <div className="modal-actions">
              <button type="button" className="btn ghost btn-compact" onClick={closeRedact}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-compact"
                onClick={applyRedaction}
                disabled={redacting || !sel || !natural}
              >
                <Scissors size={16} aria-hidden="true" />
                {redacting ? 'Redacting…' : 'Apply redaction'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
