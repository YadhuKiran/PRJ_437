import { useCallback, useEffect, useState } from 'react';
import { BookOpen, RefreshCw, Search } from 'lucide-react';
import { api, ApiError } from '../api';
import type {
  LegalRightsCollection,
  LegalRightsResponse,
  LegalRightsResult,
  LegalRightsTopic,
} from '../types';

export default function LegalRights({ reportId }: { reportId: number }) {
  const [topics, setTopics] = useState<LegalRightsTopic[]>([]);
  const [disclaimer, setDisclaimer] = useState('');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [results, setResults] = useState<LegalRightsResult[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const r = await api<LegalRightsCollection>(`/api/reports/${reportId}/legal-rights/topics`);
      setTopics(r.items);
      setDisclaimer(r.disclaimer);
    } catch (e: unknown) {
      if (!(e instanceof ApiError && e.status === 401)) {
        setError(e instanceof Error ? e.message : 'Unable to load legal-rights information.');
      }
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => { load(); }, [load]);

  function toggleTopic(id: string) {
    setSelected((prev) => prev.includes(id) ? prev.filter((value) => value !== id) : [...prev, id]);
  }

  async function retrieve(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!confirmed) return;
    setBusy(true);
    setError('');
    setResults(null);
    try {
      const r = await api<LegalRightsResponse>(`/api/reports/${reportId}/legal-rights/retrieve`, {
        method: 'POST',
        body: JSON.stringify({
          query: query.trim(),
          topic_ids: selected,
          confirm_understood: true,
        }),
      });
      setResults(r.items);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Unable to retrieve legal-rights information.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel detail-analysis" aria-labelledby="legal-rights-title">
      <div className="panel-head">
        <h2 id="legal-rights-title">Legal rights information</h2>
        <span className="card-sub">Static prototype · no external lookup · no contact</span>
      </div>
      <p className="restricted-note">{disclaimer || 'General information only, not legal advice.'}</p>

      <form onSubmit={retrieve} className="safety-actions">
        <label className="field" htmlFor="legal-query">
          <span>What would you like explained?</span>
          <input
            id="legal-query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            maxLength={200}
            placeholder="For example: housing or documents"
            disabled={busy || loading}
          />
        </label>
        <button className="btn btn-compact" type="submit" disabled={busy || loading || !confirmed}>
          <Search size={16} aria-hidden="true" />
          Show general information
        </button>
        <button
          className="btn ghost btn-compact"
          type="button"
          onClick={load}
          disabled={busy || loading}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Refresh topics
        </button>
        <label className="field">
          <span>
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
              disabled={busy || loading}
            />
            {' '}I understand this is general information, not legal advice, and SafeReport will not contact anyone.
          </span>
        </label>
      </form>

      <div className="mini-grid">
        {topics.map((topic) => (
          <label className="mini" key={topic.id}>
            <input
              type="checkbox"
              checked={selected.includes(topic.id)}
              onChange={() => toggleTopic(topic.id)}
              disabled={busy || loading}
            />
            <span className="label">{topic.title}</span>
            <span className="card-sub">{topic.summary}</span>
          </label>
        ))}
      </div>

      {error && <p className="error-text" role="alert">{error}</p>}

      {results !== null && (
        <div className="plain-list">
          <p className="card-sub" role="status">
            <BookOpen size={14} aria-hidden="true" /> {results.length} general information item(s) shown.
          </p>
          {results.length === 0 ? (
            <p className="card-sub">No matching general information is available in this prototype.</p>
          ) : (
            results.map((item) => (
              <article className="mini" key={item.id}>
                <h3>{item.title}</h3>
                <p>{item.body}</p>
                <p className="card-sub">
                  Source: {item.source_label} · {item.source_status}
                </p>
              </article>
            ))
          )}
        </div>
      )}
    </section>
  );
}
