import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import CaseAssignments from '../components/CaseAssignments';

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

const assigned = {
  user_id: 2,
  username: 'handler-demo',
  role: 'case_handler',
  assigned_by: 1,
  created_at: null,
};

describe('CaseAssignments', () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockImplementation(async (path, init) => {
      if (path === '/api/auth/staff') {
        return {
          items: [
            { id: 2, username: 'handler-demo', role: 'case_handler' },
            { id: 3, username: 'viewer-demo', role: 'viewer' },
          ],
        };
      }
      if (path === '/api/reports/7/assignments' && !init) return { items: [assigned] };
      if (path === '/api/reports/7/assignments' && init?.method === 'POST') {
        return {
          report_id: 7,
          user_id: 3,
          username: 'viewer-demo',
          role: 'viewer',
          assigned_by: 1,
          created_at: null,
        };
      }
      if (path === '/api/reports/7/assignments/3' && init?.method === 'DELETE') {
        return { ok: true };
      }
      throw new Error(`Unexpected request: ${path}`);
    });
  });

  it('assigns and removes staff without exposing case narratives', async () => {
    const user = userEvent.setup();
    render(<CaseAssignments reportId={7} />);

    expect(await screen.findByText('handler-demo')).toBeInTheDocument();
    expect(screen.queryByText(/survivor narrative/i)).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Assignable staff'), '3');
    await user.click(screen.getByRole('button', { name: /^Assign$/ }));

    expect(await screen.findByText('viewer-demo')).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith('/api/reports/7/assignments', {
      method: 'POST',
      body: JSON.stringify({ user_id: 3 }),
    });

    await user.click(screen.getByRole('button', { name: 'Remove assignment for viewer-demo' }));
    expect(await screen.findByText('Case assignment removed.')).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith('/api/reports/7/assignments/3', { method: 'DELETE' });
  });
});
