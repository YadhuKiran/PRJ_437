import { useEffect, useState } from 'react';
import { api } from '../api';
import {
  BentoGrid, BentoCard, Eyebrow, StatCard, RiskBadge,
  SecurityLine, SkeletonGrid, ErrorCard, EmptyState, ScoreBar,
} from '../components/ui';
import type { ReportItem, AuditEvent } from '../types';

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

export default function Dashboard({ onOpen, onOpenQueue, onViewAudit, onUrgent }: {
  onOpen: (id: number) => void;
  onOpenQueue?: (tab: 'unassigned' | 'overdue' | 'needs_review' | 'all') => void;
  onViewAudit: () => void;
  onUrgent: (n: number) => void;
}) {
  const [items, setItems] = useState<ReportItem[] | null>(null);
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);

  const role = localStorage.getItem('role') || '';
  const username = localStorage.getItem('username') || '';

  useEffect(() => {
    let alive = true;
    setError('');
    setItems(null);
    api('/api/reports?sort=priority&page=1&page_size=100')
      .then((r) => { if (alive) setItems(Array.isArray(r) ? r : (r.items || [])); })
      .catch((e: unknown) => {
        if (alive) setError(e instanceof Error ? e.message : 'Unable to load cases. Please try again.');
      });
    if (role === 'admin') {
      api('/api/audit').then((r) => { if (alive) setEvents(r.slice(0, 6)); }).catch(() => { if (alive) setEvents([]); });
    }
    return () => { alive = false; };
  }, [role, reloadTick]);

  useEffect(() => {
    if (items) onUrgent(items.filter((r) => r.risk_level === 'HIGH' && r.status !== 'closed').length);
  }, [items, onUrgent]);

  if (error) return <ErrorCard title="Unable to load the dashboard." body={error} onRetry={() => setReloadTick((n) => n + 1)} />;
  if (!items) return <SkeletonGrid />;

  const total = items.length;
  const fresh = items.filter((r) => r.status === 'new').length;
  const high = items.filter((r) => r.risk_level === 'HIGH').length;
  const urgent = items.filter((r) => r.risk_level === 'HIGH' && r.status !== 'closed');
  const unassignedHigh = items.filter((r) => (r.final_level || r.risk_level) === 'HIGH' && !r.assigned_to && r.status !== 'closed').length;
  const overdueCount = items.filter((r) => r.is_overdue).length;
  const needsReviewCount = items.filter((r) => r.needs_review).length;
  const dist = (['HIGH', 'MEDIUM', 'LOW'] as const).map((l) => ({
    level: l, n: items.filter((r) => r.risk_level === l).length,
  }));
  const unassessed = items.filter((r) => !r.risk_level).length;
  const priority = [...items].slice(0, 4);
  const todaysFocus = items
    .filter((r) => r.status !== 'closed' && (role === 'admin' || !username || r.assigned_to === username))
    .slice(0, 5);

  const canSeeTriageStats = role === 'admin' || role === 'case_handler';

  return (
    <div className="fade-in">
      {role === 'admin' && unassignedHigh > 0 && (
        <div
          role="status"
          style={{
            marginBottom: 14, padding: '10px 14px', borderRadius: 'var(--r-inner)',
            background: 'var(--risk-high-bg)', border: '1px solid #fecaca',
            color: 'var(--risk-high-ink)', fontWeight: 600, fontSize: 14,
          }}
        >
          {unassignedHigh} high-risk case{unassignedHigh === 1 ? ' has' : 's have'} no owner.
        </div>
      )}
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>
        {greeting()}, {username || 'Case Handler'}
      </h2>
      <p className="card-sub">Here&rsquo;s what needs your attention today.</p>

      <BentoGrid>
        <StatCard label="Total cases" value={total} sub={`${fresh} new`} />
        {canSeeTriageStats ? (
          <>
            <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('unassigned')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('unassigned'); }} style={{ display: 'contents' }}>
              <StatCard label="Unassigned HIGH" value={unassignedHigh} sub="Open queue" />
            </div>
            <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('overdue')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('overdue'); }} style={{ display: 'contents' }}>
              <StatCard label="Overdue" value={overdueCount} sub="Open overdue" />
            </div>
            <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('needs_review')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('needs_review'); }} style={{ display: 'contents' }}>
              <StatCard label="Needs review" value={needsReviewCount} sub={`${urgent.length} open HIGH`} />
            </div>
          </>
        ) : (
          <StatCard label="High risk" value={high} sub={`${urgent.length} open`} />
        )}

        <BentoCard span="span-12" label="Today's focus">
          <Eyebrow>Today&rsquo;s Focus</Eyebrow>
          {todaysFocus.length === 0 ? (
            <EmptyState title="No open focus cases" body="No open cases assigned right now." />
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {todaysFocus.map((r) => (
                <li
                  key={r.id}
                  onClick={() => onOpen(r.id)}
                  style={{
                    padding: '10px 12px', borderRadius: 10, border: '1px solid var(--line)',
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap', cursor: 'pointer',
                  }}
                >
                  <div>
                    <strong>{r.case_id}</strong>{' '}
                    <RiskBadge level={r.final_level || r.risk_level} score={r.risk_score} />
                    <div className="card-sub" style={{ marginTop: 2, fontSize: 12 }}>
                      {(r.priority_reasons || []).join(' · ') || 'Standard priority'}
                    </div>
                  </div>
                  <span className="chip" style={{ fontVariantNumeric: 'tabular-nums' }}>
                    Priority {r.priority_score != null ? Math.round(r.priority_score) : '—'}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </BentoCard>

        <BentoCard span="span-7" label="Priority cases">
          <Eyebrow>Priority Cases</Eyebrow>
          {priority.length === 0 ? (
            <EmptyState title="No priority cases" body="Everything requiring immediate attention has been reviewed." />
          ) : (
            <div style={{ display: 'grid', gap: 12 }}>
              {priority.map((r) => (
                <div
                  key={r.id} role="button" tabIndex={0} className="card clickable"
                  style={{ padding: '14px 16px', margin: 0 }}
                  onClick={() => onOpen(r.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter') onOpen(r.id); }}
                  aria-label={`Open case ${r.case_id}`}
                >
                  <div className="case-card-top">
                    <span className="case-id">{r.case_id}</span>
                    <RiskBadge level={r.risk_level} score={r.risk_score} />
                  </div>
                  <div className="score-row">
                    <ScoreBar score={r.risk_score} level={r.risk_level} />
                  </div>
                  <div className="meta" style={{ marginTop: 6 }}>
                    {r.status.replace(/_/g, ' ')} · {r.created_at?.slice(0, 10)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </BentoCard>

        <BentoCard span="span-5" label="AI risk distribution">
          <Eyebrow>AI Risk Distribution</Eyebrow>
          {dist.map((d) => {
            const pct = total ? Math.round((d.n / total) * 100) : 0;
            return (
              <div className="dist-row" key={d.level}>
                <span><RiskBadge level={d.level} /></span>
                <ScoreBar score={pct} level={d.level} />
                <strong>{d.n}</strong>
              </div>
            );
          })}
          <p className="meta">{unassessed} case{unassessed === 1 ? '' : 's'} awaiting AI assessment.</p>
        </BentoCard>

        <BentoCard span="span-6" label="Recent activity">
          <Eyebrow>Recent Activity</Eyebrow>
          {role !== 'admin' ? (
            <p className="card-sub">Full activity history is available to administrators. Latest cases appear in Priority Cases.</p>
          ) : !events ? (
            <p className="card-sub">Loading activity…</p>
          ) : events.length === 0 ? (
            <p className="card-sub">No recent activity.</p>
          ) : (
            <ol className="timeline">
              {events.map((e) => (
                <li key={e.id} className="done">
                  <span className="t-dot" aria-hidden="true" />
                  <div className="t-time">{e.timestamp?.slice(11, 16)} · {e.timestamp?.slice(0, 10)}</div>
                  <div className="t-action">{prettyAction(e.action)}</div>
                  <div className="t-sub">{e.actor_role || 'system'}{e.report_id ? ` · report #${e.report_id}` : ''}</div>
                </li>
              ))}
            </ol>
          )}
          {role === 'admin' && (
            <button className="btn ghost" onClick={onViewAudit} style={{ marginTop: 8 }}>View all audit logs</button>
          )}
        </BentoCard>

        <BentoCard span="span-6" label="System security">
          <Eyebrow>System Security</Eyebrow>
          <div style={{ display: 'grid', gap: 10 }}>
            <SecurityLine text="Encrypted communication (JWT-secured API)" />
            <SecurityLine text="Role-based access control active" />
            <SecurityLine text="Audit logging enabled" />
            <SecurityLine text="Victim narratives excluded from logs" />
          </div>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}

function prettyAction(a: string): string {
  return a.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
