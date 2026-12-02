import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import SafetyPlan from '../components/SafetyPlan';

const apiMock = vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>();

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
    onUnauthorized: () => () => undefined,
  };
});

const content = {
  version: 'synthetic-v1',
  generated_at: '2026-12-02T00:00:00Z',
  disclaimer: 'Synthetic test disclaimer.',
  notes: '',
  sections: [],
};

describe('SafetyPlan', () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockImplementation(async (path, init) => {
      const base = '/api/reports/7/safety-plan';
      if (path === base && !init) return null;
      if (path === base && init?.method === 'POST') {
        return { id: 'plan-1', report_id: 7, content, created_at: null, updated_at: null };
      }
      if (path === base && init?.method === 'PUT') {
        return { id: 'plan-1', report_id: 7, content, created_at: null, updated_at: null };
      }
      if (path === base && init?.method === 'DELETE') return { ok: true };
      throw new Error(`Unexpected request: ${path}`);
    });
  });

  it('generates, saves and deletes a plan through the case-scoped endpoints', async () => {
    const user = userEvent.setup();
    render(<SafetyPlan reportId={7} />);

    expect(await screen.findByText(/No safety plan yet/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Build a plan/ }));
    await user.click(screen.getByRole('button', { name: /Generate safety plan/ }));

    const generateCall = apiMock.mock.calls.find(
      ([path, init]) => path === '/api/reports/7/safety-plan' && init?.method === 'POST',
    );
    expect(generateCall).toBeDefined();
    expect(JSON.parse(String(generateCall?.[1]?.body))).toMatchObject({ save: true });

    await user.click(await screen.findByRole('button', { name: /Save changes/ }));
    expect(await screen.findByText('Safety plan updated.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Delete plan/ }));
    expect(await screen.findByText('Safety plan deleted.')).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith('/api/reports/7/safety-plan', { method: 'DELETE' });
  });
});
