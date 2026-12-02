import { useEffect, useState } from 'react';
import { Users, UserPlus, KeyRound } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, ErrorCard, SkeletonGrid } from '../components/ui';

interface HandlerRow {
  id: number;
  username: string;
  role: string;
  is_active?: boolean;
  is_available?: boolean;
  open_cases: number;
  overdue_count: number;
  needs_review_count: number;
  avg_first_response_minutes: number | null;
  median_first_response_minutes: number | null;
  closed_last_30_days: number;
}

interface PreviewCandidate {
  id: number;
  username: string;
  open_count: number;
  closed_count: number;
  tie_break: string;
  explanation: string;
}

interface UnassignedCase {
  id: number;
  case_id: string;
  status: string;
  sla_due_at: string | null;
}

export default function TeamWorkload() {
  const [handlers, setHandlers] = useState<HandlerRow[] | null>(null);
  const [unassigned, setUnassigned] = useState<UnassignedCase[]>([]);
  const [preview, setPreview] = useState<PreviewCandidate[]>([]);
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');

  const [caseId, setCaseId] = useState('');
  const [targetUser, setTargetUser] = useState('');
  const [assignReason, setAssignReason] = useState('');

  const [newUser, setNewUser] = useState('');
  const [newPass, setNewPass] = useState('');
  const [newRole, setNewRole] = useState('case_handler');

  const [resetUser, setResetUser] = useState('');
  const [resetPass, setResetPass] = useState('');

  function load() {
    api('/api/admin/workload')
      .then((r) => {
        setHandlers(r.handlers || []);
        setUnassigned(r.unassigned_cases || []);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load team workload.'));
    api('/api/admin/assignment-preview')
      .then((r) => setPreview(r.candidates || []))
      .catch(() => {});
  }

  async function toggleAvailability(h: HandlerRow) {
    setMsg('');
    try {
      await api(`/api/admin/staff/${h.id}/availability`, {
        method: 'PATCH',
        body: JSON.stringify({ is_available: !h.is_available }),
      });
      setMsg(`${h.username} marked ${!h.is_available ? 'on duty' : 'off duty'}.`);
      load();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : 'Could not update availability.');
    }
  }

  async function sweepUnassigned() {
    setMsg('');
    try {
      const res = await api('/api/admin/auto-assign-unassigned', { method: 'POST' });
      setMsg(`Auto-assigned ${res.assigned_count} unassigned case(s).`);
      load();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : 'Auto-assign sweep failed.');
    }
  }

  useEffect(() => { load(); }, []);

  async function doAssign(e: React.FormEvent) {
    e.preventDefault();
    setMsg('');
    try {
      await api(`/api/reports/${caseId}/assign`, {
        method: 'POST',
        body: JSON.stringify({ user_id: Number(targetUser), reason: assignReason.trim() }),
      });
      setAssignReason('');
      setCaseId('');
      setMsg('Case assigned.');
      load();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : 'Assignment failed.');
    }
  }

  async function doCreateStaff(e: React.FormEvent) {
    e.preventDefault();
    setMsg('');
    try {
      await api('/api/auth/create-staff', {
        method: 'POST',
        body: JSON.stringify({ username: newUser.trim(), password: newPass, role: newRole }),
      });
      setMsg(`Created staff account ${newUser.trim()}.`);
      setNewUser('');
      setNewPass('');
      load();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : 'Could not create staff.');
    }
  }

  async function doResetPassword(e: React.FormEvent) {
    e.preventDefault();
    setMsg('');
    try {
      await api('/api/auth/admin/reset-password', {
        method: 'POST',
        body: JSON.stringify({ username: resetUser.trim(), new_password: resetPass }),
      });
      setMsg(`Password reset for ${resetUser.trim()}.`);
      setResetUser('');
      setResetPass('');
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : 'Password reset failed.');
    }
  }

  if (error) return <ErrorCard title="Team & workload restricted" body={error} onRetry={load} />;
  if (!handlers) return <SkeletonGrid spans={['span-12', 'span-6', 'span-6']} />;

  const maxOpen = Math.max(1, ...handlers.map((h) => h.open_cases));

  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Team &amp; Workload</h2>
      <p className="card-sub">Per-handler open cases, SLA status, unassigned queue assignment, and staff management.</p>
      {msg && <p role="status" style={{ fontWeight: 600, color: 'var(--navy-800)' }}>{msg}</p>}

      <BentoGrid>
        <BentoCard span="span-12" label="Next case assignment preview">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <Eyebrow>Next case goes to</Eyebrow>
            {unassigned.length > 0 && (
              <button type="button" className="btn secondary" onClick={sweepUnassigned}>
                Auto-assign unassigned ({unassigned.length})
              </button>
            )}
          </div>
          {preview.length === 0 ? (
            <p className="card-sub">No eligible on-duty case handlers right now. New cases will remain unassigned for manual claim.</p>
          ) : (
            <ol style={{ margin: '8px 0 0', paddingLeft: 20, display: 'grid', gap: 4 }}>
              {preview.slice(0, 5).map((c, idx) => (
                <li key={c.id} style={{ fontSize: 13 }}>
                  <strong>{c.username}</strong>{idx === 0 ? ' (Next)' : ''} - {c.explanation}
                </li>
              ))}
            </ol>
          )}
        </BentoCard>

        <BentoCard span="span-12" label="Handler workload">
          <Eyebrow><Users size={16} strokeWidth={1.5} aria-hidden="true" /> Active Staff Workload</Eyebrow>
          <div className="triage-wrap" style={{ boxShadow: 'none' }}>
            <table className="triage-table">
              <thead>
                <tr>
                  <th>Staff</th>
                  <th>Role</th>
                  <th>On duty</th>
                  <th>Open Cases</th>
                  <th>Overdue</th>
                  <th>Needs Review</th>
                  <th>Avg Response</th>
                  <th>Median Response</th>
                  <th>Solved (30d)</th>
                </tr>
              </thead>
              <tbody>
                {handlers.map((h) => {
                  const pct = Math.round((h.open_cases / maxOpen) * 100);
                  return (
                    <tr key={h.id}>
                      <td><strong>{h.username}</strong></td>
                      <td>{h.role.replace('_', ' ')}</td>
                      <td>
                        {h.role === 'case_handler' ? (
                          <button
                            type="button"
                            className="chip"
                            aria-pressed={Boolean(h.is_available)}
                            onClick={() => toggleAvailability(h)}
                          >
                            {h.is_available ? 'On duty' : 'Off duty'}
                          </button>
                        ) : '-'}
                      </td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <span style={{ minWidth: 20 }}>{h.open_cases}</span>
                          <div style={{ width: 64, height: 6, background: 'var(--line)', borderRadius: 99, overflow: 'hidden' }}>
                            <div style={{ width: `${pct}%`, height: '100%', background: 'var(--navy-800)' }} />
                          </div>
                        </div>
                      </td>
                      <td>
                        {h.overdue_count > 0
                          ? <span className="sla-chip overdue">{h.overdue_count}</span>
                          : <span className="sla-chip ok">0</span>}
                      </td>
                      <td>{h.needs_review_count}</td>
                      <td>{h.avg_first_response_minutes != null ? `${h.avg_first_response_minutes}m` : '-'}</td>
                      <td>{h.median_first_response_minutes != null ? `${h.median_first_response_minutes}m` : '-'}</td>
                      <td>{h.closed_last_30_days}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </BentoCard>

        <BentoCard span="span-12" label="Assign unassigned case">
          <Eyebrow>Assign Unassigned Case ({unassigned.length} unassigned)</Eyebrow>
          <form onSubmit={doAssign} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <select value={caseId} onChange={(e) => setCaseId(e.target.value)} aria-label="Select unassigned case">
              <option value="">Select unassigned case…</option>
              {unassigned.map((c) => (
                <option key={c.id} value={c.id}>{c.case_id} ({c.status})</option>
              ))}
            </select>
            <select value={targetUser} onChange={(e) => setTargetUser(e.target.value)} aria-label="Select handler">
              <option value="">Select owner…</option>
              {handlers.map((h) => (
                <option key={h.id} value={h.id}>{h.username} ({h.open_cases} open)</option>
              ))}
            </select>
            <input
              value={assignReason}
              onChange={(e) => setAssignReason(e.target.value)}
              placeholder="Reason (min 5 chars)"
              style={{ flex: '1 1 220px' }}
            />
            <button className="btn" type="submit" disabled={!caseId || !targetUser || assignReason.trim().length < 5}>
              Assign
            </button>
          </form>
        </BentoCard>

        <BentoCard span="span-6" label="Create staff account">
          <Eyebrow><UserPlus size={16} strokeWidth={1.5} aria-hidden="true" /> Create Staff Account</Eyebrow>
          <form onSubmit={doCreateStaff} className="field">
            <label htmlFor="cs-user">Username (min 3 chars)</label>
            <input id="cs-user" value={newUser} onChange={(e) => setNewUser(e.target.value)} />
            <label htmlFor="cs-pw">Password (min 8 chars)</label>
            <input id="cs-pw" type="password" value={newPass} onChange={(e) => setNewPass(e.target.value)} />
            <label htmlFor="cs-role">Role</label>
            <select id="cs-role" value={newRole} onChange={(e) => setNewRole(e.target.value)}>
              <option value="case_handler">case_handler</option>
              <option value="admin">admin</option>
              <option value="viewer">viewer</option>
            </select>
            <div style={{ marginTop: 10 }}>
              <button className="btn secondary" type="submit" disabled={newUser.trim().length < 3 || newPass.length < 8}>
                Create staff
              </button>
            </div>
          </form>
        </BentoCard>

        <BentoCard span="span-6" label="Reset staff password">
          <Eyebrow><KeyRound size={16} strokeWidth={1.5} aria-hidden="true" /> Reset Staff Password</Eyebrow>
          <form onSubmit={doResetPassword} className="field">
            <label htmlFor="tw-rst-user">Staff username</label>
            <input id="tw-rst-user" value={resetUser} onChange={(e) => setResetUser(e.target.value)} placeholder="e.g. handler" />
            <label htmlFor="tw-rst-pw">New password (min 8 chars)</label>
            <input id="tw-rst-pw" type="password" value={resetPass} onChange={(e) => setResetPass(e.target.value)} />
            <div style={{ marginTop: 10 }}>
              <button className="btn secondary" type="submit" disabled={!resetUser.trim() || resetPass.length < 8}>
                Reset password
              </button>
            </div>
          </form>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
