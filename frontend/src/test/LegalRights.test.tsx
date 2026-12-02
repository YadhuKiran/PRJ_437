import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import LegalRights from '../components/LegalRights';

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

const topics = [
  {
    id: 'housing-work',
    title: 'Housing and workplace questions',
    summary: 'Rights in housing or employment require local, qualified advice.',
    source_label: 'SafeReport static prototype',
    source_url: '',
    jurisdiction: 'generic',
    review_status: 'prototype-unreviewed',
    source_version: '2026-12-02-prototype',
  },
];

const result = {
  id: 'housing-work',
  title: 'Housing and workplace questions',
  summary: topics[0].summary,
  body: 'Housing, tenancy, workplace leave and related protections differ widely.',
  source_label: 'SafeReport static prototype',
  source_url: '',
  source_status: 'static-prototype-not-legal-advice',
  jurisdiction: 'generic',
  review_status: 'prototype-unreviewed',
  source_version: '2026-12-02-prototype',
};

describe('LegalRights', () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockImplementation(async (path, init) => {
      if (path === '/api/reports/7/legal-rights/topics' && !init) {
        return {
          disclaimer: 'General information only, not legal advice.',
          retrieval_mode: 'static-local-only',
          production_ready: false,
          items: topics,
        };
      }
      if (path === '/api/reports/7/legal-rights/retrieve' && init?.method === 'POST') {
        return {
          disclaimer: 'General information only, not legal advice.',
          retrieval_mode: 'static-local-only',
          production_ready: false,
          confirmed: true,
          count: 1,
          items: [result],
        };
      }
      throw new Error(`Unexpected request: ${path}`);
    });
  });

  it('requires confirmation before retrieving static, attributed information', async () => {
    const user = userEvent.setup();
    render(<LegalRights reportId={7} />);

    expect(await screen.findByText(/General information only, not legal advice\./)).toBeInTheDocument();
    const showButton = screen.getByRole('button', { name: /Show general information/ });
    expect(showButton).toBeDisabled();

    await user.type(screen.getByLabelText('What would you like explained?'), 'housing options');
    await user.click(screen.getByLabelText(/Housing and workplace questions/));
    await user.click(screen.getByRole('checkbox', { name: /SafeReport will not contact anyone/ }));
    await user.click(showButton);

    expect(apiMock).toHaveBeenCalledWith('/api/reports/7/legal-rights/retrieve', {
      method: 'POST',
      body: JSON.stringify({
        query: 'housing options',
        topic_ids: ['housing-work'],
        confirm_understood: true,
      }),
    });
    expect(await screen.findByText(result.body)).toBeInTheDocument();
    expect(screen.getByText(/SafeReport static prototype/)).toBeInTheDocument();
    expect(screen.queryByText(/Synthetic narrative/i)).not.toBeInTheDocument();
  });
});
