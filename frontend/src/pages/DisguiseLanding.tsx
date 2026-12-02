import { useState } from 'react';
import {
  CloudSun,
  Sun,
  CloudRain,
  Wind,
  Droplets,
  Calendar,
  CheckSquare,
  Square,
  FileText,
  Train,
  Plus,
} from 'lucide-react';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';

type CityWeather = {
  temp: number;
  feelsLike: number;
  condition: string;
  humidity: number;
  wind: string;
  aqi: string;
  forecast: { day: string; hi: number; lo: number; icon: 'sun' | 'cloud' | 'rain' }[];
};

const CITY_WEATHER: Record<string, CityWeather> = {
  Bengaluru: {
    temp: 26,
    feelsLike: 27,
    condition: 'Partly Cloudy',
    humidity: 54,
    wind: '12 km/h NE',
    aqi: '42 · Good',
    forecast: [
      { day: 'Thu', hi: 27, lo: 18, icon: 'cloud' },
      { day: 'Fri', hi: 28, lo: 18, icon: 'sun' },
      { day: 'Sat', hi: 25, lo: 17, icon: 'rain' },
      { day: 'Sun', hi: 26, lo: 17, icon: 'cloud' },
      { day: 'Mon', hi: 28, lo: 18, icon: 'sun' },
    ],
  },
  Mumbai: {
    temp: 31,
    feelsLike: 34,
    condition: 'Warm & Breezy',
    humidity: 68,
    wind: '18 km/h W',
    aqi: '64 · Moderate',
    forecast: [
      { day: 'Thu', hi: 31, lo: 24, icon: 'sun' },
      { day: 'Fri', hi: 32, lo: 25, icon: 'sun' },
      { day: 'Sat', hi: 30, lo: 24, icon: 'cloud' },
      { day: 'Sun', hi: 29, lo: 24, icon: 'rain' },
      { day: 'Mon', hi: 31, lo: 24, icon: 'cloud' },
    ],
  },
  Delhi: {
    temp: 24,
    feelsLike: 24,
    condition: 'Clear Sky',
    humidity: 41,
    wind: '9 km/h NW',
    aqi: '112 · Moderate',
    forecast: [
      { day: 'Thu', hi: 25, lo: 12, icon: 'sun' },
      { day: 'Fri', hi: 24, lo: 11, icon: 'sun' },
      { day: 'Sat', hi: 23, lo: 11, icon: 'cloud' },
      { day: 'Sun', hi: 24, lo: 12, icon: 'sun' },
      { day: 'Mon', hi: 25, lo: 12, icon: 'sun' },
    ],
  },
  Chennai: {
    temp: 30,
    feelsLike: 33,
    condition: 'Coastal Breeze',
    humidity: 70,
    wind: '16 km/h SE',
    aqi: '48 · Good',
    forecast: [
      { day: 'Thu', hi: 30, lo: 24, icon: 'cloud' },
      { day: 'Fri', hi: 31, lo: 24, icon: 'sun' },
      { day: 'Sat', hi: 29, lo: 23, icon: 'rain' },
      { day: 'Sun', hi: 30, lo: 24, icon: 'cloud' },
      { day: 'Mon', hi: 31, lo: 25, icon: 'sun' },
    ],
  },
};

type TaskItem = { id: number; text: string; done: boolean };

const INITIAL_TASKS: TaskItem[] = [
  { id: 1, text: 'Groceries: rice, toor dal, milk, tomatoes, coriander', done: false },
  { id: 2, text: 'Pay monthly electricity bill before Friday 6 PM', done: true },
  { id: 3, text: 'Return library books (due next Monday)', done: false },
  { id: 4, text: 'Pick up pharmacy refill on the way back', done: false },
];

function ForecastIcon({ kind }: { kind: 'sun' | 'cloud' | 'rain' }) {
  if (kind === 'sun') return <Sun size={16} aria-hidden="true" />;
  if (kind === 'rain') return <CloudRain size={16} aria-hidden="true" />;
  return <CloudSun size={16} aria-hidden="true" />;
}

