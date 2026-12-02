import { useEffect, useState } from 'react';
import { ShieldCheck, KeyRound, Cpu } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, ErrorCard, SkeletonGrid } from '../components/ui';
import type { AiStatus } from '../types';

/* Staff security page: Jev status, live verification panel, and own-password change. */
export default function Security({ onOpenTeam }: { onOpenTeam?: () => void }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [statusError, setStatusError] = useState('');
  const [reloadTick, setReloadTick] = useState(0);
  const [verify, setVerify] = useState('');
  const [verifyDetail, setVerifyDetail] = useState<{
    jev_source?: string;
    jev_model?: string;
    jev_latency_ms?: number;
    jev_answers?: Record<string, { type: string; answer: unknown; confidence?: number | null }>;
    meta?: { jev_error?: string };
  } | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [oldPw, setOldPw] = useState('');
  const [newPw, setNewPw] = useState('');
  const [msg, setMsg] = useState('');
  const [pwMsg, setPwMsg] = useState('');
  const role = localStorage.getItem('role');
  const canVerify = role === 'admin' || role === 'case_handler';
  const isAdmin = role === 'admin';

  useEffect(() => {
    let alive = true;
    setStatusError('');
    api('/api/ai/status')
      .then((r) => { if (alive) setStatus(r); })
      .catch((e: unknown) => {
        if (alive) {
          setStatus(null);
          setStatusError(e instanceof Error ? e.message : 'Please try again.');
        }
      });
    return () => { alive = false; };
  }, [reloadTick]);

  async function runVerify() {
    setMsg('');
    setVerifying(true);
    try {
      const r = await api('/api/ai/verify', { method: 'POST', body: JSON.stringify({}) });
      setVerify(`${r.score}/100 ${r.level} - ${(r.reasons || []).join(', ') || 'no strong indicators'}`);
      setVerifyDetail(r);
    } catch (e: unknown) {
      setMsg(e instanceof Error ? e.message : 'Verification failed.');
    } finally {
      setVerifying(false);
    }
  }

  async function changePw() {
    setPwMsg('');
    try {
      await api('/api/auth/change-password', {
        method: 'POST', body: JSON.stringify({ old_password: oldPw, new_password: newPw }),
      });
      setPwMsg('Password updated.');
      setOldPw('');
      setNewPw('');
    } catch (e: unknown) {
      setPwMsg(e instanceof Error ? e.message : 'Password change failed.');
    }
  }

  if (statusError) return <ErrorCard title="Unable to load AI status." body={statusError} onRetry={() => setReloadTick((n) => n + 1)} />;
  if (!status) return <SkeletonGrid />;

  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Security &amp; Decision Model</h2>
      <p className="card-sub">Jev wiring, live verification, and account security.</p>
      <BentoGrid>
        <BentoCard span="span-7" label="Decision model status">
          <Eyebrow><Cpu size={16} strokeWidth={1.5} aria-hidden="true" /> Decision Model</Eyebrow>
          <p><strong>Provider:</strong> {status.provider} · <strong>Model snapshot:</strong> {status.model_snapshot || status.model}</p>
          <p>
            <strong>Privacy mode:</strong> {status.privacy_mode || 'Cloud'} ·{' '}
            <strong>Status:</strong> {status.jev_configured ? `Configured (${status.key_hint})` : 'Not configured - offline local rules'}
          </p>
          <p className="card-sub" style={{ wordBreak: 'break-all' }}>Host: {status.jev_host}</p>
          <p className="card-sub">{status.note}</p>
          {canVerify && (
            <div style={{ marginTop: 12 }}>
              <button className="btn" onClick={runVerify} disabled={verifying}>
                <ShieldCheck size={16} strokeWidth={1.5} aria-hidden="true" /> {verifying ? 'Verifying…' : 'Verify live Jev on demo case'}
              </button>
              {verify && <p style={{ marginTop: 8 }}><strong>Result:</strong> {verify}</p>}
              {verifyDetail?.jev_answers && (
                <div className="card navy" style={{ marginTop: 12, padding: 14 }}>
                  <div className="card-sub" style={{ marginBottom: 8 }}>
                    Source: <strong>{verifyDetail.jev_source === 'live' ? `Jev live (${verifyDetail.jev_model || 'jev-latest'})` : 'Local rules (offline estimate)'}</strong>
                    {verifyDetail.jev_latency_ms != null ? ` · ${verifyDetail.jev_latency_ms}ms` : ''}
                  </div>
                  {verifyDetail.jev_source !== 'live' && verifyDetail.meta?.jev_error && (
                    <div className="card-sub" style={{ marginBottom: 8, color: '#fde68a' }}>
                      Live fallback reason: {verifyDetail.meta.jev_error}
                    </div>
                  )}
                  {Object.entries(verifyDetail.jev_answers).map(([qid, ans]) => {
                    const isNoul = ans.type === 'noul' && typeof ans.answer === 'number';
                    const pct = isNoul ? Math.round(Number(ans.answer) * 100) : 0;
                    return (
                      <div className="prob-row" key={qid}>
                        <span style={{ fontSize: 13 }}>{qid.replace(/_/g, ' ')}</span>
                        {isNoul ? (
                          <div className="prob-track"><div className="prob-fill" style={{ width: `${pct}%` }} /></div>
                        ) : (
                          <strong style={{ fontSize: 13, textTransform: 'capitalize' }}>{String(ans.answer || '-')}</strong>
                        )}
                        <span style={{ fontSize: 12, textAlign: 'right' }}>
                          {isNoul ? `${pct}%` : ans.confidence != null ? `${Math.round(ans.confidence * 100)}%` : '-'}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
              {msg && <p className="error-text" role="alert">{msg}</p>}
            </div>
          )}
        </BentoCard>

        <BentoCard span="span-5" label="Change password">
          <Eyebrow><KeyRound size={16} strokeWidth={1.5} aria-hidden="true" /> Change Password</Eyebrow>
          <div className="field">
            <label htmlFor="old-pw">Current password</label>
            <input id="old-pw" type="password" value={oldPw} onChange={(e) => setOldPw(e.target.value)} autoComplete="current-password" />
          </div>
          <div className="field">
            <label htmlFor="new-pw">New password (min 8 characters)</label>
            <input id="new-pw" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} autoComplete="new-password" />
          </div>
          <button className="btn secondary" onClick={changePw} disabled={oldPw.length === 0 || newPw.length < 8}>
            Update password
          </button>
          {pwMsg && <p style={{ marginTop: 8 }} role="status">{pwMsg}</p>}

          {isAdmin && (
            <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--line)' }}>
              <p className="card-sub">Staff creation and password resets live in Team &amp; Workload.</p>
              {onOpenTeam && (
                <button className="btn ghost" onClick={onOpenTeam}>Open Team &amp; Workload</button>
              )}
            </div>
          )}
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
