import { useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, Activity, ShieldAlert, UserPlus, Download } from 'lucide-react';
import { API, api, authHeaders } from '../api';
import { BentoGrid, BentoCard, Eyebrow, RiskBadge, StatusBadge, SkeletonGrid, ErrorCard, ScoreBar } from '../components/ui';
import type {
  Analysis,
  CaseEventItem,
  CaseLinkItem,
  CaseMessageItem,
  CaseNoteItem,
  CaseTaskItem,
  ConsentItem,
  InfoRequestItem,
  ReferralItem,
  ReportFieldItem,
  RevisionItem,
  StaffMember,
} from '../types';

type WorkspaceTab = 'overview' | 'next_steps' | 'decision' | 'timeline' | 'notes' | 'referrals' | 'messages';

const CLOSED_REASONS = [
  'resolved_support_provided',
  'referred_out',
  'reporter_withdrew',
  'unable_to_contact',
  'duplicate',
  'other',
];

const REFERRAL_TYPES = ['shelter', 'legal', 'medical', 'counselling', 'police', 'other'];
const REFERRAL_STATUSES = ['planned', 'contacted', 'accepted', 'declined', 'completed'];
const CONSENT_SCOPES = ['police', 'shelter', 'legal', 'medical', 'other'] as const;
const CONSENT_STATUSES = ['granted', 'declined', 'not_asked'] as const;
const INFO_FIELDS = [
  { id: 'location', label: 'Location' },
  { id: 'incident_date', label: 'Incident date' },
  { id: 'contact', label: 'Contact info' },
  { id: 'safe_channels', label: 'Safe contact channels' },
  { id: 'details', label: 'Additional details' },
] as const;

const REASON_POINTS: [string, number][] = [
  ['Explicit death threat', 30],
  ['Weapon mentioned', 25],
  ['Immediate danger', 25],
  ['Repeated pattern of behavior', 15],
  ['Stalking', 10],
  ['Technology monitoring', 5],
];

interface Detail {
  id: number;
  case_id: string;
  reporter_type: string;
  location: string;
  incident_date: string;
  status: string;
  created_at: string;
  assigned_to?: string | null;
  assigned_to_id?: number | null;
  first_response_at?: string | null;
  sla_due_at?: string | null;
  is_overdue?: boolean;
  closed_reason?: string | null;
  contact?: string;
  description?: string;
  safe_to_call?: boolean;
  safe_to_text?: boolean;
  safe_to_email?: boolean;
  best_time?: string;
  follow_up_at?: string | null;
  reporter_updated?: boolean;
  analysis_stale?: boolean;
  loc_city?: string;
  loc_lat_coarse?: number | null;
  loc_lon_coarse?: number | null;
  loc_kind?: string;
  has_precise_location?: boolean;
  message_attention?: boolean;
  auto_assign_meta?: {
    rule?: string;
    open_count?: number;
    closed_count?: number;
    tie_break?: string;
  } | null;
}

