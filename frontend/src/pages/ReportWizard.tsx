import { useState } from 'react';
import { ArrowRight, ArrowLeft, CheckCircle2, Lock, MapPin } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';
import StepIndicator from '../components/StepIndicator';
import { t, useLang } from '../i18n';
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

export default function ReportWizard({
  onDone,
}: {
  onDone: (caseId: string, passphrase?: string) => void;
}) {
  const lang = useLang();
  const steps = [t(lang, 'rw_step_0'), t(lang, 'rw_step_1'), t(lang, 'rw_step_2'), t(lang, 'rw_step_3')];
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
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>{t(lang, 'rw_title')}</h2>
      <p className="card-sub">{t(lang, 'rw_sub')}</p>
      <StepIndicator steps={steps} current={step} />

      <BentoGrid>
        <BentoCard span="span-12" label={`Step ${step + 1}: ${steps[step]}`}>
          <Eyebrow>{`0${step + 1} / 0${steps.length} · ${steps[step]}`}</Eyebrow>

          {step === 0 && (
            <div className="field">
              <h3>{t(lang, 'rw_what_happened')}</h3>
              <p className="card-sub">{t(lang, 'rw_describe')}</p>
              <label htmlFor="rw-desc" className="sr-only">Incident description</label>
              <textarea
                id="rw-desc" value={description} onChange={(e) => setDescription(e.target.value)}
                placeholder={t(lang, 'rw_desc_ph')}
              />
              <p className="hint">{t(lang, 'rw_min_chars')}</p>
            </div>
          )}

          {step === 1 && (
            <div className="field">
              <h3>{t(lang, 'rw_details_title')}</h3>
              <label htmlFor="rw-type">{t(lang, 'rw_reporting_as')}</label>
              <select id="rw-type" value={reporterType} onChange={(e) => setReporterType(e.target.value)}>
                <option value="victim">{t(lang, 'rw_type_victim')}</option>
                <option value="anonymous">{t(lang, 'rw_type_anon')}</option>
                <option value="third_party">{t(lang, 'rw_type_third')}</option>
              </select>
              <label htmlFor="rw-loc">{t(lang, 'rw_location')} <span className="hint">{t(lang, 'rw_optional')}</span></label>
              <input
                id="rw-loc"
                list="rw-cities"
                value={location}
                onChange={(e) => { setLocation(e.target.value); setLocCity(e.target.value); setLocKind('incident'); }}
                placeholder={t(lang, 'rw_loc_ph')}
              />
              <datalist id="rw-cities">
                {(INDIA_CITIES as CityEntry[]).map((c) => (
                  <option key={`${c.city}-${c.state}`} value={c.city}>{c.state}</option>
                ))}
              </datalist>
              {reporterType === 'third_party' && (
                <p className="hint">Reporting on behalf of someone else: location is optional - share only what you know is safe.</p>
              )}
              {reporterType === 'anonymous' && (
                <p className="hint">Anonymous reports can still include a city or area without sharing contact details.</p>
              )}
              <div style={{ marginTop: 8, padding: 10, borderRadius: 8, border: '1px solid var(--line)', background: 'var(--bg)' }}>
                <button type="button" className="btn secondary" onClick={useCurrentArea}>
                  <MapPin size={15} aria-hidden="true" /> {t(lang, 'rw_use_area')}
                </button>
                <p className="hint" style={{ marginTop: 6, marginBottom: 4 }}>
                  {t(lang, 'rw_area_hint')}
                </p>
                {geoNote && <p className="card-sub" style={{ margin: '4px 0', fontSize: 13 }}>{geoNote}</p>}
                {rawCoords && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, marginTop: 6, fontWeight: 400 }}>
                    <input type="checkbox" checked={shareExact} onChange={(e) => setShareExact(e.target.checked)} />
                    {t(lang, 'rw_exact_loc')}
                  </label>
                )}
              </div>
              <label htmlFor="rw-date" style={{ marginTop: 10 }}>{t(lang, 'rw_approx_date')} <span className="hint">{t(lang, 'rw_optional')}</span></label>
              <input id="rw-date" value={incidentDate} onChange={(e) => setIncidentDate(e.target.value)} placeholder={t(lang, 'rw_date_ph')} />
            </div>
          )}

          {step === 2 && (
            <div className="field">
              <h3>{t(lang, 'rw_reach_title')}</h3>
              <p className="card-sub">
                {reporterType === 'anonymous'
                  ? t(lang, 'rw_anon_contact_note')
                  : t(lang, 'rw_opt_contact_note')}
              </p>
              <label htmlFor="rw-contact">{t(lang, 'rw_contact_label')} <span className="hint">{t(lang, 'rw_optional')}</span></label>
              <input
                id="rw-contact" value={contact} onChange={(e) => setContact(e.target.value)}
                placeholder={t(lang, 'rw_contact_ph')} disabled={reporterType === 'anonymous'}
              />
              {reporterType !== 'anonymous' && (
                <>
                  <fieldset style={{ border: 'none', padding: 0, margin: '12px 0 6px' }}>
                    <legend style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>{t(lang, 'rw_safe_ways')}</legend>
                    <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToCall} onChange={(e) => setSafeToCall(e.target.checked)} />
                        {t(lang, 'rw_safe_call')}
                      </label>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToText} onChange={(e) => setSafeToText(e.target.checked)} />
                        {t(lang, 'rw_safe_text')}
                      </label>
                      <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 400 }}>
                        <input type="checkbox" checked={safeToEmail} onChange={(e) => setSafeToEmail(e.target.checked)} />
                        {t(lang, 'rw_safe_email')}
                      </label>
                    </div>
                  </fieldset>
                  <label htmlFor="rw-best-time">{t(lang, 'rw_best_time')} <span className="hint">{t(lang, 'rw_optional')}</span></label>
                  <input
                    id="rw-best-time" value={bestTime} onChange={(e) => setBestTime(e.target.value)}
                    placeholder={t(lang, 'rw_best_time_ph')}
                  />
                </>
              )}
              <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Lock size={13} aria-hidden="true" /> {t(lang, 'rw_contact_privacy')}
              </p>
            </div>
          )}

          {step === 3 && (
            <div>
              <h3>{t(lang, 'rw_review_title')}</h3>
              <p className="card-sub">{t(lang, 'rw_review_as')} <strong>{reporterType.replace('_', ' ')}</strong></p>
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
                  background: 'var(--card-warm)',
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
                <span>{t(lang, 'rw_ai_consent')}</span>
              </label>
              {msg && <p className="error-text" role="alert">{msg}</p>}
            </div>
          )}

          {step === 0 && msg && <p className="error-text" role="alert">{msg}</p>}

          <div style={{ display: 'flex', gap: 10, marginTop: 20, flexWrap: 'wrap' }}>
            {step > 0 && (
              <button className="btn ghost" onClick={() => { setStep(step - 1); setMsg(''); }}>
                <ArrowLeft size={16} aria-hidden="true" /> {t(lang, 'rw_back')}
              </button>
            )}
            {step < steps.length - 1 && (
              <button className="btn" onClick={() => setStep(step + 1)} disabled={!canNext}>
                {t(lang, 'rw_continue')} <ArrowRight size={16} aria-hidden="true" />
              </button>
            )}
            {step === steps.length - 1 && (
              <button className="btn" onClick={submit} disabled={sending || !canNext || !aiConsent}>
                {sending ? t(lang, 'rw_submitting') : (<><CheckCircle2 size={16} aria-hidden="true" /> {t(lang, 'rw_submit')}</>)}
              </button>
            )}
          </div>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
