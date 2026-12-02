import { useEffect, useMemo, useState } from 'react';
import { PhoneCall, HeartHandshake, Scale, Users, LifeBuoy } from 'lucide-react';
import { publicApi } from '../api';
import { BentoGrid, BentoCard, Eyebrow, ErrorCard, SkeletonGrid } from '../components/ui';
import { SUPPORT, SUPPORT_REGION } from '../config/support';
import type { SupportResource } from '../types';

type ResourceCategory = 'all' | 'emergency' | 'helpline' | 'ngo' | 'legal' | 'counselling';
type ResourceAction = { label: string; href: string };
type ResourceCard = {
  icon: typeof PhoneCall;
  category: Exclude<ResourceCategory, 'all'>;
  title: string;
  body: string;
  actions: ResourceAction[];
  details: string[];
  note: string;
};

const BASE_CARDS: ResourceCard[] = [
  {
    icon: PhoneCall,
    category: 'emergency',
    title: SUPPORT.emergency.heading || 'Emergency Help',
    body: SUPPORT.emergency.body,
    actions: SUPPORT.emergency.action
      ? [{ label: SUPPORT.emergency.action.label, href: `tel:${SUPPORT.emergency.action.tel}` }]
      : [],
    details: [
      'If it is safe to call, explain what immediate help is needed and where you are.',
      'Follow the instructions given by the local emergency-services operator.',
    ],
    note: 'SafeReport does not contact emergency services for you. Use your local emergency number directly.',
  },
  {
    icon: LifeBuoy,
    category: 'helpline',
    title: SUPPORT.helpline.heading,
    body: SUPPORT.helpline.body,
    actions: SUPPORT.helpline.action
      ? [{ label: SUPPORT.helpline.action.label, href: `tel:${SUPPORT.helpline.action.tel}` }]
      : [],
    details: [
      'Ask what confidential support is available and whether there are limits to confidentiality.',
      'You can ask about safe ways and times for them to contact you before sharing contact details.',
    ],
    note: 'No region-specific helpline is configured here, so no number is shown.',
  },
  {
    icon: Users,
    category: 'ngo',
    title: 'NGO Support',
    body: 'Local shelters and advocacy groups can help with safety planning and housing.',
    actions: [],
    details: [
      'Ask what safety-planning and housing support they offer in your area.',
      'Check eligibility, availability, possible costs, and any confidentiality limits.',
      'You can ask whether they can discuss options without requiring you to make a report.',
    ],
    note: 'Services vary by location and organization; no local provider is configured in this directory.',
  },
  {
    icon: Scale,
    category: 'legal',
    title: 'Legal Support',
    body: 'Free legal aid clinics can explain protection orders and your rights.',
    actions: [],
    details: [
      'Ask whether the clinic serves your location and whether an appointment is needed.',
      'Ask about fees, confidentiality, interpreters or accessibility, and what information to bring.',
      'A qualified local legal professional can explain how the law applies to your circumstances.',
    ],
    note: 'This page provides general signposting, not legal advice; no local clinic is configured here.',
  },
  {
    icon: HeartHandshake,
    category: 'counselling',
    title: 'Counselling',
    body: 'Trauma-informed counsellors provide confidential emotional support.',
    actions: [],
    details: [
      'Ask about their experience supporting people affected by abuse or trauma.',
      'Check availability, cost, format, language or accessibility options, and confidentiality limits.',
      'You can ask about an initial conversation before deciding whether to continue.',
    ],
    note: 'No local counselling provider is configured in this directory.',
  },
];