export default function CaseDetails({ id, onBack }: { id: number; onBack: () => void }) {
  const [tab, setTab] = useState<WorkspaceTab>('overview');
  const [rep, setRep] = useState<Detail | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [staffList, setStaffList] = useState<StaffMember[]>([]);
  const [timeline, setTimeline] = useState<CaseEventItem[]>([]);
  const [notes, setNotes] = useState<CaseNoteItem[]>([]);
  const [referrals, setReferrals] = useState<ReferralItem[]>([]);
  const [messages, setMessages] = useState<CaseMessageItem[]>([]);
  const [tasks, setTasks] = useState<CaseTaskItem[]>([]);
  const [consents, setConsents] = useState<ConsentItem[]>([]);
  const [infoRequests, setInfoRequests] = useState<InfoRequestItem[]>([]);
  const [revisions, setRevisions] = useState<RevisionItem[]>([]);
  const [fields, setFields] = useState<ReportFieldItem[]>([]);
  const [links, setLinks] = useState<CaseLinkItem[]>([]);
  const [showTrace, setShowTrace] = useState(false);
  const [editingFieldId, setEditingFieldId] = useState<number | null>(null);
  const [editFieldVal, setEditFieldVal] = useState('');
  const [preciseCoords, setPreciseCoords] = useState<string | null>(null);
  const [exportScope, setExportScope] = useState('shelter');
  const [shareOverrideOpen, setShareOverrideOpen] = useState(false);
  const [shareOverrideReason, setShareOverrideReason] = useState('');
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');

  // Action states
  const [assignTo, setAssignTo] = useState('');
  const [assignReason, setAssignReason] = useState('');
  const [closeReason, setCloseReason] = useState('resolved_support_provided');
  const [statusBusy, setStatusBusy] = useState(false);
  const [aiBusy, setAiBusy] = useState(false);
  const [override, setOverride] = useState('MEDIUM');
  const [overrideReason, setOverrideReason] = useState('');
  const [noteBody, setNoteBody] = useState('');
  const [refType, setRefType] = useState('shelter');
  const [refOrg, setRefOrg] = useState('');
  const [refNotes, setRefNotes] = useState('');
  const [imminentOverride, setImminentOverride] = useState(false);
  const [imminentReason, setImminentReason] = useState('');
  const [msgBody, setMsgBody] = useState('');
  const [newTaskTitle, setNewTaskTitle] = useState('');
  const [followUpInput, setFollowUpInput] = useState('');
  const [consentScope, setConsentScope] = useState<string>('police');
  const [consentStatus, setConsentStatus] = useState<string>('granted');
  const [consentNote, setConsentNote] = useState('');
  const [showReqForm, setShowReqForm] = useState(false);
  const [reqFields, setReqFields] = useState<string[]>([]);
  const [reqMsg, setReqMsg] = useState('');

  const role = localStorage.getItem('role');
  const username = localStorage.getItem('username');
  const canAct = role === 'admin' || role === 'case_handler';
  const isAdmin = role === 'admin';
  const isOwnerOrAdmin = isAdmin || (role === 'case_handler' && rep?.assigned_to === username);

  function showToast(msg: string) {
    setToast(msg);
    window.setTimeout(() => setToast((t) => (t === msg ? '' : t)), 3500);
  }

  function loadAll() {
    setError('');
    api(`/api/reports/${id}`)
      .then((r) => {
        setRep(r);
        setFollowUpInput(r.follow_up_at ? String(r.follow_up_at).slice(0, 16) : '');
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Unable to load this case.'));
    api(`/api/reports/${id}/ai-analysis`)
      .then((r) => setAnalysis(r))
      .catch(() => setAnalysis(null));
    if (canAct) {
      api('/api/staff').then((r) => { if (Array.isArray(r)) setStaffList(r); }).catch(() => {});
      api(`/api/reports/${id}/timeline`).then((r) => { if (Array.isArray(r)) setTimeline(r); }).catch(() => {});
      api(`/api/reports/${id}/notes`).then((r) => { if (Array.isArray(r)) setNotes(r); }).catch(() => {});
      api(`/api/reports/${id}/referrals`).then((r) => { if (Array.isArray(r)) setReferrals(r); }).catch(() => {});
      api(`/api/reports/${id}/messages`).then((r) => { if (Array.isArray(r)) setMessages(r); }).catch(() => {});
      api(`/api/reports/${id}/tasks`).then((r) => { if (Array.isArray(r)) setTasks(r); }).catch(() => {});
      api(`/api/reports/${id}/consents`).then((r) => { if (Array.isArray(r)) setConsents(r); }).catch(() => {});
      api(`/api/reports/${id}/info-requests`).then((r) => { if (Array.isArray(r)) setInfoRequests(r); }).catch(() => {});
      api(`/api/reports/${id}/revisions`).then((r) => { if (Array.isArray(r)) setRevisions(r); }).catch(() => {});
      api(`/api/reports/${id}/fields`).then((r) => { if (Array.isArray(r)) setFields(r); }).catch(() => {});
      api(`/api/reports/${id}/links`).then((r) => { if (Array.isArray(r)) setLinks(r); }).catch(() => {});
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  async function claimCase() {
    try {
      await api(`/api/reports/${id}/claim`, { method: 'POST' });
      showToast('Case claimed.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Could not claim case.');
    }
  }

  async function assignCase(e: React.FormEvent) {
    e.preventDefault();
    if (!assignTo || assignReason.trim().length < 5) return;
    try {
      await api(`/api/reports/${id}/assign`, {
        method: 'POST',
        body: JSON.stringify({ user_id: Number(assignTo), reason: assignReason.trim() }),
      });
      setAssignReason('');
      showToast('Case assigned.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Assignment failed.');
    }
  }

  async function changeStatus(next: string) {
    if (!rep || next === rep.status) return;
    setStatusBusy(true);
    try {
      const payload: Record<string, string> = { status: next };
      if (next === 'closed') payload.closed_reason = closeReason;
      const r = await api(`/api/reports/${id}/status`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      setRep((prev) => (prev ? { ...prev, ...r } : prev));
      showToast(`Status updated to ${next.replace('_', ' ')}.`);
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Status update failed.');
    } finally {
      setStatusBusy(false);
    }
  }

  async function generateAi() {
    setAiBusy(true);
    try {
      const r = await api(`/api/reports/${id}/ai-analysis`, { method: 'POST' });
      setAnalysis(r);
      showToast('Decision-support analysis updated.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'AI generation failed.');
    } finally {
      setAiBusy(false);
    }
  }

  async function saveOverride(e: React.FormEvent) {
    e.preventDefault();
    try {
      const r = await api(`/api/reports/${id}/override-risk`, {
        method: 'POST',
        body: JSON.stringify({ human_override: override, reason: overrideReason.trim() }),
      });
      setAnalysis(r);
      setOverrideReason('');
      showToast('Human override saved.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Override failed.');
    }
  }

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    const text = noteBody.trim();
    if (!text) return;
    const tempId = -Date.now();
    const optimistic: CaseNoteItem = {
      id: tempId,
      report_id: id,
      author_id: 0,
      author: username || 'you',
      body: text,
      created_at: new Date().toISOString(),
    };
    setNotes((prev) => [...prev, optimistic]);
    setNoteBody('');
    try {
      const saved = await api(`/api/reports/${id}/notes`, {
        method: 'POST',
        body: JSON.stringify({ body: text }),
      });
      setNotes((prev) => prev.map((n) => (n.id === tempId ? saved : n)));
      showToast('Note added.');
      loadAll();
    } catch (e: unknown) {
      setNotes((prev) => prev.filter((n) => n.id !== tempId));
      setNoteBody(text);
      showToast(e instanceof Error ? e.message : 'Failed to add note.');
    }
  }

  async function addReferral(e: React.FormEvent) {
    e.preventDefault();
    if (!refOrg.trim()) return;
    try {
      const payload: Record<string, unknown> = {
        type: refType,
        organization: refOrg.trim(),
        notes: refNotes.trim(),
      };
      if (refType === 'police' && imminentOverride) {
        payload.imminent_danger_override = true;
        payload.override_reason = imminentReason.trim();
      }
      const saved = await api(`/api/reports/${id}/referrals`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      setReferrals((prev) => [...prev, saved]);
      setRefOrg('');
      setRefNotes('');
      setImminentOverride(false);
      setImminentReason('');
      showToast('Referral recorded.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to add referral.');
    }
  }

  async function addTask(e: React.FormEvent) {
    e.preventDefault();
    if (!newTaskTitle.trim()) return;
    try {
      const saved = await api(`/api/reports/${id}/tasks`, {
        method: 'POST',
        body: JSON.stringify({ title: newTaskTitle.trim() }),
      });
      setTasks((prev) => [...prev, saved]);
      setNewTaskTitle('');
      showToast('Task added.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to add task.');
    }
  }

  async function updateTaskStatus(tid: number, status: 'todo' | 'done' | 'skipped') {
    try {
      const updated = await api(`/api/reports/${id}/tasks/${tid}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      setTasks((prev) => prev.map((t) => (t.id === tid ? updated : t)));
      showToast(`Task marked ${status}.`);
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to update task.');
    }
  }

  async function saveFollowUp(nextVal: string | null) {
    try {
      const iso = nextVal ? new Date(nextVal).toISOString() : null;
      await api(`/api/reports/${id}/follow-up`, {
        method: 'PATCH',
        body: JSON.stringify({ follow_up_at: iso }),
      });
      showToast(iso ? 'Follow-up scheduled.' : 'Follow-up cleared.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to update follow-up.');
    }
  }

  async function saveConsent(e: React.FormEvent) {
    e.preventDefault();
    try {
      const saved = await api(`/api/reports/${id}/consents`, {
        method: 'POST',
        body: JSON.stringify({ scope: consentScope, status: consentStatus, note: consentNote.trim() }),
      });
      setConsents((prev) => [saved, ...prev]);
      setConsentNote('');
      showToast('Consent recorded.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to record consent.');
    }
  }

  async function submitInfoRequest(e: React.FormEvent) {
    e.preventDefault();
    if (reqFields.length === 0) return;
    try {
      const saved = await api(`/api/reports/${id}/info-requests`, {
        method: 'POST',
        body: JSON.stringify({ requested_fields: reqFields, message: reqMsg.trim() }),
      });
      setInfoRequests((prev) => [saved, ...prev]);
      setReqFields([]);
      setReqMsg('');
      setShowReqForm(false);
      showToast('Information request sent to reporter.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to send request.');
    }
  }

  async function cancelInfoRequest(reqId: number) {
    try {
      const updated = await api(`/api/reports/${id}/info-requests/${reqId}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: 'cancelled' }),
      });
      setInfoRequests((prev) => prev.map((r) => (r.id === reqId ? updated : r)));
      showToast('Information request cancelled.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to cancel request.');
    }
  }

  function quickRequestField(field: string) {
    setShowReqForm(true);
    setReqFields((prev) => (prev.includes(field) ? prev : [...prev, field]));
  }

  async function reviewField(fid: number, status: 'confirmed' | 'edited' | 'rejected', value?: string) {
    try {
      const updated = await api(`/api/reports/${id}/fields/${fid}`, {
        method: 'PATCH',
        body: JSON.stringify(status === 'edited' ? { status, value } : { status }),
      });
      setFields((prev) => prev.map((f) => (f.id === fid ? updated : f)));
      setEditingFieldId(null);
      setEditFieldVal('');
      showToast(`Field marked ${status}.`);
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to update field.');
    }
  }

  async function reExtractFields() {
    try {
      const rows = await api(`/api/reports/${id}/re-extract`, { method: 'POST' });
      if (Array.isArray(rows)) setFields(rows);
      showToast('Fields re-extracted.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Re-extraction failed.');
    }
  }

  async function revealExactLocation() {
    try {
      const res = await api(`/api/reports/${id}/reveal-precise-location`, { method: 'POST' });
      setPreciseCoords(res.loc_precise || 'Unavailable');
      showToast('Exact location revealed (audit logged).');
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Could not reveal location.');
    }
  }

  async function decideLink(lid: number, status: 'confirmed' | 'dismissed') {
    try {
      const res = await api(`/api/reports/${id}/links/${lid}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      setLinks((prev) => prev.map((l) => (l.id === lid ? { ...l, status: res.status } : l)));
      showToast(`Link ${status}.`);
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to update link.');
    }
  }

  async function acknowledgeMessages() {
    try {
      await api(`/api/reports/${id}/acknowledge-messages`, { method: 'POST' });
      setRep((prev) => (prev ? { ...prev, message_attention: false } : prev));
      showToast('Message alert acknowledged.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Could not acknowledge.');
    }
  }

  async function shareSupportCard() {
    try {
      const m = await api(`/api/reports/${id}/share-support-card`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      setMessages((prev) => [...prev, m]);
      showToast('Support information shared with reporter.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to share support card.');
    }
  }

  async function downloadBrief(mode: 'internal' | 'shareable', override = false) {
    let q = 'mode=internal';
    if (mode === 'shareable') {
      const hasConsent = latestConsentByScope[exportScope]?.status === 'granted';
      if (!hasConsent && !override) {
        if (isAdmin) {
          setShareOverrideOpen(true);
          showToast(`No granted consent for '${exportScope}'. Enter an admin imminent-danger override reason below or record consent first.`);
          return;
        }
        setTab('overview');
        setConsentScope(exportScope);
        setConsentStatus('granted');
        showToast(`Record granted reporter consent for '${exportScope}' in Overview first.`);
        return;
      }
      q = `mode=shareable&scope=${encodeURIComponent(exportScope)}`;
      if (override) {
        if (shareOverrideReason.trim().length < 10) {
          showToast('Override reason must be at least 10 characters.');
          return;
        }
        q += `&imminent_danger_override=true&override_reason=${encodeURIComponent(shareOverrideReason.trim())}`;
      }
    }
    try {
      const res = await fetch(`${API}/api/reports/${id}/export/brief.pdf?${q}`, { headers: authHeaders() });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Export blocked.' }));
        showToast(err.detail || 'Export failed.');
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${rep?.case_id || 'case'}_${mode}_brief.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      setShareOverrideOpen(false);
      setShareOverrideReason('');
      showToast(`Exported ${mode} brief (audit logged).`);
    } catch {
      showToast('Export failed.');
    }
  }

  async function updateReferralStatus(rid: number, status: string) {
    try {
      const updated = await api(`/api/reports/${id}/referrals/${rid}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      });
      setReferrals((prev) => prev.map((r) => (r.id === rid ? updated : r)));
      showToast(`Referral marked ${status}.`);
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to update referral.');
    }
  }

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!msgBody.trim()) return;
    try {
      const m = await api(`/api/reports/${id}/messages`, {
        method: 'POST',
        body: JSON.stringify({ body: msgBody.trim() }),
      });
      setMessages((prev) => [...prev, m]);
      setMsgBody('');
      showToast('Message sent to reporter.');
      loadAll();
    } catch (e: unknown) {
      showToast(e instanceof Error ? e.message : 'Failed to send message.');
    }
  }

  if (error) {
    const needsClaim = canAct && error.toLowerCase().includes('assigned');
    return (
      <div className="fade-in">
        <button className="btn ghost" onClick={onBack} style={{ marginBottom: 12 }}>
          <ArrowLeft size={16} aria-hidden="true" /> Triage queue
        </button>
        {needsClaim ? (
          <BentoGrid>
            <BentoCard span="span-12" label="Case ownership">
              <Eyebrow>Case Ownership</Eyebrow>
              <h3>This case is not assigned to you</h3>
              <p className="card-sub">
                If this case is in the unassigned queue, claim it to review details, run decision support, and respond.
              </p>
              <button className="btn" onClick={claimCase}>
                <UserPlus size={16} strokeWidth={1.5} aria-hidden="true" /> Claim case
              </button>
              {toast && <p className="error-text" style={{ marginTop: 10 }}>{toast}</p>}
            </BentoCard>
          </BentoGrid>
        ) : (
          <ErrorCard title="Unable to load this case." body={error} onRetry={loadAll} />
        )}
      </div>
    );
  }
  if (!rep) return <SkeletonGrid spans={['span-12', 'span-7', 'span-5']} />;

  const a = analysis;
  const groupedTimeline = timeline.reduce<Record<string, CaseEventItem[]>>((acc, ev) => {
    const day = (ev.created_at || '').slice(0, 10) || 'Unknown';
    (acc[day] ||= []).push(ev);
    return acc;
  }, {});

  const safeChannels = [
    rep.safe_to_call ? 'Call' : '',
    rep.safe_to_text ? 'Text' : '',
    rep.safe_to_email ? 'Email' : '',
  ].filter(Boolean).join(', ') || 'Portal messages only';

  const openTodoCount = tasks.filter((t) => t.status === 'todo').length;
  const doneTaskCount = tasks.filter((t) => t.status === 'done').length;
  const latestConsentByScope = consents.reduce<Record<string, ConsentItem>>((acc, c) => {
    if (!acc[c.scope]) acc[c.scope] = c;
    return acc;
  }, {});
  const policeConsentGranted = latestConsentByScope['police']?.status === 'granted';

  const tabs: { id: WorkspaceTab; label: string }[] = [
    { id: 'overview', label: 'Overview' },
    ...(canAct ? [{ id: 'next_steps' as const, label: `Next steps (${openTodoCount})` }] : []),
    { id: 'decision', label: 'Decision support' },
    ...(canAct ? [
      { id: 'timeline' as const, label: `Timeline (${timeline.length})` },
      { id: 'notes' as const, label: `Notes (${notes.length})` },
      { id: 'referrals' as const, label: `Referrals (${referrals.length})` },
      { id: 'messages' as const, label: `Messages (${messages.length})` },
    ] : []),
  ];

  const jevEntries = Object.entries(a?.jev_answers || {});

  return (
    <div className="fade-in">
      <button className="btn ghost" onClick={onBack} style={{ marginBottom: 12 }}>
        <ArrowLeft size={16} aria-hidden="true" /> Triage queue
      </button>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: 0 }}>
          CASE {rep.case_id}
        </h2>
        {a && <RiskBadge level={a.human_override || a.risk_level} score={a.risk_score} />}
        <StatusBadge status={rep.status} />
        <span className={`sla-chip ${rep.is_overdue ? 'overdue' : rep.first_response_at ? 'ok' : 'soon'}`}>
          {rep.first_response_at
            ? 'Responded'
            : rep.is_overdue
              ? 'SLA Overdue'
              : rep.sla_due_at
                ? `SLA due ${rep.sla_due_at.slice(0, 16).replace('T', ' ')}`
                : 'SLA pending'}
        </span>
        <span className="card-sub">Owner: <strong>{rep.assigned_to || 'Unassigned'}</strong></span>
        {rep.auto_assign_meta && (
          <span className="card-sub" style={{ fontSize: 12 }}>
            · Assigned automatically: fewest open cases ({rep.auto_assign_meta.open_count ?? 0}), most solved ({rep.auto_assign_meta.closed_count ?? 0})
          </span>
        )}
      </div>

      {(() => {
        const activeField = (name: string) =>
          fields.find((f) => f.field === name && f.status !== 'rejected')?.value;
        const w = activeField('weapon_type');
        const rel = activeField('perpetrator_relationship') || (a?.jev_answers?.perpetrator_relationship?.answer ? String(a.jev_answers.perpetrator_relationship.answer) : '');
        const rec = a?.jev_answers?.incident_recency?.answer ? String(a.jev_answers.incident_recency.answer) : '';
        const city = rep.loc_city || activeField('incident_city') || rep.location;
        const chips = [
          w ? `Weapon: ${w}` : '',
          rel && rel !== 'unknown' ? `Relationship: ${rel.replace(/_/g, ' ')}` : '',
          rec && rec !== 'unknown' ? `Recency: ${rec.replace(/_/g, ' ')}` : '',
          city ? `City: ${city}` : '',
          ...links.filter((l) => l.status === 'confirmed').map((l) => `Linked: ${l.other_case_id}`),
        ].filter(Boolean);
        if (chips.length === 0) return null;
        return (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
            {chips.map((c) => (
              <span key={c} className="chip" style={{ fontSize: 12, cursor: 'default' }}>{c}</span>
            ))}
          </div>
        );
      })()}

      {rep.contact !== undefined && (
        <div
          role="note"
          style={{
            marginTop: 10, padding: '8px 14px', borderRadius: 10,
            background: '#fffbeb', border: '1px solid #f59e0b', fontSize: 14,
          }}
        >
          <strong>Safe contact:</strong> {safeChannels}
          {rep.best_time ? ` · Best time: ${rep.best_time}` : ''}
        </div>
      )}

      {canAct && (
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginTop: 12 }}>
          {!rep.assigned_to && (
            <button className="btn" onClick={claimCase}>
              <UserPlus size={15} aria-hidden="true" /> Claim case
            </button>
          )}
          {isOwnerOrAdmin && (
            <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
              {(['new', 'under_review', 'closed'] as const).map((s) => (
                <button
                  key={s}
                  className="chip"
                  aria-pressed={rep.status === s}
                  disabled={statusBusy || rep.status === s || (s === 'new' && !isAdmin)}
                  onClick={() => changeStatus(s)}
                >
                  {s === 'closed' ? 'Solved' : s.replace(/_/g, ' ')}
                </button>
              ))}
              {rep.status !== 'closed' && (
                <select
                  aria-label="Close reason"
                  value={closeReason}
                  onChange={(e) => setCloseReason(e.target.value)}
                  style={{ padding: '5px 8px', borderRadius: 8, border: '1px solid var(--line)', fontSize: 13 }}
                >
                  {CLOSED_REASONS.map((r) => (
                    <option key={r} value={r}>{r.replace(/_/g, ' ')}</option>
                  ))}
                </select>
              )}
              <div style={{ display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', marginLeft: 8 }}>
                <button type="button" className="chip" onClick={() => downloadBrief('internal')}>
                  <Download size={13} aria-hidden="true" /> Case brief (internal)
                </button>
                <select
                  aria-label="Shareable brief consent scope"
                  value={exportScope}
                  onChange={(e) => setExportScope(e.target.value)}
                  style={{ padding: '4px 8px', borderRadius: 8, border: '1px solid var(--line)', fontSize: 12 }}
                >
                  <option value="shelter">shelter</option>
                  <option value="legal">legal</option>
                  <option value="medical">medical</option>
                  <option value="other">other</option>
                  <option value="police">police</option>
                </select>
                <button
                  type="button"
                  className="chip"
                  title="Shareable PDF requires granted reporter consent for the selected scope."
                  onClick={() => downloadBrief('shareable')}
                >
                  <Download size={13} aria-hidden="true" /> Case brief (shareable)
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {shareOverrideOpen && isAdmin && (
        <div className="card" style={{ marginTop: 10, padding: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <strong style={{ fontSize: 13 }}>Admin override for shareable brief ({exportScope}):</strong>
          <input
            type="text"
            value={shareOverrideReason}
            onChange={(e) => setShareOverrideReason(e.target.value)}
            placeholder="Imminent-danger override reason (min 10 chars)"
            style={{ flex: '1 1 260px', padding: '6px 10px', borderRadius: 8, border: '1px solid var(--line)', fontSize: 13 }}
          />
          <button type="button" className="btn secondary" style={{ padding: '6px 12px', fontSize: 13 }} onClick={() => downloadBrief('shareable', true)}>
            Export with override
          </button>
          <button type="button" className="btn ghost" style={{ padding: '6px 10px', fontSize: 13 }} onClick={() => setShareOverrideOpen(false)}>
            Cancel
          </button>
        </div>
      )}

      {isAdmin && (
        <form onSubmit={assignCase} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
          <select
            aria-label="Assign to staff"
            value={assignTo}
            onChange={(e) => setAssignTo(e.target.value)}
            style={{ padding: '6px 10px', borderRadius: 8, border: '1px solid var(--line)' }}
          >
            <option value="">Assign / reassign owner…</option>
            {staffList.map((u) => (
              <option key={u.id} value={u.id}>{u.username} ({u.role}, {u.open_case_count} open)</option>
            ))}
          </select>
          <input
            value={assignReason}
            onChange={(e) => setAssignReason(e.target.value)}
            placeholder="Assignment reason (min 5 chars)"
            style={{ minWidth: 220 }}
          />
          <button className="btn secondary" type="submit" disabled={!assignTo || assignReason.trim().length < 5}>
            Assign
          </button>
        </form>
      )}

      <div className="tab-bar" role="tablist" aria-label="Case workspace tabs">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            className="tab-btn"
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <BentoGrid>
          {canAct && (
            <BentoCard span="span-12" label="Extracted details">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <Eyebrow>Extracted Details (Staff Review)</Eyebrow>
                {isOwnerOrAdmin && (
                  <button type="button" className="btn secondary" onClick={reExtractFields}>Re-extract</button>
                )}
              </div>
              {fields.length === 0 ? (
                <p className="card-sub" style={{ marginTop: 6 }}>No extracted fields yet.</p>
              ) : (
                <div style={{ overflowX: 'auto', marginTop: 8 }}>
                  <table className="triage-table">
                    <thead>
                      <tr>
                        <th>Field</th>
                        <th>Value</th>
                        <th>Confidence</th>
                        <th>Source</th>
                        <th>Status</th>
                        {isOwnerOrAdmin && <th>Actions</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {fields.map((f) => {
                        const srcLabel = f.source === 'local_rules' ? 'Local rules' : f.source === 'jev' ? 'Jev' : f.source === 'reporter' ? 'Reporter' : 'Staff';
                        const isEditing = editingFieldId === f.id;
                        return (
                          <tr key={f.id}>
                            <td><strong>{f.field.replace(/_/g, ' ')}</strong></td>
                            <td>
                              {isEditing ? (
                                <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                                  <input value={editFieldVal} onChange={(e) => setEditFieldVal(e.target.value)} style={{ padding: '4px 8px' }} />
                                  <button type="button" className="chip" onClick={() => reviewField(f.id, 'edited', editFieldVal)}>Save</button>
                                  <button type="button" className="chip" onClick={() => setEditingFieldId(null)}>Cancel</button>
                                </span>
                              ) : (
                                f.value
                              )}
                            </td>
                            <td style={{ fontVariantNumeric: 'tabular-nums' }}>{Math.round((f.confidence || 0) * 100)}%</td>
                            <td>{srcLabel}</td>
                            <td><span className={`sla-chip ${f.status === 'confirmed' || f.status === 'edited' ? 'ok' : f.status === 'rejected' ? 'overdue' : 'soon'}`}>{f.status}</span></td>
                            {isOwnerOrAdmin && (
                              <td>
                                <span style={{ display: 'inline-flex', gap: 6 }}>
                                  {f.status !== 'confirmed' && <button type="button" className="chip" onClick={() => reviewField(f.id, 'confirmed')}>Confirm</button>}
                                  <button type="button" className="chip" onClick={() => { setEditingFieldId(f.id); setEditFieldVal(f.value); }}>Edit</button>
                                  {f.status !== 'rejected' && <button type="button" className="chip" onClick={() => reviewField(f.id, 'rejected')}>Reject</button>}
                                </span>
                              </td>
                            )}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {(() => {
                const hasCity = Boolean(rep.loc_city || rep.location || fields.some((f) => f.field === 'incident_city' && f.status !== 'rejected'));
                const hasDate = Boolean(rep.incident_date || fields.some((f) => f.field === 'incident_date' && f.status !== 'rejected'));
                const hasContactOrChannel = Boolean(rep.contact || rep.safe_to_call || rep.safe_to_text || rep.safe_to_email);
                const missing = [
                  !hasCity ? { key: 'location', label: 'City / location missing' } : null,
                  !hasDate ? { key: 'incident_date', label: 'Incident date missing' } : null,
                  !hasContactOrChannel ? { key: 'contact', label: 'Contact / safe channel missing' } : null,
                ].filter((x): x is { key: string; label: string } => Boolean(x));
                if (missing.length === 0) return null;
                return (
                  <div style={{ marginTop: 12, padding: '10px 12px', borderRadius: 10, border: '1px solid var(--line)', background: '#f7f8fa' }}>
                    <strong style={{ fontSize: 13 }}>Missing information:</strong>
                    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 6 }}>
                      {missing.map((m) => (
                        <span key={m.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                          <span>{m.label}</span>
                          {isOwnerOrAdmin && (
                            <button type="button" className="chip" onClick={() => quickRequestField(m.key)}>Request from reporter</button>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })()}
            </BentoCard>
          )}

          <BentoCard span="span-12" label="Incident overview">
            <Eyebrow>Incident Overview</Eyebrow>
            {rep.description ? (
              <p style={{ whiteSpace: 'pre-wrap' }}>{rep.description}</p>
            ) : (
              <p className="card-sub">The incident narrative is restricted to the assigned case handler and admins.</p>
            )}
            <div className="mini-grid">
              <div className="mini"><Eyebrow>Reporter</Eyebrow><strong>{rep.reporter_type.replace('_', ' ')}</strong></div>
              <div className="mini">
                <Eyebrow>Location</Eyebrow>
                <strong>{rep.loc_city || rep.location || 'Not provided'}</strong>
                {canAct && rep.loc_lat_coarse != null && rep.loc_lon_coarse != null && (
                  <div className="card-sub" style={{ fontSize: 12, marginTop: 2 }}>
                    Coarse area ({rep.loc_kind || 'incident'}): {rep.loc_lat_coarse}, {rep.loc_lon_coarse}
                  </div>
                )}
                {canAct && rep.has_precise_location && isOwnerOrAdmin && (
                  <div style={{ marginTop: 4 }}>
                    {preciseCoords ? (
                      <div className="card-sub" style={{ fontSize: 12 }}>Exact: <strong>{preciseCoords}</strong></div>
                    ) : (
                      <button type="button" className="chip" style={{ fontSize: 12 }} onClick={revealExactLocation}>Reveal exact location</button>
                    )}
                  </div>
                )}
                {!rep.location && !rep.loc_city && isOwnerOrAdmin && (
                  <div style={{ marginTop: 4 }}>
                    <button type="button" className="chip" style={{ fontSize: 12 }} onClick={() => quickRequestField('location')}>Request this</button>
                  </div>
                )}
              </div>
              <div className="mini">
                <Eyebrow>Incident date</Eyebrow>
                <strong>{rep.incident_date || 'Not provided'}</strong>
                {!rep.incident_date && isOwnerOrAdmin && (
                  <div style={{ marginTop: 4 }}>
                    <button type="button" className="chip" style={{ fontSize: 12 }} onClick={() => quickRequestField('incident_date')}>Request this</button>
                  </div>
                )}
              </div>
              <div className="mini">
                <Eyebrow>Contact</Eyebrow>
                <strong>{rep.contact === undefined ? 'Restricted' : rep.contact || 'Not provided'}</strong>
                {rep.contact === '' && isOwnerOrAdmin && (
                  <div style={{ marginTop: 4 }}>
                    <button type="button" className="chip" style={{ fontSize: 12 }} onClick={() => quickRequestField('contact')}>Request this</button>
                  </div>
                )}
              </div>
            </div>
          </BentoCard>

          {canAct && (
            <BentoCard span="span-12" label="Information requests">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <Eyebrow>Information Requests</Eyebrow>
                {isOwnerOrAdmin && (
                  <button type="button" className="btn secondary" onClick={() => setShowReqForm((v) => !v)}>
                    {showReqForm ? 'Close form' : 'Request information'}
                  </button>
                )}
              </div>
              {showReqForm && isOwnerOrAdmin && (
                <form onSubmit={submitInfoRequest} style={{ marginTop: 12, padding: 12, borderRadius: 10, border: '1px solid var(--line)', background: '#f7f8fa' }}>
                  <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
                    {INFO_FIELDS.map((f) => (
                      <label key={f.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                        <input
                          type="checkbox"
                          checked={reqFields.includes(f.id)}
                          onChange={(e) => setReqFields((prev) => e.target.checked ? [...prev, f.id] : prev.filter((x) => x !== f.id))}
                        />
                        {f.label}
                      </label>
                    ))}
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <input
                      value={reqMsg}
                      onChange={(e) => setReqMsg(e.target.value)}
                      placeholder="Optional note to reporter (safe wording)…"
                      style={{ flex: '1 1 260px' }}
                    />
                    <button className="btn" type="submit" disabled={reqFields.length === 0}>Send request</button>
                  </div>
                </form>
              )}
              {infoRequests.length === 0 ? (
                <p className="card-sub" style={{ marginTop: 8 }}>No information requests sent.</p>
              ) : (
                <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 8, marginTop: 10 }}>
                  {infoRequests.map((ir) => (
                    <li key={ir.id} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid var(--line)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <div>
                        <strong>{ir.requested_fields.map((x) => x.replace(/_/g, ' ')).join(', ')}</strong>{' '}
                        <span className={`sla-chip ${ir.status === 'answered' ? 'ok' : ir.status === 'open' ? 'soon' : 'overdue'}`}>{ir.status}</span>
                        {ir.message && <div className="card-sub" style={{ marginTop: 4 }}>{ir.message}</div>}
                      </div>
                      {isOwnerOrAdmin && ir.status === 'open' && (
                        <button type="button" className="chip" onClick={() => cancelInfoRequest(ir.id)}>Cancel</button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </BentoCard>
          )}

          {canAct && links.filter((l) => l.status !== 'dismissed').length > 0 && (
            <BentoCard span="span-12" label="Possible linked reports">
              <Eyebrow>Possible Linked Reports</Eyebrow>
              <p className="card-sub">Suggestion only. Confirm with the case owner.</p>
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 8 }}>
                {links.filter((l) => l.status !== 'dismissed').map((lnk) => (
                  <li key={lnk.id} style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid var(--line)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                    <div>
                      <strong>{lnk.other_case_id}</strong> · {lnk.other_band} · {lnk.other_status} · Owner: {lnk.other_owner || 'Unassigned'}{' '}
                      <span className="card-sub" style={{ fontVariantNumeric: 'tabular-nums' }}>
                        ({Math.round(lnk.probability * 100)}% · {lnk.source === 'live' ? 'Jev live' : 'Local rules (offline)'})
                      </span>{' '}
                      <span className={`sla-chip ${lnk.status === 'confirmed' ? 'ok' : 'soon'}`}>{lnk.status}</span>
                    </div>
                    {isOwnerOrAdmin && lnk.status === 'suggested' && (
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button type="button" className="chip" onClick={() => decideLink(lnk.id, 'confirmed')}>Confirm</button>
                        <button type="button" className="chip" onClick={() => decideLink(lnk.id, 'dismissed')}>Dismiss</button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </BentoCard>
          )}

          {canAct && revisions.length > 0 && (
            <BentoCard span="span-12" label="Reporter changes">
              <Eyebrow>Changes (Reporter Updates)</Eyebrow>
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 10 }}>
                {revisions.map((rev) => (
                  <li key={rev.id} style={{ padding: '10px 12px', borderRadius: 10, border: '1px solid var(--line)', background: '#f7f8fa' }}>
                    <div className="card-sub" style={{ marginBottom: 4 }}>
                      {rev.created_at?.slice(0, 16).replace('T', ' ')} UTC · Changed: <strong>{rev.changed_fields.join(', ')}</strong>
                    </div>
                    {rev.changed_fields.map((field) => (
                      <div key={field} style={{ fontSize: 13, marginTop: 2 }}>
                        <strong>{field}:</strong>{' '}
                        <span style={{ color: '#6b7280' }}>{String(rev.old_values[field] ?? '-')}</span>
                        {' → '}
                        <span>{String(rev.new_values[field] ?? '-')}</span>
                      </div>
                    ))}
                  </li>
                ))}
              </ul>
            </BentoCard>
          )}
        </BentoGrid>
      )}

      {tab === 'next_steps' && canAct && (
        <BentoGrid>
          <BentoCard span="span-7" label="Case checklist">
            <Eyebrow>Next-Steps Playbook</Eyebrow>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <span className="card-sub" style={{ fontVariantNumeric: 'tabular-nums' }}>
                {doneTaskCount} of {tasks.length} completed
              </span>
            </div>
            <div className="prob-track" style={{ marginBottom: 14 }}>
              <div className="prob-fill" style={{ width: `${tasks.length ? Math.round((doneTaskCount / tasks.length) * 100) : 0}%` }} />
            </div>
            {tasks.length === 0 ? (
              <p className="card-sub">No tasks yet. Generate decision support to populate a pathway playbook, or add a task below.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 8, marginBottom: 14 }}>
                {tasks.map((t) => (
                  <li key={t.id} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid var(--line)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ textDecoration: t.status === 'skipped' ? 'line-through' : 'none', opacity: t.status === 'todo' ? 1 : 0.7 }}>
                      <strong>[{t.status}]</strong> {t.title}
                    </span>
                    {isOwnerOrAdmin && (
                      <div style={{ display: 'flex', gap: 6 }}>
                        {t.status !== 'done' && <button type="button" className="chip" onClick={() => updateTaskStatus(t.id, 'done')}>Done</button>}
                        {t.status !== 'skipped' && <button type="button" className="chip" onClick={() => updateTaskStatus(t.id, 'skipped')}>Skip</button>}
                        {t.status !== 'todo' && <button type="button" className="chip" onClick={() => updateTaskStatus(t.id, 'todo')}>Reopen</button>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {isOwnerOrAdmin && (
              <form onSubmit={addTask} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <input value={newTaskTitle} onChange={(e) => setNewTaskTitle(e.target.value)} placeholder="Add a custom next step…" style={{ flex: '1 1 240px' }} />
                <button className="btn" type="submit" disabled={!newTaskTitle.trim()}>Add task</button>
              </form>
            )}
          </BentoCard>

          <BentoCard span="span-5" label="Follow-up and suggested pathway">
            <Eyebrow>Follow-Up Schedule</Eyebrow>
            <p className="card-sub">
              Current follow-up: <strong>{rep.follow_up_at ? rep.follow_up_at.slice(0, 16).replace('T', ' ') : 'None scheduled'}</strong>
            </p>
            {isOwnerOrAdmin && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 18 }}>
                <input
                  type="datetime-local"
                  aria-label="Follow-up date and time"
                  value={followUpInput}
                  onChange={(e) => setFollowUpInput(e.target.value)}
                />
                <button type="button" className="btn secondary" onClick={() => saveFollowUp(followUpInput || null)}>Save</button>
                {rep.follow_up_at && (
                  <button type="button" className="chip" onClick={() => { setFollowUpInput(''); saveFollowUp(null); }}>Clear</button>
                )}
              </div>
            )}

            <Eyebrow>Suggested Pathway</Eyebrow>
            {a ? (
              <div>
                <p style={{ margin: '6px 0', textTransform: 'capitalize' }}>
                  Pathway: <strong>{String(a.jev_answers?.support_pathway?.answer || 'general')}</strong>
                </p>
                <p className="card-sub" style={{ margin: '4px 0' }}>
                  Next step: {String(a.jev_answers?.suggested_next_step?.answer || '-')}
                </p>
                <p className="card-sub" style={{ fontSize: 12 }}>
                  Source:{' '}
                  {a.jev_source === 'live'
                    ? `Jev live (${a.jev_model || 'jev-latest'})`
                    : a.jev_source === 'unavailable'
                      ? 'Unavailable'
                      : 'Local rules (offline estimate)'}
                </p>
              </div>
            ) : (
              <p className="card-sub">Generate decision support to see pathway suggestions.</p>
            )}
          </BentoCard>
        </BentoGrid>
      )}

      {tab === 'decision' && (
        <BentoGrid>
          {a?.stale && (
            <BentoCard span="span-12" label="Stale decision support notice">
              <div role="note" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <strong>Updated by reporter</strong> - report details changed after this decision support ran.
                </div>
                {isOwnerOrAdmin && (
                  <button className="btn" onClick={generateAi} disabled={aiBusy}>
                    <Activity size={16} strokeWidth={1.5} aria-hidden="true" /> {aiBusy ? 'Re-running…' : 'Re-run decision support'}
                  </button>
                )}
              </div>
            </BentoCard>
          )}
          <BentoCard span="span-6" label="Deterministic score breakdown">
            <Eyebrow>Deterministic Score Breakdown</Eyebrow>
            {!a ? (
              <div>
                <p className="card-sub">No analysis generated yet.</p>
                {isOwnerOrAdmin && (
                  <button className="btn" onClick={generateAi} disabled={aiBusy}>
                    <Activity size={16} strokeWidth={1.5} aria-hidden="true" /> {aiBusy ? 'Analyzing…' : 'Generate decision support'}
                  </button>
                )}
              </div>
            ) : (
              <div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
                  <span className="stat-num">{a.risk_score ?? '-'}</span>
                  <span className="card-sub">/ 100 · {a.risk_level}</span>
                </div>
                <ScoreBar score={a.risk_score} level={a.risk_level} />
                <ul style={{ margin: '14px 0', paddingLeft: 18 }}>
                  {REASON_POINTS.map(([label, pts]) => {
                    const hit = (a.reasons || []).includes(label);
                    return (
                      <li key={label} style={{ opacity: hit ? 1 : 0.45 }}>
                        <strong>{label}</strong>: {hit ? `+${pts}` : '0'}
                      </li>
                    );
                  })}
                </ul>
                <p className="card-sub"><strong>Summary:</strong> {a.ai_summary}</p>
                {isOwnerOrAdmin && (
                  <button className="btn ghost" onClick={generateAi} disabled={aiBusy} style={{ marginTop: 8 }}>
                    <Activity size={16} strokeWidth={1.5} aria-hidden="true" /> {aiBusy ? 'Re-running…' : 'Re-run decision support'}
                  </button>
                )}
              </div>
            )}
          </BentoCard>

          <BentoCard span="span-6" className="navy" label="Jev assessment">
            <Eyebrow>Jev Assessment</Eyebrow>
            <p className="card-sub">
              <strong>Decision support only. A caseworker decides.</strong>
            </p>
            {a ? (
              <>
                <p className="card-sub">
                  Source:{' '}
                  <strong>
                    {a.jev_source === 'live'
                      ? `Jev live (${a.jev_model || 'jev-latest'})`
                      : a.jev_source === 'unavailable'
                        ? 'Unavailable'
                        : 'Local rules (offline estimate)'}
                  </strong>
                  {a.jev_latency_ms != null ? ` · ${a.jev_latency_ms}ms` : ''} · PII redacted before analysis
                </p>
                {a.attention_flag && (
                  <p role="note" style={{ background: 'rgba(245,158,11,0.22)', padding: '8px 12px', borderRadius: 10, fontSize: 13 }}>
                    <ShieldAlert size={14} aria-hidden="true" /> Staff attention suggested (high danger / strangulation signal).
                  </p>
                )}
                {(a.review_reasons || []).length > 0 && (
                  <div style={{ marginBottom: 10 }}>
                    <strong style={{ fontSize: 13 }}>Review reasons:</strong>
                    <ul style={{ margin: '4px 0', paddingLeft: 18, fontSize: 13 }}>
                      {(a.review_reasons || []).map((rr) => <li key={rr}>{rr}</li>)}
                    </ul>
                  </div>
                )}
                <div>
                  {jevEntries.map(([qid, ans]) => {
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
              </>
            ) : (
              <p className="card-sub">Generate AI analysis to view Jev assessment.</p>
            )}
          </BentoCard>

          {a && (
            <BentoCard span="span-12" label="Decision trace">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <button type="button" className="btn ghost" onClick={() => setShowTrace((v) => !v)}>
                  {showTrace ? 'Hide decision trace' : 'Decision trace'}
                </button>
                {a.input_sha256 && (
                  <button
                    type="button"
                    className="chip"
                    onClick={() => {
                      navigator.clipboard?.writeText(a.input_sha256?.slice(0, 12) || '');
                      showToast('Trace ID copied.');
                    }}
                  >
                    Copy trace ID ({a.input_sha256.slice(0, 12)})
                  </button>
                )}
              </div>
              {showTrace && (
                <ol style={{ margin: '10px 0 0', paddingLeft: 20, display: 'grid', gap: 6 }}>
                  {(a.trace || []).map((st, idx) => (
                    <li key={`${st.step}-${idx}`} style={{ fontSize: 13 }}>
                      <strong>{st.step.replace(/_/g, ' ')}</strong>{' '}
                      <span className="sla-chip soon" style={{ fontSize: 11 }}>{st.source}</span> - {st.detail}
                    </li>
                  ))}
                </ol>
              )}
            </BentoCard>
          )}

          {a && isOwnerOrAdmin && (
            <BentoCard span="span-12" label="Human override">
              <Eyebrow>Human Override</Eyebrow>
              {a.human_override && (
                <p>Current override: <strong>{a.human_override}</strong> - {a.override_reason}</p>
              )}
              <form onSubmit={saveOverride} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                <select value={override} onChange={(e) => setOverride(e.target.value)}>
                  <option value="LOW">LOW</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="HIGH">HIGH</option>
                </select>
                <input
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Override reason (min 5 chars)"
                  style={{ flex: '1 1 260px' }}
                />
                <button className="btn" type="submit" disabled={overrideReason.trim().length < 5}>
                  <CheckCircle2 size={15} aria-hidden="true" /> Save override
                </button>
              </form>
            </BentoCard>
          )}
        </BentoGrid>
      )}

      {tab === 'timeline' && (
        <BentoGrid>
          <BentoCard span="span-12" label="Case timeline">
            <Eyebrow>Case Timeline</Eyebrow>
            {Object.keys(groupedTimeline).length === 0 ? (
              <p className="card-sub">No events recorded yet.</p>
            ) : (
              Object.entries(groupedTimeline).map(([day, evs]) => (
                <div key={day} style={{ marginBottom: 16 }}>
                  <h4 style={{ color: 'var(--navy-800)', marginBottom: 6 }}>{day}</h4>
                  <ul className="timeline">
                    {evs.map((ev) => (
                      <li key={ev.id} className="done">
                        <span className="t-dot" aria-hidden="true" />
                        <div className="t-action">
                          {ev.event_type.replace(/_/g, ' ')}{ev.actor ? ` · ${ev.actor}` : ''}
                        </div>
                        <div className="t-sub">{ev.created_at?.slice(11, 19)} UTC</div>
                      </li>
                    ))}
                  </ul>
                </div>
              ))
            )}
          </BentoCard>
        </BentoGrid>
      )}

      {tab === 'notes' && (
        <BentoGrid>
          <BentoCard span="span-12" label="Case notes">
            <Eyebrow>Private Staff Notes (Encrypted)</Eyebrow>
            {notes.length === 0 ? (
              <p className="card-sub">No notes yet.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 8, marginBottom: 14 }}>
                {notes.map((n) => (
                  <li key={n.id} style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--card-warm)', border: '1px solid var(--line)' }}>
                    <strong>{n.author}</strong> <span className="card-sub">· {n.created_at?.slice(0, 16).replace('T', ' ')}</span>
                    <div style={{ whiteSpace: 'pre-wrap', marginTop: 4 }}>{n.body}</div>
                  </li>
                ))}
              </ul>
            )}
            {isOwnerOrAdmin && (
              <form onSubmit={addNote} className="field">
                <label htmlFor="cn-body">Add note</label>
                <textarea id="cn-body" value={noteBody} onChange={(e) => setNoteBody(e.target.value)} rows={3} placeholder="Internal caseworker note…" />
                <div style={{ marginTop: 8 }}>
                  <button className="btn" type="submit" disabled={!noteBody.trim()}>Add note</button>
                </div>
              </form>
            )}
          </BentoCard>
        </BentoGrid>
      )}

      {tab === 'referrals' && (
        <BentoGrid>
          <BentoCard span="span-12" label="Reporter consent">
            <Eyebrow>Reporter Consent</Eyebrow>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
              {CONSENT_SCOPES.map((sc) => {
                const st = latestConsentByScope[sc]?.status || 'not_asked';
                return (
                  <span key={sc} className={`sla-chip ${st === 'granted' ? 'ok' : st === 'declined' ? 'overdue' : 'soon'}`}>
                    {sc}: {st.replace('_', ' ')}
                  </span>
                );
              })}
            </div>
            {isOwnerOrAdmin && (
              <form onSubmit={saveConsent} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <select aria-label="Consent scope" value={consentScope} onChange={(e) => setConsentScope(e.target.value)}>
                  {CONSENT_SCOPES.map((sc) => <option key={sc} value={sc}>{sc}</option>)}
                </select>
                <select aria-label="Consent status" value={consentStatus} onChange={(e) => setConsentStatus(e.target.value)}>
                  {CONSENT_STATUSES.map((st) => <option key={st} value={st}>{st.replace('_', ' ')}</option>)}
                </select>
                <input value={consentNote} onChange={(e) => setConsentNote(e.target.value)} placeholder="Consent note (encrypted)" style={{ flex: '1 1 200px' }} />
                <button className="btn secondary" type="submit">Record consent</button>
              </form>
            )}
          </BentoCard>

          <BentoCard span="span-12" label="Referrals">
            <Eyebrow>Support Referrals (Record-keeping only)</Eyebrow>
            {(refType === 'police' || referrals.some((r) => r.type === 'police')) && (
              <div role="note" style={{ padding: '8px 12px', borderRadius: 10, background: '#fef2f2', border: '1px solid #ef4444', marginBottom: 12, fontSize: 13 }}>
                Recorded by staff. Only proceed with the reporter&rsquo;s informed consent unless there is imminent danger.
              </div>
            )}
            {referrals.length === 0 ? (
              <p className="card-sub">No referrals recorded yet.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 10, marginBottom: 16 }}>
                {referrals.map((r) => (
                  <li key={r.id} style={{ padding: '10px 14px', borderRadius: 10, border: '1px solid var(--line)' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                      <strong>[{r.type}] {r.organization}</strong>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {REFERRAL_STATUSES.map((st) => (
                          <button
                            key={st}
                            className="chip"
                            aria-pressed={r.status === st}
                            disabled={!isOwnerOrAdmin || r.status === st}
                            onClick={() => updateReferralStatus(r.id, st)}
                          >
                            {st}
                          </button>
                        ))}
                      </div>
                    </div>
                    {r.notes && <p className="card-sub" style={{ marginTop: 6, marginBottom: 0 }}>{r.notes}</p>}
                  </li>
                ))}
              </ul>
            )}
            {isOwnerOrAdmin && (
              <form onSubmit={addReferral} style={{ display: 'grid', gap: 8 }}>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <select value={refType} onChange={(e) => setRefType(e.target.value)}>
                    {REFERRAL_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                  <input value={refOrg} onChange={(e) => setRefOrg(e.target.value)} placeholder="Organization name" style={{ flex: '1 1 200px' }} />
                  <input value={refNotes} onChange={(e) => setRefNotes(e.target.value)} placeholder="Notes (optional)" style={{ flex: '1 1 200px' }} />
                  <button
                    className="btn"
                    type="submit"
                    disabled={!refOrg.trim() || (refType === 'police' && !policeConsentGranted && (!imminentOverride || imminentReason.trim().length < 10))}
                  >
                    Add referral
                  </button>
                </div>
                {refType === 'police' && !policeConsentGranted && (
                  <div style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--line)', background: '#f7f8fa', fontSize: 13 }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <input type="checkbox" checked={imminentOverride} onChange={(e) => setImminentOverride(e.target.checked)} />
                      Imminent danger override (no police consent recorded yet)
                    </label>
                    {imminentOverride && (
                      <input
                        value={imminentReason}
                        onChange={(e) => setImminentReason(e.target.value)}
                        placeholder="Override reason (min 10 chars)"
                        style={{ marginTop: 6, width: '100%' }}
                      />
                    )}
                  </div>
                )}
              </form>
            )}
          </BentoCard>
        </BentoGrid>
      )}

      {tab === 'messages' && (
        <BentoGrid>
          <BentoCard span="span-12" label="Reporter messages">
            <Eyebrow>Safe Contact: Reporter Message Thread</Eyebrow>
            <p className="card-sub">Phone/text/email outreach must respect Safe contact flags ({safeChannels}). Portal messages are always safe.</p>
            {rep.message_attention && (() => {
              const latestTriaged = [...messages].reverse().find((m) => m.sender === 'reporter' && m.triage_source);
              const srcLabel = latestTriaged?.triage_source === 'live'
                ? 'Jev live'
                : latestTriaged?.triage_source === 'unavailable'
                  ? 'Unavailable'
                  : 'Local rules (offline estimate)';
              return (
                <div role="note" style={{ padding: '10px 12px', borderRadius: 10, background: '#fef2f2', border: '1px solid #ef4444', marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                  <span style={{ fontSize: 13 }}>
                    <strong>Urgent message triage:</strong> A recent reporter message may indicate new danger. Source: {srcLabel}
                  </span>
                  {isOwnerOrAdmin && (
                    <button type="button" className="chip" onClick={acknowledgeMessages}>Acknowledge</button>
                  )}
                </div>
              );
            })()}
            {messages.length === 0 ? (
              <p className="card-sub">No messages yet.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gap: 8, marginBottom: 14 }}>
                {messages.map((m) => (
                  <li key={m.id} style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--card-warm)', border: '1px solid var(--line)' }}>
                    <strong>{m.sender === 'staff' ? 'Staff' : 'Reporter'}</strong>{' '}
                    <span className="card-sub">· {m.created_at?.slice(0, 16).replace('T', ' ')}</span>
                    {m.triage_urgency && (
                      <span className={`sla-chip ${m.triage_urgency === 'urgent_safety' ? 'overdue' : 'soon'}`} style={{ marginLeft: 8, fontSize: 11 }}>
                        {m.triage_urgency.replace(/_/g, ' ')} ({m.triage_source === 'live' ? 'Jev live' : m.triage_source === 'unavailable' ? 'Unavailable' : 'Local rules'})
                      </span>
                    )}
                    {m.message_type === 'resource_card' ? (
                      <div className="card-sub" style={{ marginTop: 4 }}>Shared support resource card</div>
                    ) : (
                      <div style={{ whiteSpace: 'pre-wrap', marginTop: 4 }}>{m.body}</div>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {isOwnerOrAdmin && (
              <div style={{ display: 'grid', gap: 8 }}>
                <form onSubmit={sendMessage} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <input
                    value={msgBody}
                    onChange={(e) => setMsgBody(e.target.value)}
                    placeholder="Write a message to the reporter…"
                    style={{ flex: '1 1 260px' }}
                  />
                  <button className="btn" type="submit" disabled={!msgBody.trim()}>Send to reporter</button>
                  <button type="button" className="btn secondary" onClick={shareSupportCard}>Share support information</button>
                </form>
              </div>
            )}
          </BentoCard>
        </BentoGrid>
      )}

      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}
