import { useEffect, useState } from 'react';
import { API, api, authHeaders } from '../api';
import { EmptyState, SkeletonGrid, ErrorCard, RiskBadge, StatusBadge } from '../components/ui';
import type { ReportItem } from '../types';

type QueueTab = 'unassigned' | 'me' | 'needs_review' | 'overdue' | 'follow_up_due' | 'all';

function slaInfo(r: ReportItem): { label: string; cls: 'ok' | 'soon' | 'overdue' } {
  if (r.status === 'closed' || r.first_response_at) return { label: 'Responded', cls: 'ok' };
  if (r.is_overdue) return { label: 'Overdue', cls: 'overdue' };
  if (!r.sla_due_at) return { label: '-', cls: 'ok' };
  const diffMs = new Date(r.sla_due_at + (r.sla_due_at.endsWith('Z') ? '' : 'Z')).getTime() - Date.now();
  if (diffMs <= 0) return { label: 'Overdue', cls: 'overdue' };
  const hrs = Math.floor(diffMs / 3600000);
  const mins = Math.floor((diffMs % 3600000) / 60000);
  const label = hrs > 0 ? `${hrs}h ${mins}m left` : `${mins}m left`;
  return { label, cls: diffMs < 3600000 ? 'soon' : 'ok' };
}

