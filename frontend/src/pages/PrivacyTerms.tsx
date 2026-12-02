import { BentoGrid, BentoCard, Eyebrow } from '../components/ui';

export default function PrivacyTerms() {
  return (
    <div className="fade-in">
      <h2 style={{ fontSize: 'var(--fs-section)', color: 'var(--navy-900)' }}>Privacy Policy &amp; Terms</h2>
      <p className="card-sub">Plain-language summary of how your data is handled and protected.</p>
      <BentoGrid>
        <BentoCard span="span-6" label="Data protection">
          <Eyebrow>Privacy &amp; DPDP Act 2023</Eyebrow>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li>Reports are collected only for case review and survivor support.</li>
            <li>Incident narratives and contact details are encrypted at rest and never written to system or audit logs.</li>
            <li>You may submit anonymously and withdraw your report at any time using your Case ID and passphrase.</li>
            <li>Closed cases can be automatically purged after the configured retention window.</li>
          </ul>
        </BentoCard>
        <BentoCard span="span-6" label="Terms & safety">
          <Eyebrow>Terms &amp; Mandatory Reporting</Eyebrow>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li><strong>Not an emergency service:</strong> Call <strong>112</strong> or <strong>181</strong> if you are in immediate danger.</li>
            <li><strong>AI assistance:</strong> AI only extracts risk indicators to help staff prioritize; human staff make all decisions.</li>
            <li><strong>Minors:</strong> Incidents involving a minor may trigger mandatory-reporting duties under applicable local law (e.g., POCSO Act).</li>
          </ul>
        </BentoCard>
      </BentoGrid>
    </div>
  );
}
