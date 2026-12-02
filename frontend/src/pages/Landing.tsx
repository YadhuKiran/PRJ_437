import { Lock, HeartHandshake, PhoneCall, ArrowRight, Search } from 'lucide-react';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';
import { t, useLang } from '../i18n';
import type { PublicView } from '../types';

export default function Landing({ go }: { go: (v: PublicView) => void }) {
  const lang = useLang();
  return (
    <div className="fade-in">
      <BentoGrid>
        <BentoCard span="span-12" className="hero" label="Welcome">
          <Eyebrow>{t(lang, 'hero_eyebrow')}</Eyebrow>
          <h1>{t(lang, 'hero_title')}</h1>
          <p className="lead">{t(lang, 'hero_sub')}</p>
          <div className="hero-actions">
            <button className="btn" onClick={() => go('report')}>
              {t(lang, 'report_cta')} <ArrowRight size={17} aria-hidden="true" />
            </button>
            <button className="btn secondary" onClick={() => go('track')}>
              <Search size={17} aria-hidden="true" /> {t(lang, 'track_cta')}
            </button>
          </div>
          <p className="hint" style={{ marginTop: 16, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Lock size={14} aria-hidden="true" /> {t(lang, 'hero_hint')}
          </p>
        </BentoCard>

        <BentoCard span="span-4" label="Privacy">
          <Lock size={22} color="var(--navy-800)" aria-hidden="true" />
          <h3 className="card-title" style={{ marginTop: 8 }}>{t(lang, 'card_privacy_title')}</h3>
          <p className="card-sub">{t(lang, 'card_privacy_body')}</p>
        </BentoCard>

        <BentoCard span="span-4" label="Support">
          <HeartHandshake size={22} color="var(--navy-800)" aria-hidden="true" />
          <h3 className="card-title" style={{ marginTop: 8 }}>{t(lang, 'card_support_title')}</h3>
          <p className="card-sub">{t(lang, 'card_support_body')}</p>
          <button className="btn ghost" onClick={() => go('resources')}>{t(lang, 'card_support_btn')}</button>
        </BentoCard>

        <BentoCard span="span-4" className="navy" label="Emergency help">
          <PhoneCall size={22} aria-hidden="true" />
          <h3 className="card-title" style={{ marginTop: 8 }}>{t(lang, 'card_emergency_title')}</h3>
          <p className="card-sub">{t(lang, 'card_emergency_body')}</p>
          <a className="btn secondary" href="tel:112">{t(lang, 'card_emergency_btn')}</a>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
