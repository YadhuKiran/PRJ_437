import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import App from '../App';
import QuickExit from '../components/QuickExit';
import ReportWizard from '../pages/ReportWizard';
import DisguiseLanding from '../pages/DisguiseLanding';

describe('SafeReport UI', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it('renders public landing with emergency banner and skip link', () => {
    render(<App />);
    expect(screen.getByText(/Skip to content/i)).toBeInTheDocument();
    expect(screen.getByRole('note')).toHaveTextContent(/Not an emergency service/i);
    expect(screen.getByRole('heading', { name: /You’re in control/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Quick exit/i })).toBeInTheDocument();
  });

  it('QuickExit clears storage and calls location.replace', () => {
    localStorage.setItem('token', 'abc');
    sessionStorage.setItem('draft', 'secret');
    const replaceSpy = vi.fn();
    Object.defineProperty(window, 'location', {
      value: { ...window.location, replace: replaceSpy },
      writable: true,
    });
    render(<QuickExit />);
    fireEvent.click(screen.getByRole('button', { name: /Quick exit/i }));
    expect(localStorage.getItem('token')).toBeNull();
    expect(sessionStorage.getItem('draft')).toBeNull();
    expect(replaceSpy).toHaveBeenCalledWith('https://www.google.com');
  });

  it('QuickExit triggers on double-tap of Tab or CapsLock', () => {
    const replaceSpy = vi.fn();
    Object.defineProperty(window, 'location', {
      value: { ...window.location, replace: replaceSpy },
      writable: true,
    });
    render(<QuickExit />);
    fireEvent.keyDown(window, { key: 'CapsLock' });
    fireEvent.keyDown(window, { key: 'CapsLock' });
    expect(replaceSpy).toHaveBeenCalledWith('https://www.google.com');

    replaceSpy.mockClear();
    fireEvent.keyDown(window, { key: 'Tab' });
    fireEvent.keyDown(window, { key: 'Tab' });
    expect(replaceSpy).toHaveBeenCalledWith('https://www.google.com');
  });

  it('ReportWizard requires >=10 chars and AI consent checkbox before submit', () => {
    render(<ReportWizard onDone={vi.fn()} />);
    const continueBtn = screen.getByRole('button', { name: /Continue/i });
    expect(continueBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/Incident description/i), {
      target: { value: 'He threatened me yesterday evening.' },
    });
    expect(continueBtn).toBeEnabled();

    fireEvent.click(continueBtn); // step 2: Details
    fireEvent.click(screen.getByRole('button', { name: /Continue/i })); // step 3: Contact
    fireEvent.click(screen.getByRole('button', { name: /Continue/i })); // step 4: Review

    const submitBtn = screen.getByRole('button', { name: /Submit securely/i });
    expect(submitBtn).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox'));
    expect(submitBtn).toBeEnabled();
  });

  it('DisguiseLanding hides support UI and exits on button click', () => {
    const onExit = vi.fn();
    render(<DisguiseLanding onExitDisguise={onExit} />);
    expect(screen.getByText(/Local Info & Daily Notes/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Open support portal/i }));
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it('Triage queue renders tabs and table rows', async () => {
    const Cases = (await import('../pages/Cases')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        items: [{
          id: 1, case_id: 'SR-45012', reporter_type: 'victim', location: 'City',
          incident_date: 'yesterday', status: 'new', created_at: '2026-12-01T10:00:00',
          risk_score: 85, risk_level: 'HIGH', final_level: 'HIGH',
          assigned_to: null, is_overdue: false, needs_review: false,
          jev_urgency: 'critical', jev_pathway: 'emergency',
        }],
        total: 1, page: 1, page_size: 15, pages: 1,
      }),
    } as Response);

    const onOpen = vi.fn();
    render(<Cases onOpen={onOpen} />);
    expect(screen.getByRole('tab', { name: 'Unassigned' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Overdue' })).toBeInTheDocument();
    const row = await screen.findByText('SR-45012');
    fireEvent.click(row);
    expect(onOpen).toHaveBeenCalledWith(1);
    vi.restoreAllMocks();
  });

  it('AiRiskCard shows honest offline source label and PII redacted notice', async () => {
    const AiRiskCard = (await import('../components/AiRiskCard')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        report_id: 1, case_id: 'SR-45012', risk_score: 85, risk_level: 'HIGH',
        abuse_types: ['physical violence'], threat_detected: true, weapon_mentioned: false,
        stalking_detected: true, immediate_danger: true, recurring_incident: true,
        key_indicators: ['death threat'], ai_summary: 'Summary', ai_available: true,
        reasons: ['Explicit death threat'], ai_generated_at: '2026-12-01T10:00:00',
        jev_source: 'offline', jev_model: 'local-rules', pii_redacted: true,
        human_override: null, override_reason: null, override_by: null, override_at: null,
      }),
    } as Response);

    render(<AiRiskCard reportId={1} />);
    expect(await screen.findByText(/Local rules \(offline estimate\)/i)).toBeInTheDocument();
    expect(screen.getByText(/PII redacted before analysis/i)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('TrackReport displays What happens next and secure message thread', async () => {
    const TrackReport = (await import('../pages/TrackReport')).default;
    const fetchMock = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ case_id: 'SR-45012', status: 'under_review', assigned: true }),
      } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ([
          { id: 1, sender: 'staff', body: 'Safe shelter info shared.', created_at: '2026-12-01T12:00:00' },
        ]),
      } as Response);

    render(<TrackReport initialCaseId="SR-45012" initialPassphrase="amber-cedar-river" />);
    fireEvent.click(screen.getByRole('button', { name: /View Status/i }));
    expect(await screen.findByText(/A caseworker has been assigned/i)).toBeInTheDocument();
    expect(await screen.findByText(/Safe shelter info shared\./i)).toBeInTheDocument();
    expect(screen.getByText(/What happens next/i)).toBeInTheDocument();
    fetchMock.mockRestore();
  });

  it('Insights renders metrics and shows No live Jev analyses yet when live_count is 0', async () => {
    const Insights = (await import('../pages/Insights')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        total_cases: 8, unassigned_high_count: 2, overdue_count: 1, needs_review_count: 1,
        sla_compliance_pct: 87.5, median_first_response_minutes: 15,
        by_band: { HIGH: 3, MEDIUM: 2, LOW: 3, UNASSESSED: 0 },
        by_status: { new: 5, under_review: 2, closed: 1 },
        human_vs_ai: { total_analysed: 8, overridden_count: 1, agreement_rate: 87.5, override_up: 1, override_down: 0 },
        jev: {
          live_share: 0, offline_share: 100, unavailable_share: 0,
          live_count: 0, offline_count: 8, unavailable_count: 0,
          avg_confidence: null, low_confidence_rate: 0, jev_local_disagreement_rate: 0,
          avg_latency_ms: null, attention_flag_count: 1,
        },
        closed_reason_distribution: { resolved_support_provided: 1 },
        cases_per_day: [{ date: '2026-12-01', count: 3 }, { date: '2026-12-02', count: 5 }],
      }),
    } as Response);

    render(<Insights />);
    expect(await screen.findByText(/No live Jev analyses yet/i)).toBeInTheDocument();
    expect(screen.getAllByText('87.5%').length).toBeGreaterThanOrEqual(1);
    vi.restoreAllMocks();
  });

  it('TeamWorkload renders handler workload table', async () => {
    const TeamWorkload = (await import('../pages/TeamWorkload')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        handlers: [{
          id: 2, username: 'handler', role: 'case_handler',
          open_cases: 3, overdue_count: 1, needs_review_count: 1,
          avg_first_response_minutes: 12.5, median_first_response_minutes: 10.0,
          closed_last_30_days: 2,
        }],
        unassigned_cases: [{ id: 1, case_id: 'SR-45012', status: 'new', sla_due_at: null }],
      }),
    } as Response);

    render(<TeamWorkload />);
    expect(await screen.findByText('handler')).toBeInTheDocument();
    expect(screen.getByText('12.5m')).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('CaseDetails Next steps tab renders checklist and progress', async () => {
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const CaseDetails = (await import('../pages/CaseDetails')).default;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/reports/1')) {
        return {
          ok: true,
          json: async () => ({
            id: 1, case_id: 'SR-45012', reporter_type: 'victim', location: 'City',
            incident_date: 'yesterday', status: 'under_review', created_at: '2026-12-01T10:00:00',
            assigned_to: 'handler', contact: 'safe@example.test', description: 'Details',
          }),
        } as Response;
      }
      if (url.endsWith('/tasks')) {
        return {
          ok: true,
          json: async () => ([
            { id: 1, report_id: 1, title: 'Check safe-contact preferences', status: 'done', created_at: '2026-12-01T10:00:00' },
            { id: 2, report_id: 1, title: 'Safety-planning conversation', status: 'todo', created_at: '2026-12-01T10:00:00' },
          ]),
        } as Response;
      }
      if (url.endsWith('/ai-analysis')) {
        return {
          ok: true,
          json: async () => ({
            report_id: 1, case_id: 'SR-45012', risk_score: 70, risk_level: 'HIGH',
            abuse_types: [], threat_detected: true, weapon_mentioned: false,
            stalking_detected: false, immediate_danger: true, recurring_incident: false,
            key_indicators: [], ai_summary: 'Summary', ai_available: true, reasons: [],
            ai_generated_at: '2026-12-01T10:00:00', jev_source: 'offline', jev_model: 'local-rules',
            jev_answers: { support_pathway: { type: 'choice', answer: 'shelter', confidence: 0.9 } },
            human_override: null, override_reason: null, override_by: null, override_at: null,
          }),
        } as Response;
      }
      return { ok: true, json: async () => [] } as Response;
    });

    render(<CaseDetails id={1} onBack={vi.fn()} />);
    const nextTab = await screen.findByRole('tab', { name: /Next steps/i });
    fireEvent.click(nextTab);
    expect(await screen.findByText(/1 of 2 completed/i)).toBeInTheDocument();
    expect(screen.getByText(/Check safe-contact preferences/i)).toBeInTheDocument();
    expect(screen.getByText(/Safety-planning conversation/i)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('CaseDetails Request information form submits selected fields', async () => {
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const CaseDetails = (await import('../pages/CaseDetails')).default;

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/info-requests') && init?.method === 'POST') {
        return {
          ok: true,
          json: async () => ({
            id: 10, report_id: 1, requested_fields: ['location'], message: 'Where did it happen?',
            status: 'open', requested_by: 2, created_at: '2026-12-01T12:00:00',
          }),
        } as Response;
      }
      if (url.endsWith('/api/reports/1')) {
        return {
          ok: true,
          json: async () => ({
            id: 1, case_id: 'SR-45012', reporter_type: 'victim', location: '',
            incident_date: 'yesterday', status: 'under_review', created_at: '2026-12-01T10:00:00',
            assigned_to: 'handler', contact: '', description: 'Details',
          }),
        } as Response;
      }
      if (url.endsWith('/ai-analysis')) return { ok: false, json: async () => ({}) } as Response;
      return { ok: true, json: async () => [] } as Response;
    });

    render(<CaseDetails id={1} onBack={vi.fn()} />);
    const reqBtn = await screen.findByRole('button', { name: /Request information/i });
    fireEvent.click(reqBtn);
    fireEvent.click(screen.getByLabelText('Location'));
    fireEvent.change(screen.getByPlaceholderText(/Optional note to reporter/i), {
      target: { value: 'Where did it happen?' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Send request/i }));

    expect(await screen.findByText(/Information request sent to reporter/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/reports/1/info-requests'),
      expect.objectContaining({ method: 'POST' }),
    );
    vi.restoreAllMocks();
  });

  it('TrackReport Show my report reveals details and saves edits', async () => {
    const TrackReport = (await import('../pages/TrackReport')).default;
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes('/details') && init?.method === 'PATCH') {
        return {
          ok: true,
          json: async () => ({
            case_id: 'SR-45012', status: 'under_review', location: 'Mumbai',
            incident_date: 'yesterday', description: 'Details', contact: '',
            safe_to_call: false, safe_to_text: false, safe_to_email: false, best_time: '',
            open_info_requests: [],
          }),
        } as Response;
      }
      if (url.includes('/details')) {
        return {
          ok: true,
          json: async () => ({
            case_id: 'SR-45012', status: 'under_review', location: 'Pune',
            incident_date: 'yesterday', description: 'Details', contact: '',
            safe_to_call: false, safe_to_text: false, safe_to_email: false, best_time: '',
            open_info_requests: [{ id: 1, requested_fields: ['location'], message: 'Please share city', created_at: '2026-12-01T10:00:00' }],
          }),
        } as Response;
      }
      if (url.includes('/messages')) {
        return { ok: true, json: async () => [] } as Response;
      }
      return {
        ok: true,
        json: async () => ({ case_id: 'SR-45012', status: 'under_review', assigned: true }),
      } as Response;
    });

    render(<TrackReport initialCaseId="SR-45012" initialPassphrase="amber-cedar-river" />);
    fireEvent.click(screen.getByRole('button', { name: /View Status/i }));
    expect(await screen.findByText(/A caseworker would like:/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Show my report/i }));
    expect(await screen.findByText('Pune')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Edit details/i }));
    fireEvent.change(screen.getByLabelText('Location'), { target: { value: 'Mumbai' } });
    fireEvent.click(screen.getByRole('button', { name: /Save changes/i }));

    expect(await screen.findByText(/Your report details have been updated/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/by-case/SR-45012/details'),
      expect.objectContaining({ method: 'PATCH' }),
    );
    vi.restoreAllMocks();
  });

  it('TeamWorkload renders Next case goes to panel and on-duty toggle', async () => {
    const TeamWorkload = (await import('../pages/TeamWorkload')).default;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/assignment-preview')) {
        return {
          ok: true,
          json: async () => ({
            next_assignee: { id: 2, username: 'asha.menon', open_count: 3, closed_count: 7, tie_break: 'closed_count', explanation: 'fewest open cases: 3; tie broken by most solved: 7' },
            candidates: [{ id: 2, username: 'asha.menon', open_count: 3, closed_count: 7, tie_break: 'closed_count', explanation: 'fewest open cases: 3; tie broken by most solved: 7' }],
          }),
        } as Response;
      }
      return {
        ok: true,
        json: async () => ({
          handlers: [{
            id: 2, username: 'asha.menon', role: 'case_handler', is_available: true,
            open_cases: 3, overdue_count: 0, needs_review_count: 0,
            avg_first_response_minutes: 15, median_first_response_minutes: 12,
            closed_last_30_days: 7,
          }],
          unassigned_cases: [],
        }),
      } as Response;
    });

    render(<TeamWorkload />);
    expect(await screen.findByText(/Next case goes to/i)).toBeInTheDocument();
    expect(await screen.findByText(/fewest open cases: 3; tie broken by most solved: 7/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /On duty/i })).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('DataInspector renders read-only banner, tables, encrypted cells, and live activity', async () => {
    const DataInspector = (await import('../pages/DataInspector')).default;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/admin/db/tables')) {
        return {
          ok: true,
          json: async () => ({
            is_production: false,
            tables: [{ name: 'reports', row_count: 10, columns: [{ name: 'case_id', encrypted: false, hidden: false }, { name: 'description', encrypted: true, hidden: false }] }],
          }),
        } as Response;
      }
      if (url.includes('/api/admin/db/table/')) {
        return {
          ok: true,
          json: async () => ({
            table: 'reports', total: 10, limit: 25, offset: 0, decrypted: false,
            columns: [{ name: 'case_id', encrypted: false, hidden: false }, { name: 'description', encrypted: true, hidden: false }],
            rows: [{ id: 1, case_id: 'SR-45012', description: 'fernet:gAAAAABn...' }],
          }),
        } as Response;
      }
      return {
        ok: true,
        json: async () => ({
          items: [{ time: '2026-12-02T10:00:00', table: 'reports', operation: 'INSERT', row_id: 1, summary: 'case=SR-45012 status=new' }],
        }),
      } as Response;
    });

    render(<DataInspector />);
    expect(await screen.findByText(/Read-only view for demonstration\./i)).toBeInTheDocument();
    expect(await screen.findByText(/fernet:gAAAAABn/i)).toBeInTheDocument();
    expect(await screen.findByText(/case=SR-45012 status=new/i)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('Triage queue renders urgent message badge and priority tooltip', async () => {
    const Cases = (await import('../pages/Cases')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        items: [{
          id: 1, case_id: 'SR-90001', reporter_type: 'victim', location: 'Pune',
          incident_date: 'today', status: 'new', created_at: '2026-12-02T10:00:00',
          risk_score: 80, risk_level: 'HIGH', final_level: 'HIGH',
          assigned_to: 'handler', is_overdue: false, needs_review: true,
          message_attention: true, priority_score: 88, priority_reasons: ['Risk HIGH (80)', 'Urgent message'],
        }],
        total: 1, page: 1, page_size: 15, pages: 1,
      }),
    } as Response);

    render(<Cases onOpen={vi.fn()} />);
    expect(await screen.findByText(/New message: urgent/i)).toBeInTheDocument();
    expect(screen.getByTitle(/Risk HIGH \(80\)/i)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('Dashboard renders Todays focus card with priority reasons', async () => {
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const Dashboard = (await import('../pages/Dashboard')).default;
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        items: [{
          id: 1, case_id: 'SR-90002', reporter_type: 'victim', location: 'Pune',
          incident_date: 'today', status: 'new', created_at: '2026-12-02T10:00:00',
          risk_score: 85, risk_level: 'HIGH', final_level: 'HIGH',
          assigned_to: 'handler', priority_score: 91, priority_reasons: ['Risk HIGH (85)', 'SLA overdue'],
        }],
      }),
    } as Response);

    render(<Dashboard onOpen={vi.fn()} onViewAudit={vi.fn()} onUrgent={vi.fn()} />);
    expect(await screen.findByText(/Today’s Focus/i)).toBeInTheDocument();
    expect(await screen.findByText(/Priority 91/i)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('CaseDetails renders Possible linked reports card and Decision trace', async () => {
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const CaseDetails = (await import('../pages/CaseDetails')).default;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/reports/1')) {
        return {
          ok: true,
          json: async () => ({
            id: 1, case_id: 'SR-90003', reporter_type: 'victim', location: 'Pune',
            incident_date: 'today', status: 'under_review', created_at: '2026-12-02T10:00:00',
            assigned_to: 'handler', contact: '', description: 'Details',
          }),
        } as Response;
      }
      if (url.endsWith('/links')) {
        return {
          ok: true,
          json: async () => ([{
            id: 5, other_report_id: 2, other_case_id: 'SR-90001',
            other_band: 'HIGH', other_status: 'new', other_owner: 'handler',
            source: 'offline', probability: 0.85, status: 'suggested', created_at: '2026-12-02T10:00:00',
          }]),
        } as Response;
      }
      if (url.endsWith('/ai-analysis')) {
        return {
          ok: true,
          json: async () => ({
            report_id: 1, case_id: 'SR-90003', risk_score: 75, risk_level: 'HIGH',
            abuse_types: [], threat_detected: true, weapon_mentioned: false,
            stalking_detected: false, immediate_danger: true, recurring_incident: false,
            key_indicators: [], ai_summary: 'Summary', ai_available: true, reasons: [],
            ai_generated_at: '2026-12-02T10:00:00', jev_source: 'offline', jev_model: 'local-rules',
            input_sha256: 'abcdef1234567890',
            trace: [{ step: 'redaction', source: 'local_rules', detail: 'Redacted 1 PII tokens' }],
            human_override: null, override_reason: null, override_by: null, override_at: null,
          }),
        } as Response;
      }
      return { ok: true, json: async () => [] } as Response;
    });

    render(<CaseDetails id={1} onBack={vi.fn()} />);
    expect(await screen.findByText(/Possible Linked Reports/i)).toBeInTheDocument();
    expect(screen.getByText(/SR-90001/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Decision support/i }));
    const traceBtn = await screen.findByRole('button', { name: /Decision trace/i });
    fireEvent.click(traceBtn);
    expect(await screen.findByText(/Redacted 1 PII tokens/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Copy trace ID \(abcdef123456\)/i })).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('CaseDetails renders export menu buttons with consent rule', async () => {
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const CaseDetails = (await import('../pages/CaseDetails')).default;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/api/reports/1')) {
        return {
          ok: true,
          json: async () => ({
            id: 1, case_id: 'SR-90004', reporter_type: 'victim', location: 'Pune',
            incident_date: 'today', status: 'under_review', created_at: '2026-12-02T10:00:00',
            assigned_to: 'handler', contact: '', description: 'Details',
          }),
        } as Response;
      }
      if (url.endsWith('/ai-analysis')) return { ok: false, json: async () => ({}) } as Response;
      return { ok: true, json: async () => [] } as Response;
    });

    render(<CaseDetails id={1} onBack={vi.fn()} />);
    expect(await screen.findByRole('button', { name: /Case brief \(internal\)/i })).toBeInTheDocument();
    const shBtn = screen.getByRole('button', { name: /Case brief \(shareable\)/i });
    expect(shBtn).toBeInTheDocument();
    expect(shBtn).toHaveAttribute('title', expect.stringMatching(/granted reporter consent/i));
    vi.restoreAllMocks();
  });

  it('Evaluation page renders synthetic dataset label and runs offline evaluation', async () => {
    const Evaluation = (await import('../pages/Evaluation')).default;
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce({ ok: true, json: async () => ({ run: null }) } as Response)
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          id: 1, provider: 'offline', ran_at: '2026-12-02T12:00:00', n: 41,
          metrics: {
            n: 41, level_accuracy: 0.9024, high_recall: 0.94,
            per_indicator: { death_threat: { precision: 0.9, recall: 0.9, f1: 0.9, tp: 9, fp: 1, fn: 1 } },
            confusion_matrix: { LOW: { LOW: 10, MEDIUM: 1, HIGH: 0 }, MEDIUM: { LOW: 1, MEDIUM: 12, HIGH: 1 }, HIGH: { LOW: 0, MEDIUM: 1, HIGH: 15 } },
            misclassified: [],
          },
        }),
      } as Response);

    render(<Evaluation />);
    expect(await screen.findByText(/Synthetic labeled dataset, 41 cases\. Indicative only\./i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Run offline evaluation/i }));
    expect(await screen.findByText(/90\.2%/)).toBeInTheDocument();
    vi.restoreAllMocks();
  });

  it('Theme toggle switches between white and dark theme', () => {
    render(<App />);
    expect(document.documentElement.dataset.theme).toBe('light');
    fireEvent.click(screen.getByRole('button', { name: /Dark/i }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('theme')).toBe('dark');
    fireEvent.click(screen.getByRole('button', { name: /White/i }));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('theme')).toBe('light');
  });

  it('Language switcher translates overall public page content', () => {
    render(<App />);
    const select = screen.getByLabelText(/Language/i);
    fireEvent.change(select, { target: { value: 'hi' } });
    expect(screen.getByRole('heading', { name: /नियंत्रण आपके हाथ में है/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /घटना की रिपोर्ट करें/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /तुरंत बाहर निकलें/i })).toBeInTheDocument();
  });

  it('TopNavigation notification bell opens dropdown and opens selected case', async () => {
    localStorage.setItem('token', 'tok');
    localStorage.setItem('role', 'case_handler');
    localStorage.setItem('username', 'handler');
    const TopNavigation = (await import('../components/TopNavigation')).default;
    const onOpenCase = vi.fn();
    render(
      <TopNavigation
        mode="staff"
        view="dashboard"
        goPublic={vi.fn()}
        goStaff={vi.fn()}
        logged={true}
        urgentCount={1}
        onLogout={vi.fn()}
        lang="en"
        setLang={vi.fn()}
        onDisguise={vi.fn()}
        notifications={[{ id: 42, case_id: 'SR-45012', reason: 'Overdue SLA', level: 'overdue', meta: 'Mumbai' }]}
        onOpenCase={onOpenCase}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /1 high-risk or urgent notifications/i }));
    expect(screen.getByRole('dialog', { name: /Notifications/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /SR-45012/i }));
    expect(onOpenCase).toHaveBeenCalledWith(42);
  });
});
