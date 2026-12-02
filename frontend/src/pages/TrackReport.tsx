import { useEffect, useState } from 'react';
import { Search, Trash2, Send, Eye, EyeOff, Edit3 } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow, StatusBadge } from '../components/ui';

const STAGE_ORDER = ['new', 'under_review', 'closed'];
const STAGE_LABEL: Record<string, string> = {
  new: 'Submitted', under_review: 'Under Review', closed: 'Resolved / Closed',
};

const NEXT_STEPS = [
  'Submitted — your report is stored securely.',
  'A caseworker is assigned to review your report.',
  'Reviewed — a caseworker assesses support options.',
  'Support options shared — safe resources or follow-up via your chosen preferences.',
  'Closed — resolved or withdrawn at your request.',
];

interface MsgItem {
  id: number;
  sender: string;
  message_type?: string;
  body: string;
  created_at: string;
}

interface OpenInfoReq {
  id: number;
  requested_fields: string[];
  message: string;
  created_at: string;
}

interface ReporterDetails {
  case_id: string;
  status: string;
  location: string;
  incident_date: string;
  description: string;
  contact: string;
  safe_to_call: boolean;
  safe_to_text: boolean;
  safe_to_email: boolean;
  best_time: string;
  open_info_requests: OpenInfoReq[];
}

