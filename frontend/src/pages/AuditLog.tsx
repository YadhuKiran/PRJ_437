import { useEffect, useMemo, useState } from 'react';
import { ShieldAlert, Search } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, SkeletonGrid, ErrorCard, EmptyState } from '../components/ui';
import type { AuditEvent } from '../types';

function prettyAction(a: string): string {
  return a.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function actionCategory(a: string): 'ok' | 'soon' | 'overdue' {
  if (/override|breached|failed|locked|purge|withdrawn/i.test(a)) return 'overdue';
  if (/login|auth|export|reveal|decrypt/i.test(a)) return 'soon';
  return 'ok';
}

function formatDetails(e: AuditEvent): string {
  const d = e.details || {};
  const parts: string[] = [];
  for (const [k, v] of Object.entries(d)) {
    if (v === null || v === undefined || v === '') continue;
    parts.push(`${k.replace(/_/g, ' ')}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`);
  }
  return parts.join(' · ') || '-';
}

const PAGE_SIZE = 20;

export default function AuditLog() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [denied, setDenied] = useState(false);
  const [error, setError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);

  const [search, setSearch] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [page, setPage] = useState(1);

  useEffect(() => {
    let alive = true;
    setError('');
    setEvents(null);
    api('/api/audit')
      .then((r) => { if (alive) setEvents(r); })
      .catch((e: unknown) => {
        if (!alive) return;
        if (e instanceof Error && /403|Forbidden/i.test(e.message)) setDenied(true);
        else setError(e instanceof Error ? e.message : 'Unable to load audit logs. Please try again.');
      });
    return () => { alive = false; };
  }, [reloadTick]);

  const uniqueActions = useMemo(() => {
    if (!events) return [];
    return [...new Set(events.map((e) => e.action))].sort();
  }, [events]);

  const uniqueRoles = useMemo(() => {
    if (!events) return [];
    return [...new Set(events.map((e) => e.actor_role || 'system'))].sort();
  }, [events]);

  const filtered = useMemo(() => {
    if (!events) return [];
    const q = search.trim().toLowerCase();
    return events.filter((e) => {
      if (actionFilter && e.action !== actionFilter) return false;
      const role = e.actor_role || 'system';
      if (roleFilter && role !== roleFilter) return false;
      if (!q) return true;
      const hay = [
        e.action,
        prettyAction(e.action),
        role,
        e.report_id ? `report #${e.report_id}` : '',
        (e.timestamp || '').slice(0, 19),
        formatDetails(e),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }, [events, search, actionFilter, roleFilter]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, pages);
  const sliced = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  if (denied) {
    return (
      <div className="fade-in">
        <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Audit logs</h2>
        <BentoGrid>
          <BentoCard span="span-12" label="Access restricted">
            <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
              <ShieldAlert color="var(--risk-med-ink)" aria-hidden="true" />
              <div>
                <h3>Restricted to administrators</h3>
                <p className="card-sub">Your role does not include audit-log access. Contact an administrator if you need it.</p>
              </div>
            </div>
          </BentoCard>
        </BentoGrid>
      </div>
    );
  }

  if (error) return <ErrorCard title="Unable to load audit logs." body={error} onRetry={() => setReloadTick((n) => n + 1)} />;
  if (!events) return <SkeletonGrid spans={['span-12']} />;

  return (
    <div className="fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 12, marginBottom: 14 }}>
        <div>
          <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>Audit logs</h2>
          <p className="card-sub" style={{ margin: '4px 0 0' }}>
            Sensitive victim information is never shown here - actions and metadata only.
          </p>
        </div>
        <span className="meta">
          Showing {filtered.length} of {events.length} events
        </span>
      </div>

      <BentoGrid>
        <BentoCard span="span-12" label="Filter audit logs">
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <div style={{ position: 'relative', flex: '1 1 240px' }}>
              <Search size={15} aria-hidden="true" style={{ position: 'absolute', left: 10, top: 11, color: 'var(--ink-faint)' }} />
              <input
                type="text"
                aria-label="Search audit logs"
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                placeholder="Search action, role, report ID, or case ID..."
                style={{ width: '100%', padding: '8px 10px 8px 32px', borderRadius: 8, border: '1px solid var(--line)', background: 'var(--card)', color: 'var(--ink)', fontSize: 13.5 }}
              />
            </div>

            <select
              aria-label="Filter by action"
              value={actionFilter}
              onChange={(e) => { setActionFilter(e.target.value); setPage(1); }}
              style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--line)', background: 'var(--card)', color: 'var(--ink)', fontSize: 13.5 }}
            >
              <option value="">All actions ({uniqueActions.length})</option>
              {uniqueActions.map((a) => (
                <option key={a} value={a}>{prettyAction(a)}</option>
              ))}
            </select>

            <select
              aria-label="Filter by actor role"
              value={roleFilter}
              onChange={(e) => { setRoleFilter(e.target.value); setPage(1); }}
              style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--line)', background: 'var(--card)', color: 'var(--ink)', fontSize: 13.5 }}
            >
              <option value="">All roles</option>
              {uniqueRoles.map((r) => (
                <option key={r} value={r}>{r.replace(/_/g, ' ')}</option>
              ))}
            </select>

            {(search || actionFilter || roleFilter) && (
              <button
                type="button"
                className="btn ghost"
                style={{ padding: '7px 12px', fontSize: 13 }}
                onClick={() => { setSearch(''); setActionFilter(''); setRoleFilter(''); setPage(1); }}
              >
                Clear filters
              </button>
            )}
          </div>
        </BentoCard>

        {filtered.length === 0 ? (
          <BentoCard span="span-12" label="No matching audit events">
            <EmptyState
              title="No matching audit events"
              body={events.length === 0 ? 'Actions taken by staff will appear here.' : 'Try clearing or adjusting your search filters.'}
            />
          </BentoCard>
        ) : (
          <div className="span-12">
            <div className="triage-wrap">
              <table className="triage-table" aria-label="Audit events">
                <thead>
                  <tr>
                    <th>Timestamp (UTC)</th>
                    <th>Action</th>
                    <th>Actor Role</th>
                    <th>Report</th>
                    <th>Metadata Details</th>
                  </tr>
                </thead>
                <tbody>
                  {sliced.map((e) => (
                    <tr key={e.id} style={{ cursor: 'default' }}>
                      <td style={{ whiteSpace: 'nowrap', fontSize: 12.5 }} className="meta">
                        {(e.timestamp || '').slice(0, 19).replace('T', ' ')}
                      </td>
                      <td>
                        <span className={`sla-chip ${actionCategory(e.action)}`}>
                          {prettyAction(e.action)}
                        </span>
                      </td>
                      <td style={{ textTransform: 'capitalize', fontSize: 13 }}>
                        {(e.actor_role || 'system').replace(/_/g, ' ')}
                      </td>
                      <td style={{ whiteSpace: 'nowrap', fontSize: 13 }}>
                        {e.report_id ? `#${e.report_id}` : '-'}
                      </td>
                      <td style={{ fontSize: 12.5, color: 'var(--ink-soft)', maxWidth: 440, wordBreak: 'break-word' }}>
                        {formatDetails(e)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {pages > 1 && (
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
                <span className="meta">Page {safePage} of {pages}</span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    className="btn ghost"
                    style={{ padding: '6px 12px', fontSize: 13 }}
                    disabled={safePage <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    className="btn ghost"
                    style={{ padding: '6px 12px', fontSize: 13 }}
                    disabled={safePage >= pages}
                    onClick={() => setPage((p) => Math.min(pages, p + 1))}
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </BentoGrid>
    </div>
  );
}
