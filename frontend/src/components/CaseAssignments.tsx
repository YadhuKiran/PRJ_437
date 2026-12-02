import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Trash2, UserPlus } from 'lucide-react';
import { api, ApiError } from '../api';
import type { AssignmentList, AssignableStaff, CaseAssignment, StaffList } from '../types';

export default function CaseAssignments({ reportId }: { reportId: number }) {
  const [assignments, setAssignments] = useState<CaseAssignment[]>([]);
  const [staff, setStaff] = useState<AssignableStaff[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [assignmentData, staffData] = await Promise.all([
        api<AssignmentList>(`/api/reports/${reportId}/assignments`),
        api<StaffList>('/api/auth/staff'),
      ]);
      setAssignments(assignmentData.items);
      setStaff(staffData.items);
    } catch (e: unknown) {
      if (!(e instanceof ApiError && e.status === 401)) {
        setError(e instanceof Error ? e.message : 'Unable to load case assignments.');
      }
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => { load(); }, [load]);

  const assignedIds = new Set(assignments.map((item) => item.user_id));
  const available = staff.filter((member) => !assignedIds.has(member.id));

  async function addAssignment() {
    const userId = Number(selectedId);
    if (!Number.isInteger(userId) || userId <= 0) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const created = await api<CaseAssignment>(`/api/reports/${reportId}/assignments`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      });
      setAssignments((prev) => [...prev, created]);
      setSelectedId('');
      setNotice('Staff member assigned to this case.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not assign this staff member.');
    } finally {
      setBusy(false);
    }
  }

  async function removeAssignment(userId: number) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api(`/api/reports/${reportId}/assignments/${userId}`, { method: 'DELETE' });
      setAssignments((prev) => prev.filter((item) => item.user_id !== userId));
      setNotice('Case assignment removed.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not remove this assignment.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel detail-analysis" aria-labelledby="assignments-title">
      <div className="panel-head">
        <h2 id="assignments-title">Case assignments</h2>
        <span className="card-sub">Admin only · unassigned staff cannot open this case</span>
      </div>

      <div className="safety-actions">
        <label className="field" htmlFor="case-assignee">
          <span>Assignable staff</span>
          <select
            id="case-assignee"
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            disabled={busy || loading}
          >
            <option value="">Choose a staff member</option>
            {available.map((member) => (
              <option key={member.id} value={member.id}>
                {member.username} · {String(member.role).replace(/_/g, ' ')}
              </option>
            ))}
          </select>
        </label>
        <button
          className="btn btn-compact"
          type="button"
          onClick={addAssignment}
          disabled={busy || !selectedId}
        >
          <UserPlus size={16} aria-hidden="true" />
          Assign
        </button>
        <button
          className="btn ghost btn-compact"
          type="button"
          onClick={load}
          disabled={busy || loading}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error && <p className="error-text" role="alert">{error}</p>}
      {notice && <p className="card-sub evidence-notice" role="status">{notice}</p>}

      {loading ? (
        <p className="card-sub">Loading case assignments…</p>
      ) : assignments.length === 0 ? (
        <p className="card-sub">No staff members are assigned to this case yet.</p>
      ) : (
        <ul className="plain-list">
          {assignments.map((item) => (
            <li key={item.user_id}>
              <strong>{item.username}</strong>
              <span className="card-sub"> · {String(item.role).replace(/_/g, ' ')}</span>
              <button
                className="btn ghost btn-compact"
                type="button"
                onClick={() => removeAssignment(item.user_id)}
                disabled={busy}
                aria-label={`Remove assignment for ${item.username}`}
              >
                <Trash2 size={14} aria-hidden="true" />
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