/* Innocuous disguise view (?disguise=1) for shared-device safety. */
export default function DisguiseLanding({ onExitDisguise }: { onExitDisguise: () => void }) {
  const [city, setCity] = useState<string>('Bengaluru');
  const [tasks, setTasks] = useState<TaskItem[]>(INITIAL_TASKS);
  const [newTask, setNewTask] = useState('');
  const [notes, setNotes] = useState(
    'Weekend prep:\n- Dal tadka + jeera rice for lunch\n- Call electrician about kitchen socket (Saturday 10:30 AM)\n- Check metro smart-card balance before Monday commute',
  );

  const weather = CITY_WEATHER[city] || CITY_WEATHER.Bengaluru;
  const todayLabel = new Date().toLocaleDateString('en-IN', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });

  function toggleTask(id: number) {
    setTasks((prev) => prev.map((t) => (t.id === id ? { ...t, done: !t.done } : t)));
  }

  function addTask(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = newTask.trim();
    if (!trimmed) return;
    setTasks((prev) => [...prev, { id: Date.now(), text: trimmed, done: false }]);
    setNewTask('');
  }

  return (
    <div className="fade-in" style={{ maxWidth: 'var(--max)', margin: '20px auto 40px', padding: '0 20px' }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 12,
          marginBottom: 16,
          paddingBottom: 12,
          borderBottom: '1px solid var(--line)',
        }}
      >
        <div>
          <div style={{ fontSize: 18, fontWeight: 700, color: 'var(--navy-900)', display: 'flex', alignItems: 'center', gap: 8 }}>
            <CloudSun size={18} aria-hidden="true" />
            <span>Local Info &amp; Daily Notes</span>
          </div>
          <div className="meta" style={{ marginTop: 2 }}>{todayLabel}</div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <label htmlFor="disguise-city" className="meta">City:</label>
          <select
            id="disguise-city"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            style={{ width: 'auto', padding: '6px 10px', fontSize: 13 }}
          >
            {Object.keys(CITY_WEATHER).map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
      </div>

      <BentoGrid>
        <BentoCard span="span-7" label="Local Weather & Forecast">
          <Eyebrow><CloudSun size={14} aria-hidden="true" /> {city} Weather</Eyebrow>
          <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, marginTop: 6 }}>
            <div>
              <h1 style={{ fontSize: 38, lineHeight: 1.1, color: 'var(--navy-900)', margin: 0 }}>
                {weather.temp}°C · {weather.condition}
              </h1>
              <p className="card-sub" style={{ marginTop: 6 }}>
                Feels like {weather.feelsLike}°C · AQI {weather.aqi}
              </p>
            </div>
            <div style={{ display: 'flex', gap: 16, fontSize: 13, color: 'var(--ink-700)' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Droplets size={14} aria-hidden="true" /> {weather.humidity}% Humidity
              </span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Wind size={14} aria-hidden="true" /> {weather.wind}
              </span>
            </div>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(5, minmax(0, 1fr))',
              gap: 8,
              marginTop: 18,
              paddingTop: 14,
              borderTop: '1px solid var(--line)',
            }}
          >
            {weather.forecast.map((f) => (
              <div
                key={f.day}
                style={{
                  textAlign: 'center',
                  padding: '8px 6px',
                  borderRadius: 'var(--r-inner)',
                  background: 'var(--bg-soft, #f8fafc)',
                  border: '1px solid var(--line)',
                }}
              >
                <div className="meta" style={{ fontWeight: 600 }}>{f.day}</div>
                <div style={{ margin: '6px 0', color: 'var(--navy-900)' }}>
                  <ForecastIcon kind={f.icon} />
                </div>
                <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--navy-900)' }}>
                  {f.hi}° <span className="meta" style={{ fontWeight: 400 }}>/ {f.lo}°</span>
                </div>
              </div>
            ))}
          </div>
        </BentoCard>

        <BentoCard span="span-5" label="Reminders & Checklist">
          <Eyebrow><Calendar size={14} aria-hidden="true" /> Weekly Checklist</Eyebrow>
          <ul style={{ listStyle: 'none', margin: '10px 0 0', padding: 0, display: 'grid', gap: 8 }}>
            {tasks.map((t) => (
              <li key={t.id}>
                <button
                  type="button"
                  onClick={() => toggleTask(t.id)}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    background: 'transparent',
                    border: 'none',
                    padding: '4px 2px',
                    cursor: 'pointer',
                    fontSize: 14,
                    color: t.done ? 'var(--ink-500)' : 'var(--navy-900)',
                    textDecoration: t.done ? 'line-through' : 'none',
                  }}
                >
                  {t.done ? <CheckSquare size={16} aria-hidden="true" /> : <Square size={16} aria-hidden="true" />}
                  <span>{t.text}</span>
                </button>
              </li>
            ))}
          </ul>
          <form onSubmit={addTask} style={{ display: 'flex', gap: 6, marginTop: 12 }}>
            <input
              type="text"
              value={newTask}
              onChange={(e) => setNewTask(e.target.value)}
              placeholder="Add reminder..."
              aria-label="Add reminder"
              style={{ fontSize: 13, padding: '6px 10px' }}
            />
            <button type="submit" className="btn secondary" style={{ padding: '6px 10px', fontSize: 13 }}>
              <Plus size={14} aria-hidden="true" /> Add
            </button>
          </form>
        </BentoCard>

        <BentoCard span="span-6" label="Personal Scratchpad">
          <Eyebrow><FileText size={14} aria-hidden="true" /> Household Notes</Eyebrow>
          <textarea
            rows={5}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            aria-label="Household Notes"
            style={{ marginTop: 8, fontSize: 13.5, lineHeight: 1.5, resize: 'vertical' }}
          />
          <p className="meta" style={{ marginTop: 6 }}>Notes stay in memory only and clear on exit.</p>
        </BentoCard>

        <BentoCard span="span-6" label="Transit & Civic Utilities">
          <Eyebrow><Train size={14} aria-hidden="true" /> Local Transit &amp; Utilities</Eyebrow>
          <ul style={{ margin: '10px 0 0', paddingLeft: 18, fontSize: 14, color: 'var(--ink-700)', lineHeight: 1.7 }}>
            <li><strong>Metro / City Bus:</strong> Peak frequency every 8–10 mins (6:00 AM – 11:00 PM)</li>
            <li><strong>Electricity Fault Helpline:</strong> 1912 (24×7 automated outage status)</li>
            <li><strong>Municipal Civic Desk:</strong> 1533 (Water, sanitation &amp; street-light requests)</li>
            <li><strong>Railway Enquiry:</strong> 139 (PNR, live running status &amp; platform info)</li>
          </ul>
          <div style={{ marginTop: 14, paddingTop: 10, borderTop: '1px solid var(--line)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <span className="meta">Local bulletin · Updated today</span>
            <button
              className="btn ghost"
              style={{ fontSize: 12.5, padding: '5px 10px', color: 'var(--ink-500)' }}
              onClick={onExitDisguise}
            >
              Open support portal
            </button>
          </div>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
