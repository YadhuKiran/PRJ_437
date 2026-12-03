import { useEffect, useState } from 'react';
import { Play } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, StatCard, ErrorCard, SkeletonGrid } from '../components/ui';

interface EvalRunData {
  id: number;
  provider: string;
  ran_at: string;
  n: number;
  metrics: {
    n: number;
    level_accuracy: number;
    high_recall: number;
    per_indicator: Record<string, { precision: number; recall: number; f1: number; tp: number; fp: number; fn: number }>;
    confusion_matrix: Record<string, Record<string, number>>;
    misclassified: { id: string; lang: string; category: string; expected: string; predicted: string; score: number }[];
    note?: string;
  };
}

export default function Evaluation() {
  const [run, setRun] = useState<EvalRunData | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  function loadLatest() {
    api('/api/admin/evaluation/latest')
      .then((r) => setRun(r.run || null))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load evaluation results.'));
  }

  useEffect(() => { loadLatest(); }, []);

  async function runEval(provider: 'offline' | 'live') {
    setBusy(true);
    setMsg('');
    try {
      const res = await api(`/api/admin/evaluation/run?provider=${provider}`, { method: 'POST' });
      setRun(res);
      setMsg(
        res.metrics?.note
          ? `Completed ${provider} evaluation on ${res.n} cases. ${res.metrics.note}`
          : `Completed ${provider} evaluation on ${res.n} cases.`,
      );
    } catch (e: unknown) {
      setMsg(e instanceof Error ? e.message : 'Evaluation run failed.');
    } finally {
      setBusy(false);
    }
  }

  if (error) return <ErrorCard title="Evaluation restricted" body={error} onRetry={loadLatest} />;
  if (run === undefined) return <SkeletonGrid spans={['span-3', 'span-3', 'span-3', 'span-3', 'span-12']} />;

  const m = run?.metrics;
  const levels = ['LOW', 'MEDIUM', 'HIGH'] as const;

  return (
    <div className="fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>Evaluation</h2>
          <p className="card-sub">Synthetic labeled dataset, 41 cases. Indicative only.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="btn" disabled={busy} onClick={() => runEval('offline')}>
            <Play size={15} aria-hidden="true" /> {busy ? 'Running…' : 'Run offline evaluation'}
          </button>
          <button type="button" className="btn secondary" disabled={busy} onClick={() => runEval('live')}>
            Run live Jev evaluation
          </button>
        </div>
      </div>
      {msg && <p role="status" style={{ fontWeight: 600, color: 'var(--navy-800)' }}>{msg}</p>}

      {!run || !m ? (
        <BentoGrid>
          <BentoCard span="span-12" label="No evaluation run yet">
            <Eyebrow>No Evaluation Run Yet</Eyebrow>
            <p className="card-sub">Click &ldquo;Run offline evaluation&rdquo; to benchmark the pipeline on the 41-case synthetic dataset.</p>
          </BentoCard>
        </BentoGrid>
      ) : (
        <BentoGrid>
          <StatCard label="Level accuracy" value={`${Math.round(m.level_accuracy * 1000) / 10}%`} sub={`${run.provider} · ${run.n} cases`} />
          <StatCard label="HIGH recall" value={`${Math.round(m.high_recall * 1000) / 10}%`} sub="High-risk sensitivity" />
          <StatCard label="Misclassified" value={m.misclassified.length} sub={`Run #${run.id}`} />
          <StatCard label="Ran at" value={run.ran_at.slice(0, 10)} sub={run.ran_at.slice(11, 16) + ' UTC'} />

          <BentoCard span="span-6" label="Per-indicator F1">
            <Eyebrow>Per-Indicator F1</Eyebrow>
            {Object.entries(m.per_indicator).map(([k, v]) => {
              const pct = Math.round(v.f1 * 100);
              return (
                <div className="prob-row" key={k}>
                  <span style={{ fontSize: 13 }}>{k.replace(/_/g, ' ')}</span>
                  <div className="prob-track"><div className="prob-fill" style={{ width: `${pct}%` }} /></div>
                  <span style={{ fontSize: 12, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{pct}%</span>
                </div>
              );
            })}
          </BentoCard>

          <BentoCard span="span-6" label="Confusion matrix">
            <Eyebrow>3×3 Confusion Matrix (Expected vs Predicted)</Eyebrow>
            <table className="triage-table" style={{ marginTop: 8 }}>
              <thead>
                <tr>
                  <th>Expected \ Pred</th>
                  {levels.map((l) => <th key={l}>{l}</th>)}
                </tr>
              </thead>
              <tbody>
                {levels.map((exp) => (
                  <tr key={exp}>
                    <td><strong>{exp}</strong></td>
                    {levels.map((pred) => (
                      <td key={pred} style={{ fontVariantNumeric: 'tabular-nums' }}>
                        {m.confusion_matrix?.[exp]?.[pred] ?? 0}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </BentoCard>

          <BentoCard span="span-12" label="Misclassified cases">
            <Eyebrow>Misclassified IDs ({m.misclassified.length})</Eyebrow>
            {m.misclassified.length === 0 ? (
              <p className="card-sub">No misclassified cases.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 6 }}>
                {m.misclassified.map((mc) => (
                  <li key={mc.id} style={{ fontSize: 13 }}>
                    <strong>{mc.id}</strong> ({mc.lang} / {mc.category}): expected <strong>{mc.expected}</strong>, predicted <strong>{mc.predicted}</strong> (score {mc.score})
                  </li>
                ))}
              </ul>
            )}
          </BentoCard>
        </BentoGrid>
      )}
    </div>
  );
}
