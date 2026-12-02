import { useCallback, useEffect, useState } from 'react';
import { ClipboardList, RefreshCw, Save, Trash2 } from 'lucide-react';
import { api, ApiError } from '../api';
import type { SafetyPlanContent, SafetyPlanRecord } from '../types';

interface Answers {
  living_situation: string;
  immediate_danger: boolean;
  children: boolean;
  has_safe_place: boolean;
  trusted_support: string;
  emergency_contact: string;
  documents: boolean;
  medical_needs: boolean;
  financial_dependence: boolean;
  safe_communication: boolean;
}

const EMPTY: Answers = {
  living_situation: '',
  immediate_danger: false,
  children: false,
  has_safe_place: false,
  trusted_support: '',
  emergency_contact: '',
  documents: false,
  medical_needs: false,
  financial_dependence: false,
  safe_communication: false,
};

/**
 * Personalized, editable safety plan (Module 3). Plan text is generated from
 * the explicit questionnaire only; nothing is inferred, and the plan never
 * pressures a survivor to leave. "Save plan" can be turned off to generate an
 * ephemeral plan that is never written to the database.
 */
export default function SafetyPlan({ reportId }: { reportId: number }) {
  const [record, setRecord] = useState<SafetyPlanRecord | null>(null);
  const [answers, setAnswers] = useState<Answers>(EMPTY);
  const [savePersist, setSavePersist] = useState(true);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showForm, setShowForm] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const r = await api<SafetyPlanRecord>(`/api/reports/${reportId}/safety-plan`);
      setRecord(r);
    } catch (e: unknown) {
      if (e instanceof ApiError && e.status === 404) {
        setRecord(null);
      } else {
        setError(e instanceof Error ? e.message : 'Unable to load the safety plan.');
      }
    } finally {
      setLoading(false);
    }
  }, [reportId]);

  useEffect(() => { load(); }, [load]);

  function set<K extends keyof Answers>(key: K, value: Answers[K]) {
    setAnswers((prev) => ({ ...prev, [key]: value }));
  }

  async function generate() {
    setGenerating(true);
    setError('');
    setNotice('');
    try {
      const r = await api<SafetyPlanRecord>(`/api/reports/${reportId}/safety-plan`, {
        method: 'POST',
        body: JSON.stringify({ answers, save: savePersist }),
      });
      setRecord(r);
      setNotice(r.ephemeral
        ? 'Plan generated without saving. Nothing was stored.'
        : 'Plan generated and saved to this case.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not generate a plan.');
    } finally {
      setGenerating(false);
    }
  }

  function patchContent(mut: (c: SafetyPlanContent) => void) {
    setRecord((prev) => {
      if (!prev) return prev;
      const next = JSON.parse(JSON.stringify(prev)) as SafetyPlanRecord;
      mut(next.content);
      return next;
    });
  }

  function toggleItem(sectionId: string, itemId: string, done: boolean) {
    patchContent((c) => {
      const s = c.sections.find((x) => x.id === sectionId);
      const it = s?.items.find((x) => x.id === itemId);
      if (it) it.done = done;
    });
  }

  function setItemText(sectionId: string, itemId: string, text: string) {
    patchContent((c) => {
      const s = c.sections.find((x) => x.id === sectionId);
      const it = s?.items.find((x) => x.id === itemId);
      if (it) it.text = text;
    });
  }

  function setNotes(value: string) {
    patchContent((c) => { c.notes = value; });
  }

  async function save() {
    if (!record || record.id == null) return;
    setSaving(true);
    setError('');
    setNotice('');
    try {
      const r = await api<SafetyPlanRecord>(`/api/reports/${reportId}/safety-plan`, {
        method: 'PUT',
        body: JSON.stringify({ content: record.content }),
      });
      setRecord(r);
      setNotice('Safety plan updated.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not save the plan.');
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!record || record.id == null) return;
    setSaving(true);
    setError('');
    try {
      await api(`/api/reports/${reportId}/safety-plan`, { method: 'DELETE' });
      setRecord(null);
      setNotice('Safety plan deleted.');
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not delete the plan.');
    } finally {
      setSaving(false);
    }
  }

  const content = record?.content || null;

  return (
    <section className="panel detail-analysis" aria-labelledby="safety-title">
      <div className="panel-head">
        <h2 id="safety-title">Safety plan</h2>
        <span className="card-sub">Generated from your answers · editable · no automatic contact</span>
      </div>

      <div className="safety-actions">
        <button
          type="button"
          className="btn ghost btn-compact"
          onClick={() => setShowForm((v) => !v)}
        >
          <ClipboardList size={16} aria-hidden="true" />
          {showForm ? 'Hide questions' : content ? 'Regenerate' : 'Build a plan'}
        </button>
        <label className="toggle-row">
          <input
            type="checkbox"
            checked={savePersist}
            onChange={(e) => setSavePersist(e.target.checked)}
          />
          Save plan to this case
        </label>
      </div>

      {loading ? (
        <p className="card-sub">Loading safety plan…</p>
      ) : (
        <>
          {showForm && (
            <div className="safety-form">
              <div className="field">
                <label htmlFor="sp-living">Living situation</label>
                <select
                  id="sp-living"
                  value={answers.living_situation}
                  onChange={(e) => set('living_situation', e.target.value)}
                >
                  <option value="">Prefer not to say</option>
                  <option value="with_partner">Living with the other person</option>
                  <option value="with_family">Living with family</option>
                  <option value="with_others">Living with others</option>
                  <option value="alone">Living alone</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="sp-trusted">Trusted person (optional)</label>
                <input
                  id="sp-trusted" type="text" maxLength={120}
                  value={answers.trusted_support}
                  onChange={(e) => set('trusted_support', e.target.value)}
                  placeholder="First name or role only"
                />
              </div>
              <div className="field">
                <label htmlFor="sp-contact">Emergency contact (optional)</label>
                <input
                  id="sp-contact" type="text" maxLength={120}
                  value={answers.emergency_contact}
                  onChange={(e) => set('emergency_contact', e.target.value)}
                />
              </div>
              <fieldset className="safety-checks">
                <legend>Include in the plan</legend>
                {([
                  ['immediate_danger', 'There is an immediate danger right now'],
                  ['children', 'Children are involved'],
                  ['has_safe_place', 'I have a safe place to keep things'],
                  ['documents', 'I have access to important documents'],
                  ['medical_needs', 'There are medical needs'],
                  ['financial_dependence', 'Finances are controlled by someone else'],
                  ['safe_communication', 'I worry my phone or accounts are monitored'],
                ] as [keyof Answers, string][]).map(([key, label]) => (
                  <label key={key} className="toggle-row">
                    <input
                      type="checkbox"
                      checked={Boolean(answers[key])}
                      onChange={(e) => set(key, e.target.checked as never)}
                    />
                    {label}
                  </label>
                ))}
              </fieldset>
              <button className="btn btn-compact" type="button" onClick={generate} disabled={generating}>
                <RefreshCw size={16} aria-hidden="true" />
                {generating ? 'Generating…' : 'Generate safety plan'}
              </button>
            </div>
          )}

          {error && <p className="error-text" role="alert">{error}</p>}
          {notice && <p className="card-sub evidence-notice" role="status">{notice}</p>}

          {content ? (
            <div className="safety-plan">
              <p className="safety-disclaimer">{content.disclaimer}</p>
              {content.sections.map((section) => (
                <div className="safety-section" key={section.id}>
                  <h3>{section.title}</h3>
                  <ul className="safety-items">
                    {section.items.map((item) => (
                      <li key={item.id}>
                        <input
                          type="checkbox"
                          checked={item.done}
                          onChange={(e) => toggleItem(section.id, item.id, e.target.checked)}
                          aria-label={`Mark done: ${item.text}`}
                        />
                        <input
                          className="safety-item-text"
                          value={item.text}
                          onChange={(e) => setItemText(section.id, item.id, e.target.value)}
                          aria-label="Edit step"
                        />
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
              <div className="field">
                <label htmlFor="sp-notes">My notes</label>
                <textarea
                  id="sp-notes"
                  value={content.notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Add your own steps or notes"
                />
              </div>
              <div className="safety-actions">
                <button
                  type="button"
                  className="btn btn-compact"
                  onClick={save}
                  disabled={saving || record?.id == null}
                  title={record?.id == null ? 'This plan was not saved' : 'Save changes'}
                >
                  <Save size={16} aria-hidden="true" /> {saving ? 'Saving…' : 'Save changes'}
                </button>
                {record?.id != null && (
                  <button type="button" className="btn ghost btn-compact" onClick={remove} disabled={saving}>
                    <Trash2 size={16} aria-hidden="true" /> Delete plan
                  </button>
                )}
              </div>
              {record?.id == null && (
                <p className="card-sub">This plan is not stored. Regenerate with “Save plan” enabled to keep it.</p>
              )}
            </div>
          ) : (
            <p className="card-sub">
              No safety plan yet. Answer the optional questions to generate one, or leave it unset.
            </p>
          )}
        </>
      )}
    </section>
  );
}
