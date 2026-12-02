import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';
import { t, useLang } from '../i18n';

export default function PrivacyTerms() {
  const lang = useLang();
  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>{t(lang, 'pt_title')}</h2>
      <p className="card-sub">{t(lang, 'pt_sub')}</p>
      <BentoGrid>
        <BentoCard span="span-6" label="Data protection">
          <Eyebrow>{t(lang, 'pt_dpdp_title')}</Eyebrow>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li>{t(lang, 'pt_dpdp_1')}</li>
            <li>{t(lang, 'pt_dpdp_2')}</li>
            <li>{t(lang, 'pt_dpdp_3')}</li>
            <li>{t(lang, 'pt_dpdp_4')}</li>
          </ul>
        </BentoCard>
        <BentoCard span="span-6" label="Terms & safety">
          <Eyebrow>{t(lang, 'pt_terms_title')}</Eyebrow>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li>{t(lang, 'pt_terms_1')}</li>
            <li>{t(lang, 'pt_terms_2')}</li>
            <li>{t(lang, 'pt_terms_3')}</li>
          </ul>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