export default function Cases({
  onOpen,
  initialTab = 'all',
}: {
  onOpen: (id: number) => void;
  initialTab?: QueueTab;
}) {
  const [tab, setTab] = useState<QueueTab>(initialTab);
  useEffect(() => { setTab(initialTab); setPage(1); }, [initialTab]);
  const [statusFilter, setStatusFilter] = useState('');
  const [levelFilter, setLevelFilter] = useState('');
  const [sortBy, setSortBy] = useState<'priority' | 'risk'>('priority');
  const [items, setItems] = useState<ReportItem[] | null>(null);
  const [error, setError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [total, setTotal] = useState(0);
  const PAGE_SIZE = 15;
  const role = localStorage.getItem('role');
  const canClaim = role === 'admin' || role === 'case_handler';

  async function exportCaseload(ext: 'csv' | 'xlsx') {
    const res = await fetch(`${API}/api/staff/me/caseload.${ext}`, { headers: authHeaders() });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `caseload.${ext}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function claimAndOpen(e: React.MouseEvent, id: number) {
    e.stopPropagation();
    try {
      await api(`/api/reports/${id}/claim`, { method: 'POST' });
      onOpen(id);
    } catch {
      onOpen(id);
    }
  }

  useEffect(() => {
    let alive = true;
    setError('');
    setItems(null);
    const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (tab === 'unassigned') params.set('assigned', 'unassigned');
    else if (tab === 'me') params.set('assigned', 'me');
    else if (tab === 'needs_review') params.set('needs_review', 'true');
    else if (tab === 'overdue') params.set('overdue', 'true');
    else if (tab === 'follow_up_due') params.set('follow_up_due', 'true');
    if (statusFilter) params.set('status', statusFilter);
    if (levelFilter) params.set('level', levelFilter);
    if (sortBy === 'priority') params.set('sort', 'priority');

    api(`/api/reports?${params.toString()}`)
      .then((r) => {
        if (!alive) return;
        const list: ReportItem[] = Array.isArray(r) ? r : (r.items || []);
        setItems(list);
        setTotal(Array.isArray(r) ? list.length : (r.total ?? list.length));
        setPages(Array.isArray(r) ? 1 : (r.pages ?? 1));
      })
      .catch((e: unknown) => {
        if (alive) setError(e instanceof Error ? e.message : 'Unable to load triage queue. Please try again.');
      });
    return () => { alive = false; };
  }, [tab, statusFilter, levelFilter, sortBy, page, reloadTick]);

  function selectTab(next: QueueTab) {
    setTab(next);
    setPage(1);
  }

  if (error) return <ErrorCard title="Unable to load triage queue." body={error} onRetry={() => setReloadTick((n) => n + 1)} />;

  const tabs: { id: QueueTab; label: string }[] = [
    { id: 'unassigned', label: 'Unassigned' },
    { id: 'me', label: 'Mine' },
    { id: 'needs_review', label: 'Needs review' },
    { id: 'overdue', label: 'Overdue' },
    { id: 'follow_up_due', label: 'Follow-ups due' },
    { id: 'all', label: 'All' },
  ];

  return (
    <div className="fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>Triage Queue</h2>
          <p className="card-sub">
            {total} case{total === 1 ? '' : 's'} · sorted by {sortBy === 'priority' ? 'priority score' : 'risk score'}, highest first.
          </p>
        </div>
        {canClaim && (
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn secondary" onClick={() => exportCaseload('csv')}>Export my caseload (CSV)</button>
            <button type="button" className="btn ghost" onClick={() => exportCaseload('xlsx')}>XLSX</button>
          </div>
        )}
      </div>

      <div className="tab-bar" role="tablist" aria-label="Triage queue views">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            className="tab-btn"
            onClick={() => selectTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
        <label className="sr-only" htmlFor="tq-status">Filter by status</label>
        <select
          id="tq-status"
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
          style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid var(--line)' }}
        >
          <option value="">All statuses</option>
          <option value="new">New</option>
          <option value="under_review">Under review</option>
          <option value="closed">Solved</option>
        </select>

        <label className="sr-only" htmlFor="tq-level">Filter by risk band</label>
        <select
          id="tq-level"
          value={levelFilter}
          onChange={(e) => { setLevelFilter(e.target.value); setPage(1); }}
          style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid var(--line)' }}
        >
          <option value="">All risk bands</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>

        <label className="sr-only" htmlFor="tq-sort">Sort by</label>
        <select
          id="tq-sort"
          value={sortBy}
          onChange={(e) => { setSortBy(e.target.value as 'priority' | 'risk'); setPage(1); }}
          style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid var(--line)' }}
        >
          <option value="priority">Sort: Priority</option>
          <option value="risk">Sort: Risk score</option>
        </select>
      </div>

      {!items ? (
        <SkeletonGrid spans={['span-12', 'span-12']} />
      ) : items.length === 0 ? (
        <div className="card">
          <EmptyState title="No cases in this queue" body="Try another tab or clear the filters." />
        </div>
      ) : (
        <div className="triage-wrap">
          <table className="triage-table">
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Risk</th>
                <th>Jev Urgency</th>
                <th>Suggested Pathway</th>
                <th>Owner</th>
                <th>SLA</th>
                <th>Review</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r) => {
                const sla = slaInfo(r);
                return (
                  <tr
                    key={r.id}
                    tabIndex={0}
                    onClick={() => onOpen(r.id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onOpen(r.id);
                      }
                    }}
                  >
                    <td>
                      <strong>{r.case_id}</strong>
                      {r.priority_score != null && (
                        <span
                          className="card-sub"
                          title={(r.priority_reasons || []).join(' · ')}
                          style={{ marginLeft: 6, fontSize: 12, fontVariantNumeric: 'tabular-nums', cursor: 'help' }}
                        >
                          P{Math.round(r.priority_score)} (why)
                        </span>
                      )}
                      {r.reporter_updated && (
                        <div><span className="sla-chip soon" style={{ marginTop: 4 }}>Updated by reporter</span></div>
                      )}
                      {r.message_attention && (
                        <div><span className="sla-chip overdue" style={{ marginTop: 4 }}>New message: urgent</span></div>
                      )}
                    </td>
                    <td><RiskBadge level={r.final_level || r.risk_level} score={r.risk_score} /></td>
                    <td style={{ textTransform: 'capitalize' }}>{r.jev_urgency || '-'}</td>
                    <td style={{ textTransform: 'capitalize' }}>{r.jev_pathway || '-'}</td>
                    <td>
                      {r.assigned_to ? r.assigned_to : (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                          <span className="card-sub">Unassigned</span>
                          {canClaim && (
                            <button
                              className="chip"
                              style={{ padding: '2px 8px', fontSize: 12 }}
                              onClick={(e) => claimAndOpen(e, r.id)}
                            >
                              Claim
                            </button>
                          )}
                        </span>
                      )}
                    </td>
                    <td><span className={`sla-chip ${sla.cls}`}>{sla.label}</span></td>
                    <td>{r.needs_review ? <span className="sla-chip soon">Needs review</span> : '-'}</td>
                    <td><StatusBadge status={r.status} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {pages > 1 && (
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginTop: 16 }}>
          <button className="btn ghost" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
            ← Prev
          </button>
          <span className="card-sub">Page {page} of {pages}</span>
          <button className="btn ghost" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
            Next →
          </button>
        </div>
      )}
    </div>
  );
}
