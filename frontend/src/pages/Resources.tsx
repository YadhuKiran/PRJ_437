import { useEffect, useState } from 'react';
import { PhoneCall, HeartHandshake, Scale, Users, LifeBuoy } from 'lucide-react';
import { api } from '../api';
import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';
import { t, useLang } from '../i18n';

export default function Resources() {
  const lang = useLang();
  const [server, setServer] = useState<{ name: string; detail: string }[]>([]);

  const cards = [
    { icon: PhoneCall, title: t(lang, 'res_emerg_title'), body: t(lang, 'res_emerg_body'), action: { label: t(lang, 'res_emerg_btn'), href: 'tel:112' } },
    { icon: LifeBuoy, title: t(lang, 'res_women_title'), body: t(lang, 'res_women_body'), action: { label: t(lang, 'res_women_btn'), href: 'tel:181' } },
    { icon: Users, title: t(lang, 'res_ngo_title'), body: t(lang, 'res_ngo_body'), action: null },
    { icon: Scale, title: t(lang, 'res_legal_title'), body: t(lang, 'res_legal_body'), action: null },
    { icon: HeartHandshake, title: t(lang, 'res_counsel_title'), body: t(lang, 'res_counsel_body'), action: null },
  ];

  useEffect(() => {
    api('/api/resources').then(setServer).catch(() => setServer([]));
  }, []);

  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>{t(lang, 'res_title')}</h2>
      <p className="card-sub">{t(lang, 'res_sub')}</p>
      <BentoGrid>
        {cards.map((c) => (
          <BentoCard key={c.title} span="span-4" label={c.title}>
            <c.icon size={24} color="var(--navy-800)" aria-hidden="true" />
            <h3 className="card-title" style={{ marginTop: 8 }}>{c.title}</h3>
            <p className="card-sub">{c.body}</p>
            {c.action && <a className="btn secondary" href={c.action.href}>{c.action.label}</a>}
          </BentoCard>
        ))}
        {server.length > 0 && (
          <BentoCard span="span-12" label={t(lang, 'res_directory')}>
            <Eyebrow>{t(lang, 'res_directory')}</Eyebrow>
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {server.map((r) => (
                <li key={r.name} style={{ marginBottom: 8 }}>
                  <strong>{r.name}</strong> <span className="card-sub">- {r.detail}</span>
                </li>
              ))}
            </ul>
          </BentoCard>
        )}
      </BentoGrid>
    </div>
  );
}
