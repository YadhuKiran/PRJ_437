import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import SupportDirectory from '../components/SupportDirectory';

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

const entry = {
  id: 'synthetic-housing',
  name: 'Synthetic Housing Support',
  region: 'north',
  services: ['housing', 'safety'],
  summary: 'Synthetic housing referral entry.',
  contact_label: 'Synthetic contact label',
  contact_value: 'synthetic-value-1',
  availability: 'Synthetic hours',
};

describe('SupportDirectory', () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockImplementation(async (path) => {
      if (path.startsWith('/api/reports/7/support-directory')) {
        return {
          notice: 'SafeReport does not contact anyone, make appointments, or send case details.',
          source: 'deployment-configured',
          configured: true,
          count: 1,
          entries: [entry],
        };
      }
      throw new Error(`Unexpected request: ${path}`);
    });
  });

  it('shows configured referrals as text only and applies filters without contact actions', async () => {
    const user = userEvent.setup();
    render(<SupportDirectory reportId={7} />);

    expect(await screen.findByText('Synthetic Housing Support')).toBeInTheDocument();
    expect(screen.getByText(/synthetic-value-1/)).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.queryByText(/Synthetic narrative/i)).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Region'), 'north');
    await user.selectOptions(screen.getByLabelText('Service'), 'housing');
    await user.click(screen.getByRole('button', { name: /Filter/ }));

    expect(apiMock).toHaveBeenCalledWith('/api/reports/7/support-directory?region=north&service=housing');
  });
});
