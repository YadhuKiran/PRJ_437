import { useState } from 'react';
import { ArrowRight, ArrowLeft, CheckCircle2, Lock, MapPin } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';
import StepIndicator from '../components/StepIndicator';
import INDIA_CITIES from '../data/india_cities.json';

interface CityEntry {
  city: string;
  state: string;
  lat: number;
  lon: number;
  localities?: string[];
}

function nearestCityOffline(lat: number, lon: number): CityEntry | null {
  let best: CityEntry | null = null;
  let bestDist = Infinity;
  const toRad = (d: number) => (d * Math.PI) / 180;
  for (const c of INDIA_CITIES as CityEntry[]) {
    const dLat = toRad(c.lat - lat);
    const dLon = toRad(c.lon - lon);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat)) * Math.cos(toRad(c.lat)) * Math.sin(dLon / 2) ** 2;
    const dist = 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(a)));
    if (dist < bestDist) {
      bestDist = dist;
      best = c;
    }
  }
  return best;
}

const STEPS = ['Incident', 'Details', 'Contact', 'Review'];

export default function ReportWizard({
  onDone,
}: {
  onDone: (caseId: string, passphrase?: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [description, setDescription] = useState('');
  const [reporterType, setReporterType] = useState('victim');
  const [location, setLocation] = useState('');
  const [incidentDate, setIncidentDate] = useState('');
  const [contact, setContact] = useState('');
  const [safeToCall, setSafeToCall] = useState(false);
  const [safeToText, setSafeToText] = useState(false);
  const [safeToEmail, setSafeToEmail] = useState(false);
  const [bestTime, setBestTime] = useState('');
  const [aiConsent, setAiConsent] = useState(false);
  const [locCity, setLocCity] = useState('');
  const [locLatCoarse, setLocLatCoarse] = useState<number | null>(null);
  const [locLonCoarse, setLocLonCoarse] = useState<number | null>(null);
  const [locKind, setLocKind] = useState<'incident' | 'reporter_current'>('incident');
  const [shareExact, setShareExact] = useState(false);
  const [rawCoords, setRawCoords] = useState<{ lat: number; lon: number } | null>(null);
  const [geoNote, setGeoNote] = useState('');
  const [msg, setMsg] = useState('');
  const [sending, setSending] = useState(false);

  const canNext = step === 0 ? description.trim().length >= 10 : true;

  function useCurrentArea() {
    setGeoNote('');
    if (!navigator.geolocation) {
      setGeoNote('Location is unavailable in this browser. You can type a city or area instead.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        const coarseLat = Math.round(lat * 100) / 100;
        const coarseLon = Math.round(lon * 100) / 100;
        setLocLatCoarse(coarseLat);
        setLocLonCoarse(coarseLon);
        setRawCoords({ lat, lon });
        setLocKind('reporter_current');
        const hit = nearestCityOffline(coarseLat, coarseLon);
        if (hit) {
          setLocCity(hit.city);
          if (!location.trim()) setLocation(hit.city);
          setGeoNote(`Approximate area set to ${hit.city} (${coarseLat}, ${coarseLon}).`);
        } else {
          setGeoNote(`Approximate area set (${coarseLat}, ${coarseLon}).`);
        }
      },
      () => {
        setGeoNote('Could not access location. You can type a city or area instead.');
      },
      { enableHighAccuracy: false, timeout: 8000 },
    );
  }

  async function submit() {
    setMsg('');
    setSending(true);
    try {
      const r = await api('/api/reports', {
        method: 'POST',
        body: JSON.stringify({
          reporter_type: reporterType,
          description: description.trim(),
          location,
          loc_city: locCity || location.trim(),
          loc_lat_coarse: locLatCoarse,
          loc_lon_coarse: locLonCoarse,
          loc_kind: locKind,
          loc_precise: shareExact && rawCoords ? `${rawCoords.lat.toFixed(6)}, ${rawCoords.lon.toFixed(6)}` : '',
          incident_date: incidentDate,
          contact: reporterType === 'anonymous' ? '' : contact,
          safe_to_call: reporterType === 'anonymous' ? false : safeToCall,
          safe_to_text: reporterType === 'anonymous' ? false : safeToText,
          safe_to_email: reporterType === 'anonymous' ? false : safeToEmail,
          best_time: reporterType === 'anonymous' ? '' : bestTime.trim(),
        }),
      });
      onDone(r.case_id, r.passphrase || '');
    } catch (e: unknown) {
      setMsg(e instanceof Error ? e.message : 'Submission failed. Please try again.');
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Report an incident</h2>
      <p className="card-sub">Only provide information you feel safe sharing. You can stay anonymous.</p>
      <StepIndicator steps={STEPS} current={step} />

      <BentoGrid>
        <BentoCard span="span-12" label={`Step ${step + 1}: ${STEPS[step]}`}>
          <Eyebrow>{`0${step + 1} / 0${STEPS.length} · ${STEPS[step]}`}</Eyebrow>

          {step === 0 && (
            <div className="field">
              <h3>What happened?</h3>
              <p className="card-sub">Describe the incident in your own words.</p>
              <label htmlFor="rw-desc" className="sr-only">Incident description</label>
              <textarea
                id="rw-desc" value={description} onChange={(e) => setDescription(e.target.value)}
                placeholder="You don't need to use formal language…"
              />
              <p className="hint">Minimum 10 characters so staff can understand and help.</p>
            </div>
          )}

          {step === 1 && (
            <div className="field">
              <h3>A few details</h3>
              <label htmlFor="rw-type">I am reporting as</label>
              <select id="rw-type" value={reporterType} onChange={(e) => setReporterType(e.target.value)}>
                <option value="victim">The person affected</option>
                <option value="anonymous">Anonymously</option>
                <option value="third_party">On behalf of someone else</option>
              </select>
              <label htmlFor="rw-loc">Location <span className="hint">(optional)</span></label>
              <input
                id="rw-loc"
                list="rw-cities"
                value={location}
                onChange={(e) => { setLocation(e.target.value); setLocCity(e.target.value); setLocKind('incident'); }}
                placeholder="City or area"
              />
              <datalist id="rw-cities">
                {(INDIA_CITIES as CityEntry[]).map((c) => (
                  <option key={`${c.city}-${c.state}`} value={c.city}>{c.state}</option>
                ))}
              </datalist>
              {reporterType === 'third_party' && (
                <p className="hint">Reporting on behalf of someone else: location is optional — share only what you know is safe.</p>
              )}
              {reporterType === 'anonymous' && (
                <p className="hint">Anonymous reports can still include a city or area without sharing contact details.</p>
              )}
              <div style={{ marginTop: 8, padding: 10, borderRadius: 8, border: '1px solid var(--line)', background: '#f7f8fa' }}>
                <button type="button" className="btn secondary" onClick={useCurrentArea}>
                  <MapPin size={15} aria-hidden="true" /> Use my current area
                </button>
                <p className="hint" style={{ marginTop: 6, marginBottom: 4 }}>
                  By clicking this, you consent to sharing an approximate area (rounded to city level). Typing an area is safer on a shared or monitored device.
                </p>
                {geoNote && <p className="card-sub" style={{ margin: '4px 0', fontSize: 13 }}>{geoNote}</p>}
                {rawCoords && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, marginTop: 6, fontWeight: 400 }}>
                    <input type="checkbox" checked={shareExact} onChange={(e) => setShareExact(e.target.checked)} />
                    Share my exact location so help can reach me (stored encrypted; staff must click to reveal)
                  </label>
                )}
              </div>
              <label htmlFor="rw-date" style={{ marginTop: 10 }}>Approximate date <span className="hint">(optional)</span></label>
              <input id="rw-date" value={incidentDate} onChange={(e) => setIncidentDate(e.target.value)} placeholder="e.g. Yesterday evening" />
            </div>
          )}

          {step === 2 && (
            <div className="field">
              <h3>How can staff reach you?</h3>
              <p className="card-sub">
                {reporterType === 'anonymous'
                  ? 'You chose anonymous reporting — no contact needed. You can still continue.'
                  : 'Optional. Leave blank if it is safer not to share contact details.'}
              </p>
              <label htmlFor="rw-contact">Contact <span className="hint">(optional)</span></label>
              <input
                id="rw-contact" value={contact} onChange={(e) => setContact(e.target.value)}
                placeholder="Phone or email — only if safe" disabled={reporterType === 'anonymous'}
              />
              {reporterType !== 'anonymous' && (
                <>
                  <fieldset style={{ border: 'none', padding: 0, margin: '12px 0 6px' }}>
                    <legend style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>Safe ways to reach you</legend>
                    <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToCall} onChange={(e) => setSafeToCall(e.target.checked)} />
                        Safe to call
                      </label>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToText} onChange={(e) => setSafeToText(e.target.checked)} />
                        Safe to text
                      </label>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToEmail} onChange={(e) => setSafeToEmail(e.target.checked)} />
                        Safe to email
                      </label>
                    </div>
                  </fieldset>
                  <label htmlFor="rw-best-time">Best time to contact <span className="hint">(optional)</span></label>
                  <input
                    id="rw-best-time" value={bestTime} onChange={(e) => setBestTime(e.target.value)}
                    placeholder="e.g. Weekdays 10am–2pm"
                  />
                </>
              )}
              <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Lock size={13} aria-hidden="true" /> Contact details are visible only to authorized case handlers.
              </p>
            </div>
          )}

          {step === 3 && (
            <div>
              <h3>Review before submitting</h3>
              <p className="card-sub">Reporting as: <strong>{reporterType.replace('_', ' ')}</strong></p>
              <p style={{ whiteSpace: 'pre-wrap', background: 'var(--card-warm)', border: '1px solid var(--line)', borderRadius: 'var(--r-inner)', padding: 14 }}>
                {description}
              </p>
              {(location || incidentDate) && (
                <p className="card-sub">{[location, incidentDate].filter(Boolean).join(' · ')}</p>
              )}
              <label
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 10,
                  marginTop: 14,
                  padding: 12,
                  borderRadius: 'var(--r-inner)',
                  border: '1px solid var(--line)',
                  background: 'var(--bg-soft, #f8fafc)',
                  fontWeight: 400,
                  fontSize: 14,
                }}
              >
                <input
                  type="checkbox"
                  checked={aiConsent}
                  onChange={(e) => setAiConsent(e.target.checked)}
                  style={{ marginTop: 3 }}
                />
                <span>
                  I understand this report may be analyzed by AI to help authorized staff prioritize
                  urgent cases. Human staff review and make all decisions; submitting does not
                  automatically contact police.
                </span>
              </label>
              {msg && <p className="error-text" role="alert">{msg}</p>}
            </div>
          )}

          {step === 0 && msg && <p className="error-text" role="alert">{msg}</p>}

          <div style={{ display: 'flex', gap: 10, marginTop: 20, flexWrap: 'wrap' }}>
            {step > 0 && (
              <button className="btn ghost" onClick={() => { setStep(step - 1); setMsg(''); }}>
                <ArrowLeft size={16} aria-hidden="true" /> Back
              </button>
            )}
            {step < STEPS.length - 1 && (
              <button className="btn" onClick={() => setStep(step + 1)} disabled={!canNext}>
                Continue <ArrowRight size={16} aria-hidden="true" />
              </button>
            )}
            {step === STEPS.length - 1 && (
              <button className="btn" onClick={submit} disabled={sending || !canNext || !aiConsent}>
                {sending ? 'Submitting…' : (<><CheckCircle2 size={16} aria-hidden="true" /> Submit securely</>)}
              </button>
            )}
          </div>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
