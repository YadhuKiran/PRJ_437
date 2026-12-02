import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Resources from '../pages/Resources';

const publicApiMock = vi.fn<(path: string) => Promise<unknown>>();

vi.mock('../api', () => ({
  publicApi: (...args: Parameters<typeof publicApiMock>) => publicApiMock(...args),
}));

vi.mock('../config/support', () => ({
  SUPPORT_REGION: 'in',
  SUPPORT: {
    emergency: {
      heading: 'In immediate danger?',
      body: 'Dial 112.',
      action: { label: 'Call 112', tel: '112' },
    },
    helpline: {
      heading: 'Women Helpline 181',
      body: 'Call 181 in India.',
      action: { label: 'Call 181', tel: '181' },
    },
  },
}));

describe('Resources', () => {
  beforeEach(() => {
    publicApiMock.mockReset();
    publicApiMock.mockResolvedValue([]);
  });

  it('filters the existing support cards by category and search text', async () => {
    const user = userEvent.setup();
    render(<Resources />);

    expect(await screen.findByText('NGO support in India')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('5 support options');

    await user.click(screen.getByRole('button', { name: 'Legal support' }));
    expect(screen.getByText('Free legal aid in India')).toBeInTheDocument();
    expect(screen.queryByText('NGO support in India')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('1 support option');

    await user.type(screen.getByRole('searchbox', { name: 'Search support options' }), 'housing');
    expect(screen.getByRole('status')).toHaveTextContent('0 support options');
    expect(screen.getByText(/No support options match that search/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(screen.getByRole('status')).toHaveTextContent('5 support options');
  });

  it('opens selectable resource details and supports keyboard activation', async () => {
    const user = userEvent.setup();
    render(<Resources />);
    await screen.findByText('NGO support in India');

    const ngo = screen.getByRole('button', { name: 'Show details for NGO support in India' });
    await user.click(ngo);
    expect(ngo).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('region', { name: 'NGO support in India details' })).toBeInTheDocument();
    expect(screen.getByText('Helpful things to know')).toBeInTheDocument();
    expect(screen.getByText(/Shakti Shalini states that its survivor-support helpline operates 24×7/)).toBeInTheDocument();
    expect(screen.getByText(/confirm current options with the organization/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /call shakti shalini 011-24373737/i })).toHaveAttribute('href', 'tel:+911124373737');
    expect(screen.getByRole('link', { name: /whatsapp shakti shalini 7838957810/i })).toHaveAttribute('href', 'https://wa.me/917838957810');
    expect(screen.getByRole('link', { name: /visit shakti shalini$/i })).toHaveAttribute('href', 'https://shaktishalini.org/');

    await user.click(ngo);
    expect(ngo).toHaveAttribute('aria-pressed', 'false');
    expect(screen.queryByRole('region', { name: 'NGO support in India details' })).not.toBeInTheDocument();

    const emergency = screen.getByRole('button', { name: /Show details for Emergency help in India/ });
    emergency.focus();
    await user.keyboard('{Enter}');
    expect(emergency).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('region', { name: 'Emergency help in India details' })).toBeInTheDocument();
    expect(screen.getByText(/SafeReport does not contact emergency services for you/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Call 112' })).toHaveAttribute('href', 'tel:112');
    expect(screen.getByRole('link', { name: 'Visit 112 India' })).toHaveAttribute('rel', 'noopener noreferrer');

    await user.click(screen.getByRole('button', { name: 'Show details for Women’s support helplines in India' }));
    expect(screen.getByRole('link', { name: 'Call Women Helpline 181' })).toHaveAttribute('href', 'tel:181');
    expect(screen.getByRole('link', { name: 'Call NCW 14490' })).toHaveAttribute('href', 'tel:14490');
    expect(screen.getByRole('link', { name: 'Mission Shakti contact details' })).toHaveAttribute('target', '_blank');

    await user.click(screen.getByRole('button', { name: 'Show details for Free legal aid in India' }));
    expect(screen.getByRole('link', { name: 'Call NALSA 15100' })).toHaveAttribute('href', 'tel:15100');
    expect(screen.getByRole('link', { name: 'Visit NALSA legal aid information' })).toHaveAttribute('target', '_blank');

    await user.click(screen.getByRole('button', { name: 'Show details for Counselling support in India' }));
    expect(screen.getByRole('link', { name: 'Call Tele-MANAS 14416' })).toHaveAttribute('href', 'tel:14416');
    expect(screen.getByRole('link', { name: 'Visit Tele-MANAS' })).toHaveAttribute('href', 'https://telemanas.mohfw.gov.in/');
  });
});