export default function TrackReport({
  initialCaseId = '',
  initialPassphrase = '',
}: {
  initialCaseId?: string;
  initialPassphrase?: string;
}) {
  const [caseId, setCaseId] = useState(initialCaseId);
  const [passphrase, setPassphrase] = useState(initialPassphrase);
  const [result, setResult] = useState<{ case_id: string; status: string; assigned?: boolean } | null>(null);
  const [messages, setMessages] = useState<MsgItem[]>([]);
  const [reply, setReply] = useState('');
  const [msg, setMsg] = useState('');
  const [withdrawnMsg, setWithdrawnMsg] = useState('');
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [details, setDetails] = useState<ReporterDetails | null>(null);
  const [showDetails, setShowDetails] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saveBusy, setSaveBusy] = useState(false);
  const [editNotice, setEditNotice] = useState('');
  const [editLoc, setEditLoc] = useState('');
  const [editDate, setEditDate] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [editContact, setEditContact] = useState('');
  const [editCall, setEditCall] = useState(false);
  const [editText, setEditText] = useState(false);
  const [editEmail, setEditEmail] = useState(false);
  const [editBestTime, setEditBestTime] = useState('');

  useEffect(() => {
    if (!showDetails) return;
    const timer = window.setTimeout(() => {
      setShowDetails(false);
      setEditing(false);
    }, 120000);
    return () => window.clearTimeout(timer);
  }, [showDetails, editing, editLoc, editDate, editDesc, editContact]);

  function syncEditFields(d: ReporterDetails) {
    setEditLoc(d.location || '');
    setEditDate(d.incident_date || '');
    setEditDesc(d.description || '');
    setEditContact(d.contact || '');
    setEditCall(Boolean(d.safe_to_call));
    setEditText(Boolean(d.safe_to_text));
    setEditEmail(Boolean(d.safe_to_email));
    setEditBestTime(d.best_time || '');
  }

  function querySuffix() {
    const pp = passphrase.trim().toLowerCase();
    return pp ? `?passphrase=${encodeURIComponent(pp)}` : '';
  }

  async function lookup(e?: React.FormEvent) {
    e?.preventDefault();
    setMsg('');
    setWithdrawnMsg('');
    setResult(null);
    setMessages([]);
    setDetails(null);
    setShowDetails(false);
    setEditing(false);
    setEditNotice('');
    const id = caseId.trim().toUpperCase();
    if (!id) { setMsg('Enter the Case ID you received after submitting.'); return; }
    setLoading(true);
    try {
      const q = querySuffix();
      const r = await api(`/api/reports/by-case/${encodeURIComponent(id)}${q}`);
      setResult(r);
      const [msgs, det] = await Promise.all([
        api(`/api/reports/by-case/${encodeURIComponent(id)}/messages${q}`).catch(() => []),
        api(`/api/reports/by-case/${encodeURIComponent(id)}/details${q}`).catch(() => null),
      ]);
      setMessages(Array.isArray(msgs) ? msgs : []);
      if (det) {
        setDetails(det);
        syncEditFields(det);
      }
    } catch {
      // Never expose whether an ID exists vs. wrong passphrase — single calm message.
      setMsg('We could not find a matching report. Check your Case ID and passphrase.');
    } finally {
      setLoading(false);
    }
  }

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!result || !reply.trim()) return;
    setSending(true);
    setMsg('');
    try {
      const created = await api(`/api/reports/by-case/${encodeURIComponent(result.case_id)}/messages${querySuffix()}`, {
        method: 'POST',
        body: JSON.stringify({ body: reply.trim() }),
      });
      setMessages((prev) => [...prev, created]);
      setReply('');
    } catch {
      setMsg('Unable to send message right now. Please try again.');
    } finally {
      setSending(false);
    }
  }

  async function saveDetails(e: React.FormEvent) {
    e.preventDefault();
    if (!result) return;
    setSaveBusy(true);
    setEditNotice('');
    try {
      const updated = await api(`/api/reports/by-case/${encodeURIComponent(result.case_id)}/details${querySuffix()}`, {
        method: 'PATCH',
        body: JSON.stringify({
          location: editLoc,
          incident_date: editDate,
          description: editDesc,
          contact: editContact,
          safe_to_call: editCall,
          safe_to_text: editText,
          safe_to_email: editEmail,
          best_time: editBestTime,
        }),
      });
      setDetails(updated);
      syncEditFields(updated);
      setEditing(false);
      setEditNotice('Your report details have been updated.');
    } catch (err: unknown) {
      const text = err instanceof Error ? err.message : '';
      if (text.toLowerCase().includes('closed')) {
        setEditNotice('This case is closed and can no longer be edited.');
      } else {
        setEditNotice('Unable to save changes right now. Please try again.');
      }
    } finally {
      setSaveBusy(false);
    }
  }

  async function withdraw() {
    if (!result) return;
    setMsg('');
    setLoading(true);
    try {
      const r = await api(`/api/reports/by-case/${encodeURIComponent(result.case_id)}/withdraw`, {
        method: 'POST',
        body: JSON.stringify({ passphrase: passphrase.trim().toLowerCase() }),
      });
      setResult((prev) => (prev ? { ...prev, status: r.status } : r));
      setWithdrawnMsg('Your report has been withdrawn and contact details cleared.');
    } catch {
      setMsg('Unable to withdraw report right now.');
    } finally {
      setLoading(false);
    }
  }

  const stageIdx = result ? Math.max(0, STAGE_ORDER.indexOf(result.status)) : -1;

  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Track your report</h2>
      <p className="card-sub">Only status and secure messages are shown here — never your incident details.</p>
      <BentoGrid>
        <BentoCard span="span-6" label="Track your report">
          <Eyebrow>Track your report</Eyebrow>
          <form onSubmit={lookup} className="field">
            <label htmlFor="tr-id">Case ID</label>
            <input
              id="tr-id" value={caseId} onChange={(e) => setCaseId(e.target.value)}
              placeholder="SR-_____"
              autoComplete="off" style={{ textTransform: 'uppercase' }}
            />
            <label htmlFor="tr-pass" style={{ marginTop: 10 }}>Tracking passphrase</label>
            <input
              id="tr-pass" value={passphrase} onChange={(e) => setPassphrase(e.target.value)}
              placeholder="e.g. amber-cedar-river"
              autoComplete="off"
            />
            {msg && <p className="error-text" role="alert">{msg}</p>}
            <div style={{ marginTop: 12 }}>
              <button className="btn" type="submit" disabled={loading}>
                <Search size={16} aria-hidden="true" /> {loading ? 'Checking…' : 'View Status'}
              </button>
            </div>
          </form>
        </BentoCard>

        <BentoCard span="span-6" label="Case status">
          <Eyebrow>Case status</Eyebrow>
          {!result ? (
            <p className="card-sub">Enter your Case ID and passphrase to see where your report stands.</p>
          ) : (
            <div>
              <h3>CASE {result.case_id}</h3>
              <StatusBadge status={result.status} />
              <p className="card-sub" style={{ marginTop: 8 }}>
                {result.assigned
                  ? 'A caseworker has been assigned to your report.'
                  : 'Waiting for a caseworker to be assigned.'}
              </p>
              <ol className="timeline" style={{ marginTop: 14 }}>
                {STAGE_ORDER.map((s, i) => (
                  <li key={s} className={i <= stageIdx ? 'done' : ''}>
                    <span className="t-dot" aria-hidden="true" />
                    <div className="t-action">{STAGE_LABEL[s]}</div>
                    <div className="t-sub">
                      {i < stageIdx ? 'Completed' : i === stageIdx ? 'Current stage' : 'Pending'}
                    </div>
                  </li>
                ))}
              </ol>
              {result.status !== 'closed' && (
                <button
                  className="btn ghost"
                  style={{ marginTop: 12, fontSize: 13 }}
                  onClick={withdraw}
                  disabled={loading}
                >
                  <Trash2 size={14} aria-hidden="true" /> Withdraw report
                </button>
              )}
              {withdrawnMsg && <p className="card-sub" role="status" style={{ marginTop: 8 }}>{withdrawnMsg}</p>}
            </div>
          )}
        </BentoCard>

        {result && details && details.open_info_requests && details.open_info_requests.length > 0 && (
          <BentoCard span="span-12" label="Information requested">
            <Eyebrow>Update Requested</Eyebrow>
            {details.open_info_requests.map((ir) => (
              <div key={ir.id} style={{ marginBottom: 8 }}>
                <p style={{ margin: '0 0 4px' }}>
                  <strong>A caseworker would like:</strong> {ir.requested_fields.map((f) => f.replace(/_/g, ' ')).join(', ')}
                </p>
                {ir.message && <p className="card-sub" style={{ margin: 0 }}>{ir.message}</p>}
              </div>
            ))}
            {result.status !== 'closed' && (
              <button
                type="button"
                className="btn secondary"
                style={{ marginTop: 8 }}
                onClick={() => { setShowDetails(true); setEditing(true); }}
              >
                <Edit3 size={15} aria-hidden="true" /> Update requested details
              </button>
            )}
          </BentoCard>
        )}

        {result && details && (
          <BentoCard span="span-12" label="Your report">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <Eyebrow>Your Report</Eyebrow>
              <button
                type="button"
                className="btn ghost"
                onClick={() => { setShowDetails((v) => !v); setEditing(false); }}
              >
                {showDetails ? <><EyeOff size={15} aria-hidden="true" /> Hide my report</> : <><Eye size={15} aria-hidden="true" /> Show my report</>}
              </button>
            </div>
            {!showDetails ? (
              <p className="card-sub" style={{ marginTop: 6 }}>
                Your report details are hidden by default for privacy. Click &ldquo;Show my report&rdquo; to view or update them.
              </p>
            ) : (
              <div style={{ marginTop: 10 }}>
                <p className="card-sub" style={{ fontSize: 12 }}>Auto-hides after 2 minutes of inactivity.</p>
                {!editing ? (
                  <div>
                    <div className="mini-grid" style={{ marginBottom: 10 }}>
                      <div className="mini"><Eyebrow>Location</Eyebrow><strong>{details.location || 'Not provided'}</strong></div>
                      <div className="mini"><Eyebrow>Incident date</Eyebrow><strong>{details.incident_date || 'Not provided'}</strong></div>
                      <div className="mini"><Eyebrow>Contact</Eyebrow><strong>{details.contact || 'Anonymous'}</strong></div>
                      <div className="mini">
                        <Eyebrow>Safe contact</Eyebrow>
                        <strong>
                          {[details.safe_to_call ? 'Call' : '', details.safe_to_text ? 'Text' : '', details.safe_to_email ? 'Email' : ''].filter(Boolean).join(', ') || 'Portal only'}
                          {details.best_time ? ` (${details.best_time})` : ''}
                        </strong>
                      </div>
                    </div>
                    <p style={{ whiteSpace: 'pre-wrap' }}>{details.description}</p>
                    {result.status !== 'closed' && (
                      <button type="button" className="btn secondary" onClick={() => setEditing(true)}>
                        <Edit3 size={15} aria-hidden="true" /> Edit details
                      </button>
                    )}
                  </div>
                ) : (
                  <form onSubmit={saveDetails} className="field" style={{ display: 'grid', gap: 10 }}>
                    <div>
                      <label htmlFor="ed-loc">Location</label>
                      <input id="ed-loc" value={editLoc} onChange={(e) => setEditLoc(e.target.value)} />
                    </div>
                    <div>
                      <label htmlFor="ed-date">Incident date</label>
                      <input id="ed-date" value={editDate} onChange={(e) => setEditDate(e.target.value)} />
                    </div>
                    <div>
                      <label htmlFor="ed-desc">Description</label>
                      <textarea id="ed-desc" rows={4} value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
                    </div>
                    <div>
                      <label htmlFor="ed-contact">Contact (optional)</label>
                      <input id="ed-contact" value={editContact} onChange={(e) => setEditContact(e.target.value)} />
                    </div>
                    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <input type="checkbox" checked={editCall} onChange={(e) => setEditCall(e.target.checked)} /> Safe to call
                      </label>
                      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <input type="checkbox" checked={editText} onChange={(e) => setEditText(e.target.checked)} /> Safe to text
                      </label>
                      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <input type="checkbox" checked={editEmail} onChange={(e) => setEditEmail(e.target.checked)} /> Safe to email
                      </label>
                    </div>
                    <div>
                      <label htmlFor="ed-time">Best time</label>
                      <input id="ed-time" value={editBestTime} onChange={(e) => setEditBestTime(e.target.value)} />
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn" type="submit" disabled={saveBusy}>{saveBusy ? 'Saving…' : 'Save changes'}</button>
                      <button className="btn ghost" type="button" onClick={() => { setEditing(false); syncEditFields(details); }}>Cancel</button>
                    </div>
                  </form>
                )}
                {editNotice && <p className="card-sub" role="status" style={{ marginTop: 8 }}>{editNotice}</p>}
              </div>
            )}
          </BentoCard>
        )}

        {result && (
          <BentoCard span="span-12" label="Secure messages">
            <Eyebrow>Secure Message Thread</Eyebrow>
            <p className="card-sub">
              You can message your assigned caseworker here without sharing phone or email.
            </p>
            {messages.length === 0 ? (
              <p className="card-sub">No messages yet.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0, margin: '8px 0 12px', display: 'grid', gap: 8 }}>
                {messages.map((m) => (
                  <li
                    key={m.id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: 'var(--r-inner)',
                      background: m.sender === 'staff' ? 'var(--card-warm)' : '#eef2ff',
                      border: '1px solid var(--line)',
                    }}
                  >
                    <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--navy-800)' }}>
                      {m.sender === 'staff' ? 'Caseworker' : 'You'} · {m.created_at?.slice(0, 16).replace('T', ' ')}
                    </div>
                    {m.message_type === 'resource_card' ? (() => {
                      try {
                        const card = JSON.parse(m.body);
                        return (
                          <div style={{ marginTop: 6, padding: 10, borderRadius: 8, background: '#ffffff', border: '1px solid var(--line)' }}>
                            <strong>{card.title}</strong>
                            <p className="card-sub" style={{ margin: '4px 0 8px' }}>{card.note}</p>
                            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13 }}>
                              {(card.resources || []).map((res: { name: string; detail: string }) => (
                                <li key={res.name}><strong>{res.name}:</strong> {res.detail}</li>
                              ))}
                            </ul>
                          </div>
                        );
                      } catch {
                        return <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{m.body}</div>;
                      }
                    })() : (
                      <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{m.body}</div>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {result.status !== 'closed' && (
              <form onSubmit={sendMessage} className="field" style={{ marginTop: 8 }}>
                <label htmlFor="tr-msg" className="sr-only">Write a message</label>
                <textarea
                  id="tr-msg"
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                  placeholder="Write a message to your caseworker…"
                  rows={3}
                />
                <div style={{ marginTop: 8 }}>
                  <button className="btn secondary" type="submit" disabled={sending || !reply.trim()}>
                    <Send size={15} aria-hidden="true" /> {sending ? 'Sending…' : 'Send message'}
                  </button>
                </div>
              </form>
            )}
          </BentoCard>
        )}

        <BentoCard span="span-12" label="What happens next">
          <Eyebrow>What happens next</Eyebrow>
          <ol style={{ margin: '8px 0 0', paddingLeft: 20, display: 'grid', gap: 6 }}>
            {NEXT_STEPS.map((step) => (
              <li key={step} className="card-sub" style={{ margin: 0 }}>{step}</li>
            ))}
          </ol>
          <p className="card-sub" style={{ marginTop: 12 }}>
            This is not an emergency service. If you are in immediate danger, call{' '}
            <a href="tel:112" style={{ fontWeight: 700 }}>112</a> or{' '}
            <a href="tel:181" style={{ fontWeight: 700 }}>181</a> (Women Helpline).
          </p>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
