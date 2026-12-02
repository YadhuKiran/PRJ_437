import { CloudSun, Calendar } from 'lucide-react';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';

/* Innocuous disguise view (?disguise=1) for shared-device safety. */
export default function DisguiseLanding({ onExitDisguise }: { onExitDisguise: () => void }) {
  return (
    <div className="fade-in" style={{ maxWidth: 'var(--max)', margin: '24px auto', padding: '0 20px' }}>
      <BentoGrid>
        <BentoCard span="span-12" label="Local Weather & Notes">
          <Eyebrow><CloudSun size={14} aria-hidden="true" /> Local Info &amp; Daily Notes</Eyebrow>
          <h1 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)', margin: '6px 0' }}>
            27°C · Partly Cloudy
          </h1>
          <p className="card-sub">Light breeze · Humidity 54% · Clear evening expected.</p>
        </BentoCard>
        <BentoCard span="span-6" label="Reminders">
          <Eyebrow><Calendar size={14} aria-hidden="true" /> Weekly Checklist</Eyebrow>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li>Groceries: rice, lentils, milk, vegetables</li>
            <li>Electricity bill due Friday</li>
            <li>Library book return next Monday</li>
          </ul>
        </BentoCard>
        <BentoCard span="span-6" label="Bookmarks">
          <Eyebrow>Quick Links</Eyebrow>
          <p className="card-sub">Local transit schedule, community bulletin, and utility contacts.</p>
          <button
            className="btn ghost"
            style={{ marginTop: 8, fontSize: 13 }}
            onClick={onExitDisguise}
          >
            Open support portal
          </button>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
