import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { API, api, authHeaders } from '../api';
import { BentoGrid, BentoCard, Eyebrow, StatCard, ScoreBar, ErrorCard, SkeletonGrid } from '../components/ui';

interface InsightsData {
  total_cases: number;
  unassigned_high_count: number;
  overdue_count: number;
  needs_review_count: number;
  sla_compliance_pct: number;
  median_first_response_minutes: number | null;
  by_band: Record<string, number>;
  by_status: Record<string, number>;
  human_vs_ai: {
    total_analysed: number;
    overridden_count: number;
    agreement_rate: number;
    override_up: number;
    override_down: number;
  };
  jev: {
    live_share: number;
    offline_share: number;
    unavailable_share: number;
    live_count: number;
    offline_count: number;
    unavailable_count: number;
    avg_confidence: number | null;
    low_confidence_rate: number;
    jev_local_disagreement_rate: number;
    avg_latency_ms: number | null;
    attention_flag_count: number;
  };
  closed_reason_distribution: Record<string, number>;
  cases_per_day: { date: string; count: number }[];
}

export default function Insights({
  onOpenQueue,
}: {
  onOpenQueue?: (tab: 'unassigned' | 'overdue' | 'needs_review' | 'all') => void;
}) {
  const [data, setData] = useState<InsightsData | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api('/api/admin/insights')
      .then(setData)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load insights.'));
  }, []);

  async function exportCsv() {
    const res = await fetch(`${API}/api/admin/export.csv`, { headers: authHeaders() });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'safereport_insights.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  if (error) return <ErrorCard title="Insights restricted" body={error} onRetry={() => window.location.reload()} />;
  if (!data) return <SkeletonGrid />;

  const total = Math.max(1, data.total_cases);
  const hv = data.human_vs_ai;
  const jev = data.jev;
  const maxDay = Math.max(1, ...data.cases_per_day.map((d) => d.count));

  return (
    <div className="fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>Insights</h2>
          <p className="card-sub">Aggregate operational &amp; decision-support metrics (counts only, no PII).</p>
        </div>
        <button className="btn secondary" onClick={exportCsv}>
          <Download size={16} strokeWidth={1.5} aria-hidden="true" /> Export aggregate CSV
        </button>
      </div>

      <BentoGrid>
        <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('unassigned')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('unassigned'); }} style={{ display: 'contents' }}>
          <StatCard label="Unassigned HIGH" value={data.unassigned_high_count} sub="View unassigned" />
        </div>
        <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('overdue')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('overdue'); }} style={{ display: 'contents' }}>
          <StatCard label="Overdue" value={data.overdue_count} sub="View overdue" />
        </div>
        <div role="button" tabIndex={0} className="span-3 clickable" onClick={() => onOpenQueue?.('needs_review')} onKeyDown={(e) => { if (e.key === 'Enter') onOpenQueue?.('needs_review'); }} style={{ display: 'contents' }}>
          <StatCard label="Needs review" value={data.needs_review_count} sub="View needs review" />
        </div>
        <StatCard
          label="SLA & response"
          value={`${data.sla_compliance_pct}%`}
          sub={`Median response: ${data.median_first_response_minutes != null ? `${data.median_first_response_minutes}m` : '—'}`}
        />

        <BentoCard span="span-6" label="Human oversight">
          <Eyebrow>Human Oversight</Eyebrow>
          <div className="mini-grid">
            <div className="mini"><Eyebrow>Agreement rate</Eyebrow><strong>{hv.agreement_rate}%</strong></div>
            <div className="mini"><Eyebrow>Analysed / overridden</Eyebrow><strong>{hv.total_analysed} / {hv.overridden_count}</strong></div>
            <div className="mini"><Eyebrow>Overridden up</Eyebrow><strong>{hv.override_up}</strong></div>
            <div className="mini"><Eyebrow>Overridden down</Eyebrow><strong>{hv.override_down}</strong></div>
          </div>
          <div style={{ marginTop: 12 }}>
            <div className="card-sub" style={{ marginBottom: 4 }}>Agreement vs Override</div>
            <div style={{ display: 'flex', height: 10, borderRadius: 99, overflow: 'hidden', background: 'var(--line)' }}>
              <div style={{ width: `${hv.agreement_rate}%`, background: 'var(--navy-800)' }} />
              <div style={{ width: `${Math.max(0, 100 - hv.agreement_rate)}%`, background: 'var(--risk-med-ink)' }} />
            </div>
          </div>
        </BentoCard>

        <BentoCard span="span-6" label="Decision-model health">
          <Eyebrow>Decision-Model Health</Eyebrow>
          {jev.live_count === 0 ? (
            <p className="card-sub">
              <strong>No live Jev analyses yet</strong> — current estimates are from local rules (offline).
            </p>
          ) : (
            <p className="card-sub">
              Source share: <strong>{jev.live_share}% live</strong> · {jev.offline_share}% offline · {jev.unavailable_share}% unavailable
            </p>
          )}
          <div style={{ display: 'flex', height: 10, borderRadius: 99, overflow: 'hidden', background: 'var(--line)', marginBottom: 12 }}>
            <div style={{ width: `${jev.live_share}%`, background: 'var(--navy-800)' }} />
            <div style={{ width: `${jev.offline_share}%`, background: 'var(--blue-muted)' }} />
            <div style={{ width: `${jev.unavailable_share}%`, background: 'var(--risk-high-ink)' }} />
          </div>
          <div className="mini-grid">
            <div className="mini">
              <Eyebrow>Avg confidence</Eyebrow>
              <strong>{jev.live_count === 0 ? '—' : jev.avg_confidence != null ? `${Math.round(jev.avg_confidence * 100)}%` : '—'}</strong>
            </div>
            <div className="mini">
              <Eyebrow>Low-confidence rate</Eyebrow>
              <strong>{jev.low_confidence_rate}%</strong>
            </div>
            <div className="mini">
              <Eyebrow>Jev vs local disagree</Eyebrow>
              <strong>{jev.jev_local_disagreement_rate}%</strong>
            </div>
            <div className="mini">
              <Eyebrow>Avg latency / attention</Eyebrow>
              <strong>{jev.avg_latency_ms != null ? `${jev.avg_latency_ms}ms` : '—'} · {jev.attention_flag_count}</strong>
            </div>
          </div>
        </BentoCard>

        <BentoCard span="span-12" label="Volume">
          <Eyebrow>Volume (Last 14 Days)</Eyebrow>
          <svg
            viewBox="0 0 560 90"
            width="100%"
            height="90"
            role="img"
            aria-label="Cases created per day over the last 14 days"
            style={{ display: 'block', marginBottom: 14 }}
          >
            {data.cases_per_day.map((d, idx) => {
              const barH = Math.max(2, Math.round((d.count / maxDay) * 64));
              const x = idx * 40 + 6;
              const y = 72 - barH;
              return (
                <g key={d.date}>
                  <rect x={x} y={y} width={28} height={barH} rx={3} fill="var(--navy-800)" />
                  <text x={x + 14} y={86} textAnchor="middle" fontSize="9" fill="var(--ink-faint)">
                    {d.date.slice(5)}
                  </text>
                </g>
              );
            })}
          </svg>

          <div className="mini-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
            <div className="mini">
              <Eyebrow>Cases by band</Eyebrow>
              {(['HIGH', 'MEDIUM', 'LOW', 'UNASSESSED'] as const).map((b) => {
                const count = data.by_band[b] || 0;
                return (
                  <div className="dist-row" key={b}>
                    <span>{b}</span>
                    <ScoreBar score={Math.round((count / total) * 100)} level={b === 'UNASSESSED' ? null : b} />
                    <strong>{count}</strong>
                  </div>
                );
              })}
            </div>
            <div className="mini">
              <Eyebrow>Closed reasons</Eyebrow>
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13 }}>
                {Object.entries(data.closed_reason_distribution).map(([k, v]) => (
                  <li key={k}>{k.replace(/_/g, ' ')}: <strong>{v}</strong></li>
                ))}
              </ul>
            </div>
          </div>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