const INDIA_SUPPORT: Partial<Record<Exclude<ResourceCategory, 'all'>, Partial<ResourceCard>>> = {
  emergency: {
    title: 'Emergency help in India',
    body: 'Dial 112 for India’s national emergency response service.',
    actions: [
      { label: 'Call 112', href: 'tel:112' },
      { label: 'Visit 112 India', href: 'https://112.gov.in/' },
    ],
    note: 'Use this number in India for immediate emergency assistance. SafeReport does not contact emergency services for you.',
  },
  helpline: {
    title: 'Women’s support helplines in India',
    body: 'Call 181 for the Women Helpline (availability may vary by State/UT). The NCW helpline is also listed by the Government of India.',
    actions: [
      { label: 'Call Women Helpline 181', href: 'tel:181' },
      { label: 'Call NCW 14490', href: 'tel:14490' },
      { label: 'Mission Shakti contact details', href: 'https://missionshakti.wcd.gov.in/contact' },
      { label: 'NCW Women Helpline information', href: 'https://ncw.gov.in/ncw-cells/ncw-women-helpline/' },
    ],
    details: [
      'Ask what confidential support is available and whether there are limits to confidentiality.',
      'You can ask about safe ways and times for them to contact you before sharing contact details.',
    ],
    note: 'Women Helpline availability can vary by State/UT. NCW describes its helpline as support for women and girls in distress.',
  },
  ngo: {
    title: 'NGO support in India',
    body: 'Shakti Shalini provides survivor support for gender-based violence across India, including referral, counselling, shelter, and legal support.',
    actions: [
      { label: 'Call Shakti Shalini 011-24373737', href: 'tel:+911124373737' },
      { label: 'WhatsApp Shakti Shalini 7838957810', href: 'https://wa.me/917838957810' },
      { label: 'Visit Shakti Shalini', href: 'https://shaktishalini.org/' },
      { label: 'Shakti Shalini helpline information', href: 'https://shaktishalini.org/helpline/' },
    ],
    details: [
      'Shakti Shalini states that its survivor-support helpline operates 24×7 and supports people across India.',
      'Ask about safe ways to communicate and whether it is safe to leave a message before sharing contact details.',
    ],
    note: 'Contact details and availability were checked against Shakti Shalini’s own website. Confirm current options with the organization.',
  },
  legal: {
    title: 'Free legal aid in India',
    body: 'NALSA provides free legal services, advice, and assistance through legal services authorities.',
    actions: [
      { label: 'Call NALSA 15100', href: 'tel:15100' },
      { label: 'Visit NALSA legal aid information', href: 'https://nalsa.gov.in/promoting-inclusive-legal-system/' },
    ],
    details: [
      'NALSA lists women and children among groups eligible for free legal services.',
      'Ask to be connected with the relevant State or District Legal Services Authority.',
      'A qualified local legal professional can explain how the law applies to your circumstances.',
    ],
    note: 'This is general signposting, not legal advice. Check eligibility and local service arrangements with NALSA.',
  },
  counselling: {
    title: 'Counselling support in India',
    body: 'Tele-MANAS is the Government of India’s national mental-health support service.',
    actions: [
      { label: 'Call Tele-MANAS 14416', href: 'tel:14416' },
      { label: 'Call 1-800-891-4416', href: 'tel:18008914416' },
      { label: 'Visit Tele-MANAS', href: 'https://telemanas.mohfw.gov.in/' },
    ],
    details: [
      'The official Tele-MANAS website lists both phone numbers for contacting a counsellor.',
      'The service states that it is free, confidential, and does not require registration or a referral.',
    ],
    note: 'Tele-MANAS provides mental-health support; it is not a substitute for emergency services.',
  },
};

const CARDS: ResourceCard[] = BASE_CARDS.map((card) => (
  SUPPORT_REGION === 'in'
    ? { ...card, ...INDIA_SUPPORT[card.category] }
    : card
));

const FILTERS: { id: ResourceCategory; label: string }[] = [
  { id: 'all', label: 'All support' },
  { id: 'emergency', label: 'Emergency' },
  { id: 'helpline', label: 'Helpline' },
  { id: 'ngo', label: 'NGO support' },
  { id: 'legal', label: 'Legal support' },
  { id: 'counselling', label: 'Counselling' },
];

