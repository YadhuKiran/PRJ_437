import { useCallback, useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { api, ApiError } from '../api';
import type { SupportDirectoryOut } from '../types';

export default function SupportDirectory({ reportId }: { reportId: number }) {
  const [region, setRegion] = useState('');
  const [service, setService] = useState('');
  const [data, setData] = useState<SupportDirectoryOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    const params = new URLSearchParams();
    if (region) params.set('region', region);
    if (service) params.set('service', service);
    const suffix = params.toString();
    try {
      const r = await api<SupportDirectoryOut>(
        `/api/reports/${reportId}/support-directory${suffix ? `?${suffix}` : ''}`,
      );
      setData(r);
    } catch (e: unknown) {
      if (!(e instanceof ApiError && e.status === 401)) {
        setError(e instanceof Error ? e.message : 'Unable to load the support directory.');
      }
    } finally {
      setLoading(false);
    }
  }, [reportId, region, service]);

  useEffect(() => { load(); }, [load]);

  const regions = Array.from(new Set((data?.entries || []).map((item) => item.region))).sort();
  const services = Array.from(new Set((data?.entries || []).flatMap((item) => item.services))).sort();

  return (
    <section className="panel detail-analysis" aria-labelledby="support-directory-title">
      <div className="panel-head">
        <h2 id="support-directory-title">Referral directory</h2>
        <span className="card-sub">Deployment-configured · no contact or appointment action</span>
      </div>
      <p className="restricted-note">
        {data?.notice || 'SafeReport does not contact anyone, make appointments, or send case details.'}
      </p>

      <form
        className="safety-actions"
        onSubmit={(e) => { e.preventDefault(); load(); }}
      >
        <label className="field" htmlFor="support-region">
          <span>Region</span>
          <select id="support-region" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">All configured regions</option>
            {regions.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <label className="field" htmlFor="support-service">
          <span>Service</span>
          <select id="support-service" value={service} onChange={(e) => setService(e.target.value)}>
            <option value="">All services</option>
            {services.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <button className="btn btn-compact" type="submit" disabled={loading}>
          <Search size={16} aria-hidden="true" /> Filter
        </button>
        <button className="btn ghost btn-compact" type="button" onClick={load} disabled={loading}>
          <svg
            width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
            aria-hidden="true"
          >
            <line x1="6" y1="6" x2="18" y2="18"></line>
            <line x1="18" y1="6" x2="6" y2="18"></line>
          </svg>
          Refresh
        </button>
      </form>

      {error && <p className="error-text" role="alert">{error}</p>}
      {loading && <p className="card-sub">Loading referral directory…</p>}

      {!loading && data && !data.configured && (
        <p className="card-sub">
          No referral entries are configured for this deployment. Static support cards remain available.
        </p>
      )}

      {!loading && data?.configured && data.entries.length === 0 && (
        <p className="card-sub">No referral entries match these filters.</p>
      )}

      {!loading && data && data.entries.length > 0 && (
        <ul className="plain-list">
          {data.entries.map((item) => (
            <li key={item.id} className="support-entry">
              <strong>{item.name}</strong>
              <span className="entry-meta">· {item.region} · {item.services.join(', ')}</span>
              <p>{item.summary}</p>
              <p className="entry-contact">{item.contact_label}: {item.contact_value}</p>
              <p className="entry-availability">{item.availability}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}