import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import EvidenceVault from '../components/EvidenceVault';

const apiMock = vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>();
const apiUploadMock = vi.fn<(path: string, form: FormData) => Promise<unknown>>();
const apiBlobMock = vi.fn<(path: string) => Promise<{ blob: Blob; filename: string | null }>>();

vi.mock('../api', () => {
  class ApiError extends Error {
    readonly status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  }
  return {
    ApiError,
    api: (...args: Parameters<typeof apiMock>) => apiMock(...args),
    apiUpload: (...args: Parameters<typeof apiUploadMock>) => apiUploadMock(...args),
    apiBlob: (...args: Parameters<typeof apiBlobMock>) => apiBlobMock(...args),
    onUnauthorized: () => () => undefined,
  };
});

const evidence = {
  id: 'ev-1',
  report_id: 7,
  category: 'image',
  description: 'synthetic evidence',
  incident_date: '',
  original_filename: 'proof.png',
  mime_type: 'image/png',
  size_bytes: 12,
  sha256: 'a'.repeat(64),
  encryption: 'AES-256-GCM',
  is_redacted: false,
  parent_evidence_id: null,
  integrity_ok: true,
  integrity_verified_at: null,
  created_at: null,
};

describe('EvidenceVault', () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiUploadMock.mockReset();
    apiBlobMock.mockReset();
    apiMock.mockImplementation(async (path) => {
      if (path === '/api/reports/7/evidence') return { items: [evidence] };
      throw new Error(`Unexpected request: ${path}`);
    });
    apiBlobMock.mockResolvedValue({ blob: new Blob(['x'], { type: 'text/plain' }), filename: 'proof.png' });
  });

  it('uploads and verifies evidence through case-scoped endpoints', async () => {
    const user = userEvent.setup();
    render(<EvidenceVault reportId={7} />);

    expect(await screen.findByText('proof.png')).toBeInTheDocument();

    const file = new File(['payload'], 'proof.png', { type: 'image/png' });
    await user.upload(screen.getByLabelText('Add evidence'), file);
    apiUploadMock.mockResolvedValue({ ...evidence, id: 'ev-2', original_filename: 'proof.png' });
    await user.click(screen.getByRole('button', { name: /Upload encrypted/ }));

    expect(apiUploadMock).toHaveBeenCalledWith('/api/reports/7/evidence', expect.any(FormData));
    expect(await screen.findByText(/Uploaded proof.png/)).toBeInTheDocument();

    apiMock.mockImplementation(async (path, init) => {
      if (path === '/api/reports/7/evidence') return { items: [evidence] };
      if (path === '/api/evidence/ev-1/verify' && init?.method === 'POST') {
        return { ok: true, observed_sha256: evidence.sha256 };
      }
      throw new Error(`Unexpected request: ${path}`);
    });
    await user.click(screen.getAllByRole('button', { name: /Verify/ })[0]);
    expect(await screen.findByText(/Integrity verified for proof.png/)).toBeInTheDocument();
  });
});
