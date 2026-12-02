import { useEffect, useRef, useState } from 'react';
import { Database, Lock, Activity, Eye } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, ErrorCard, SkeletonGrid } from '../components/ui';

interface ColInfo {
  name: string;
  encrypted: boolean;
  hidden: boolean;
}

interface TableSummary {
  name: string;
  row_count: number;
  columns: ColInfo[];
}

interface TableData {
  table: string;
  total: number;
  limit: number;
  offset: number;
  decrypted: boolean;
  columns: ColInfo[];
  rows: Record<string, unknown>[];
}

interface ActivityItem {
  time: string;
  table: string;
  operation: string;
  row_id: number;
  summary: string;
}

const JEV_TRIAGE_COLS = [
  'report_id',
  'risk_score',
  'risk_level',
  'jev_source',
  'jev_model',
  'jev_latency_ms',
  'needs_review',
  'attention_flag',
  'human_override',
];

export default function DataInspector() {
  const [tables, setTables] = useState<TableSummary[] | null>(null);
  const [isProd, setIsProd] = useState(false);
  const [selected, setSelected] = useState('reports');
  const [jevShortcut, setJevShortcut] = useState(false);
  const [decrypt, setDecrypt] = useState(false);
  const [tableData, setTableData] = useState<TableData | null>(null);
  const [activity, setActivity] = useState<ActivityItem[]>([]);
  const [newKeys, setNewKeys] = useState<Set<string>>(new Set());
  const seenKeysRef = useRef<Set<string>>(new Set());
  const [error, setError] = useState('');

  useEffect(() => {
    api('/api/admin/db/tables')
      .then((r) => {
        setTables(r.tables || []);
        setIsProd(Boolean(r.is_production));
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load database tables.'));
  }, []);

  useEffect(() => {
    if (!selected) return;
    let alive = true;
    setTableData(null);
    api(`/api/admin/db/table/${encodeURIComponent(selected)}?limit=25&offset=0&decrypt=${decrypt ? 'true' : 'false'}`)
      .then((r) => { if (alive) setTableData(r); })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : 'Unable to read table.'); });
    return () => { alive = false; };
  }, [selected, decrypt]);

  useEffect(() => {
    let alive = true;
    function poll() {
      api('/api/admin/db/activity')
        .then((r) => {
          if (!alive) return;
          const items: ActivityItem[] = r.items || [];
          const fresh = new Set<string>();
          items.forEach((it) => {
            const k = `${it.table}:${it.row_id}:${it.time}`;
            if (seenKeysRef.current.size > 0 && !seenKeysRef.current.has(k)) {
              fresh.add(k);
            }
          });
          seenKeysRef.current = new Set(items.map((it) => `${it.table}:${it.row_id}:${it.time}`));
          setActivity(items);
          if (fresh.size > 0) {
            setNewKeys(fresh);
            window.setTimeout(() => { if (alive) setNewKeys(new Set()); }, 1500);
          }
        })
        .catch(() => {});
    }
    poll();
    const iv = window.setInterval(poll, 3000);
    return () => { alive = false; window.clearInterval(iv); };
  }, []);

  if (error) return <ErrorCard title="Data inspector unavailable" body={error} onRetry={() => window.location.reload()} />;
  if (!tables) return <SkeletonGrid spans={['span-4', 'span-8']} />;

  const visibleCols = tableData
    ? jevShortcut && selected === 'risk_assessments'
      ? tableData.columns.filter((c) => JEV_TRIAGE_COLS.includes(c.name))
      : tableData.columns
    : [];

  return (
    <div className="fade-in">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>Data inspector</h2>
          <p className="card-sub">Read-only view for demonstration.</p>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn secondary"
            onClick={() => { setSelected('risk_assessments'); setJevShortcut(true); }}
          >
            Jev &amp; triage records
          </button>
          {!isProd && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
              <input type="checkbox" checked={decrypt} onChange={(e) => setDecrypt(e.target.checked)} />
              <Eye size={14} aria-hidden="true" /> Decrypt for demo
            </label>
          )}
        </div>
      </div>

      <BentoGrid>
        <BentoCard span="span-3" label="Database tables">
          <Eyebrow>Tables</Eyebrow>
          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 4 }}>
            {tables.map((t) => (
              <li key={t.name}>
                <button
                  type="button"
                  className="chip"
                  aria-pressed={selected === t.name}
                  onClick={() => { setSelected(t.name); setJevShortcut(false); }}
                  style={{ width: '100%', justifyContent: 'space-between', display: 'flex' }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <Database size={13} aria-hidden="true" /> {t.name}
                  </span>
                  <span style={{ fontVariantNumeric: 'tabular-nums' }}>{t.row_count}</span>
                </button>
              </li>
            ))}
          </ul>
        </BentoCard>

        <BentoCard span="span-9" label="Table rows">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <Eyebrow>{selected}{jevShortcut && selected === 'risk_assessments' ? ' · Jev & triage records' : ''}</Eyebrow>
            {tableData && <span className="card-sub" style={{ fontVariantNumeric: 'tabular-nums' }}>{tableData.total} total rows</span>}
          </div>
          {!tableData ? (
            <SkeletonGrid spans={['span-12']} />
          ) : tableData.rows.length === 0 ? (
            <p className="card-sub">No rows in {selected}.</p>
          ) : (
            <div style={{ overflowX: 'auto', marginTop: 8 }}>
              <table className="triage-table">
                <thead>
                  <tr>
                    {visibleCols.map((c) => (
                      <th key={c.name}>
                        {c.name}{' '}
                        {c.encrypted && <span className="sla-chip soon" style={{ fontSize: 10 }}>encrypted</span>}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {tableData.rows.map((row, idx) => (
                    <tr key={String(row.id ?? idx)}>
                      {visibleCols.map((c) => {
                        const val = row[c.name];
                        const isEnc = c.encrypted && !tableData.decrypted;
                        return (
                          <td
                            key={c.name}
                            style={{
                              fontFamily: isEnc || c.hidden ? 'monospace' : undefined,
                              color: isEnc || c.hidden ? 'var(--ink-soft)' : undefined,
                              fontSize: 12,
                              maxWidth: 240,
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}
                          >
                            {c.encrypted && <Lock size={11} aria-hidden="true" style={{ marginRight: 4 }} />}
                            {val == null ? '—' : typeof val === 'object' ? JSON.stringify(val) : String(val)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </BentoCard>

        <BentoCard span="span-12" label="Live activity">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Activity size={15} aria-hidden="true" />
            <Eyebrow>Live Activity (metadata only · polls every 3s)</Eyebrow>
          </div>
          {activity.length === 0 ? (
            <p className="card-sub">No recent database activity.</p>
          ) : (
            <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 6, marginTop: 8 }}>
              {activity.map((it) => {
                const k = `${it.table}:${it.row_id}:${it.time}`;
                const isNew = newKeys.has(k);
                return (
                  <li
                    key={k}
                    style={{
                      padding: '6px 10px',
                      borderRadius: 8,
                      border: '1px solid var(--line)',
                      background: isNew ? '#eef2ff' : '#ffffff',
                      transition: 'background 1.5s ease-out',
                      display: 'flex',
                      justifyContent: 'space-between',
                      gap: 10,
                      flexWrap: 'wrap',
                      fontSize: 13,
                    }}
                  >
                    <span>
                      <strong>[{it.table}]</strong> {it.operation} #{it.row_id} — {it.summary}
                    </span>
                    <span className="card-sub" style={{ fontVariantNumeric: 'tabular-nums' }}>
                      {it.time.slice(0, 19).replace('T', ' ')}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