export default function Resources() {
  const [server, setServer] = useState<SupportResource[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [category, setCategory] = useState<ResourceCategory>('all');
  const [query, setQuery] = useState('');
  const [selectedResource, setSelectedResource] = useState<ResourceCard | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    publicApi<SupportResource[]>('/api/resources')
      .then((r) => { if (alive) setServer(Array.isArray(r) ? r : []); })
      .catch((e: unknown) => {
        if (!alive) return;
        // A failure must never make the support directory look empty.
        setError(e instanceof Error ? e.message : 'The support directory could not be loaded.');
      })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [reloadKey]);

  const normalizedQuery = query.trim().toLocaleLowerCase();
  const cards = useMemo(() => CARDS.filter((card) => {
    const matchesCategory = category === 'all' || card.category === category;
    const matchesQuery = !normalizedQuery
      || `${card.title} ${card.body} ${card.actions.map((action) => action.label).join(' ')}`.toLocaleLowerCase().includes(normalizedQuery);
    return matchesCategory && matchesQuery;
  }), [category, normalizedQuery]);
  const directoryEntries = useMemo(() => (
    category === 'all'
      ? server.filter((resource) => !normalizedQuery
        || `${resource.name} ${resource.detail}`.toLocaleLowerCase().includes(normalizedQuery))
      : []
  ), [category, normalizedQuery, server]);

  return (
    <div className="fade-in">
      <h1 className="page-title">Support resources</h1>
      <p className="card-sub">Trusted places to turn — no report required.</p>
      <section className="resource-finder" aria-label="Find support resources">
        <label className="resource-search-label" htmlFor="resource-search">Search support options</label>
        <input
          id="resource-search"
          className="resource-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Try legal, confidential, housing…"
        />
        <div className="resource-filters" role="group" aria-label="Filter by support type">
          {FILTERS.map((filter) => (
            <button
              key={filter.id}
              type="button"
              className="resource-filter"
              aria-pressed={category === filter.id}
              onClick={() => setCategory(filter.id)}
            >
              {filter.label}
            </button>
          ))}
        </div>
        <p className="resource-result-count" role="status" aria-live="polite">
          {cards.length + directoryEntries.length} support {cards.length + directoryEntries.length === 1 ? 'option' : 'options'}
        </p>
      </section>
      <BentoGrid>
        {cards.map((c) => (
          <BentoCard
            key={c.title}
            span="span-4"
            label={`Show details for ${c.title}`}
            className="resource-card"
            clickable
            pressed={selectedResource?.category === c.category}
            onClick={() => setSelectedResource((selected) => selected?.category === c.category ? null : c)}
          >
            <span className="resource-icon">
              <c.icon size={22} aria-hidden="true" />
            </span>
            <h2 className="card-title" style={{ marginTop: 8 }}>{c.title}</h2>
            <p className="card-sub">{c.body}</p>
            <span className="resource-card-prompt">
              {selectedResource?.category === c.category ? 'Hide details' : 'View support details'}
            </span>
          </BentoCard>
        ))}
        {selectedResource && cards.some((card) => card.category === selectedResource.category) && (
          <BentoCard span="span-12" className="resource-detail" label={`${selectedResource.title} details`}>
            <Eyebrow>Selected support option</Eyebrow>
            <h2 className="card-title">{selectedResource.title}</h2>
            <p className="card-sub">{selectedResource.body}</p>
            <h3 className="resource-detail-heading">Helpful things to know</h3>
            <ul className="resource-detail-list">
              {selectedResource.details.map((detail) => <li key={detail}>{detail}</li>)}
            </ul>
            <p className="resource-contact-note">{selectedResource.note}</p>
            {selectedResource.actions.length > 0 && (
              <div className="resource-detail-actions">
                {selectedResource.actions.map((action) => {
                  const external = action.href.startsWith('https://');
                  return (
                    <a
                      key={action.href}
                      className="btn secondary"
                      href={action.href}
                      target={external ? '_blank' : undefined}
                      rel={external ? 'noopener noreferrer' : undefined}
                    >
                      {action.label}
                    </a>
                  );
                })}
              </div>
            )}
          </BentoCard>
        )}
        {loading && (
          <BentoCard span="span-12">
            <SkeletonGrid spans={['span-12']} />
          </BentoCard>
        )}
        {!loading && error && (
          <BentoCard span="span-12">
            <ErrorCard
              title="Support directory unavailable"
              body={`${error} The support cards above are static and always usable.`}
              onRetry={() => setReloadKey((k) => k + 1)}
            />
          </BentoCard>
        )}
        {!loading && !error && directoryEntries.length > 0 && (
          <BentoCard span="span-12" label="More from our support directory">
            <Eyebrow>More from our support directory</Eyebrow>
            <ul className="plain-list">
              {directoryEntries.map((r) => (
                <li key={r.name} style={{ marginBottom: 8 }}>
                  <strong>{r.name}</strong> <span className="card-sub">— {r.detail}</span>
                </li>
              ))}
            </ul>
          </BentoCard>
        )}
        {!loading && !error && cards.length === 0 && directoryEntries.length === 0 && (
          <BentoCard span="span-12">
            <p className="card-sub">
              No support options match that search. Try another term or choose “All support”.
            </p>
            <button className="btn ghost" onClick={() => { setQuery(''); setCategory('all'); }}>
              Clear filters
            </button>
          </BentoCard>
        )}
      </BentoGrid>
    </div>
  );
}
