import { useEffect, useState } from 'react';
import TopNavigation, { type NotificationItem } from './components/TopNavigation';
import { api } from './api';
import QuickExit from './components/QuickExit';
import Landing from './pages/Landing';
import ReportWizard from './pages/ReportWizard';
import TrackReport from './pages/TrackReport';
import Resources from './pages/Resources';
import PrivacyTerms from './pages/PrivacyTerms';
import DisguiseLanding from './pages/DisguiseLanding';
import StaffLogin from './pages/StaffLogin';
import Dashboard from './pages/Dashboard';
import Cases from './pages/Cases';
import CaseDetails from './pages/CaseDetails';
import AuditLog from './pages/AuditLog';
import Security from './pages/Security';
import TeamWorkload from './pages/TeamWorkload';
import Insights from './pages/Insights';
import Evaluation from './pages/Evaluation';
import DataInspector from './pages/DataInspector';
import { BentoGrid, BentoCard } from './components/ui';
import type { PublicView, ReportItem, StaffView } from './types';
import { LangContext, t, type Lang } from './i18n';

export default function App() {
  const [mode, setMode] = useState<'public' | 'staff'>('public');
  const [publicView, setPublicView] = useState<PublicView>('home');
  const [staffView, setStaffView] = useState<StaffView>('dashboard');
  const [submittedCase, setSubmittedCase] = useState('');
  const [submittedPassphrase, setSubmittedPassphrase] = useState('');
  const [openId, setOpenId] = useState<number | null>(null);
  const [queueTab, setQueueTab] = useState<'unassigned' | 'me' | 'needs_review' | 'overdue' | 'all'>('all');
  const [logged, setLogged] = useState(!!localStorage.getItem('token'));
  const [urgent, setUrgent] = useState(0);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [lang, setLang] = useState<Lang>('en');
  const [theme, setTheme] = useState<'light' | 'dark'>(
    () => (localStorage.getItem('theme') === 'dark' ? 'dark' : 'light'),
  );
  const [disguised, setDisguised] = useState(
    () => typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('disguise') === '1',
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('theme', theme);
  }, [theme]);

  function toggleTheme() {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }

  useEffect(() => {
    const onExpired = () => {
      setLogged(false);
      setOpenId(null);
      setMode('staff');
    };
    window.addEventListener('safereport:auth-expired', onExpired);
    return () => window.removeEventListener('safereport:auth-expired', onExpired);
  }, []);

  useEffect(() => {
    if (mode !== 'staff' || !logged) return;
    let alive = true;
    api('/api/reports?sort=priority&page=1&page_size=50')
      .then((r) => {
        if (!alive) return;
        const rows: ReportItem[] = Array.isArray(r) ? r : (r.items || []);
        const alerts: NotificationItem[] = [];
        for (const item of rows) {
          if (item.status === 'closed') continue;
          const band = item.final_level || item.risk_level;
          if (item.message_attention) {
            alerts.push({ id: item.id, case_id: item.case_id, reason: 'Urgent message', level: 'overdue', meta: item.location || 'Reporter message' });
          } else if (item.is_overdue) {
            alerts.push({ id: item.id, case_id: item.case_id, reason: 'Overdue SLA', level: 'overdue', meta: item.assigned_to || 'Unassigned' });
          } else if (item.needs_review) {
            alerts.push({ id: item.id, case_id: item.case_id, reason: 'Needs review', level: 'soon', meta: band ? `${band} risk` : 'Pending review' });
          } else if (band === 'HIGH') {
            alerts.push({ id: item.id, case_id: item.case_id, reason: 'HIGH risk', level: 'overdue', meta: item.assigned_to || 'Unassigned' });
          }
        }
        setNotifications(alerts);
        setUrgent(alerts.length);
      })
      .catch(() => {
        // ignore transient errors in background notification refresh
      });
    return () => { alive = false; };
  }, [mode, logged, staffView, openId]);

  function goPublic(v: PublicView) {
    setMode('public');
    setPublicView(v);
    window.scrollTo({ top: 0 });
  }
  function goStaff(v: StaffView) {
    setMode('staff');
    setStaffView(v);
    setOpenId(null);
    window.scrollTo({ top: 0 });
  }
  function logout() {
    localStorage.clear();
    sessionStorage.clear();
    setLogged(false);
    setOpenId(null);
    setMode('public');
    setPublicView('home');
  }

  if (disguised) {
    return <DisguiseLanding onExitDisguise={() => setDisguised(false)} />;
  }

  return (
    <LangContext.Provider value={lang}>
      <TopNavigation
        mode={mode}
        view={mode === 'public' ? publicView : openId != null ? 'cases' : staffView}
        goPublic={goPublic}
        goStaff={goStaff}
        logged={logged}
        urgentCount={urgent}
        onLogout={logout}
        lang={lang}
        setLang={setLang}
        onDisguise={() => setDisguised(true)}
        theme={theme}
        onToggleTheme={toggleTheme}
        notifications={notifications}
        onOpenCase={(id) => { setMode('staff'); setOpenId(id); }}
      />

      {/* Staff entry point - visible from the public side without exposing the workspace */}
      {mode === 'public' && (
        <div style={{ maxWidth: 'var(--max)', margin: '0 auto', padding: '12px 20px 0', textAlign: 'right' }}>
          <button className="btn ghost" style={{ padding: '7px 14px', fontSize: 14 }} onClick={() => setMode('staff')}>
            {t(lang, 'staff_sign_in')}
          </button>
        </div>
      )}

      <main id="main" className="page">
        {mode === 'public' && (
          <div
            role="note"
            style={{
              background: 'var(--card-warm)',
              border: '1px solid var(--line)',
              borderRadius: 'var(--r-inner)',
              padding: '10px 14px',
              marginBottom: 16,
              fontSize: 14,
              color: 'var(--navy-900)',
            }}
          >
            <strong>{t(lang, 'not_emergency')}</strong> {t(lang, 'emergency_detail')}
          </div>
        )}
        {mode === 'public' && (
          <div key={publicView} className="fade-in">
            {publicView === 'home' && <Landing go={goPublic} />}
            {publicView === 'report' && (
              submittedCase ? (
                <BentoGrid>
                  <BentoCard span="span-12" label="Report submitted">
                    <h2>{t(lang, 'report_submitted_title')}</h2>
                    <p><strong>{t(lang, 'your_case_id')} {submittedCase}</strong></p>
                    {submittedPassphrase && (
                      <p><strong>{t(lang, 'your_passphrase')} {submittedPassphrase}</strong> - {t(lang, 'passphrase_note')}</p>
                    )}
                    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                      <button className="btn" onClick={() => goPublic('track')}>{t(lang, 'track_my_report')}</button>
                      <button className="btn secondary" onClick={() => { setSubmittedCase(''); setSubmittedPassphrase(''); }}>{t(lang, 'submit_another')}</button>
                    </div>
                  </BentoCard>
                </BentoGrid>
              ) : (
                <ReportWizard onDone={(c, pp) => { setSubmittedCase(c); setSubmittedPassphrase(pp || ''); window.scrollTo({ top: 0 }); }} />
              )
            )}
            {publicView === 'track' && <TrackReport initialCaseId={submittedCase} initialPassphrase={submittedPassphrase} />}
            {publicView === 'resources' && <Resources />}
            {publicView === 'privacy' && <PrivacyTerms />}
          </div>
        )}

        {mode === 'staff' && !logged && (
          <div style={{ marginTop: 24 }}>
            <StaffLogin onLogin={() => { setLogged(true); setStaffView('dashboard'); }} />
            <p className="meta" style={{ textAlign: 'center', marginTop: 12 }}>
              <button className="btn ghost" onClick={() => setMode('public')}>← {t(lang, 'back_to_public')}</button>
            </p>
          </div>
        )}

        {mode === 'staff' && logged && openId != null && (
          <div style={{ marginTop: 16 }}><CaseDetails id={openId} onBack={() => setOpenId(null)} /></div>
        )}

        {mode === 'staff' && logged && openId == null && (
          <div key={staffView} className="fade-in" style={{ marginTop: 16 }}>
            {staffView === 'dashboard' && (
              <Dashboard
                onOpen={setOpenId}
                onOpenQueue={(tab) => { setQueueTab(tab); setStaffView('cases'); }}
                onViewAudit={() => setStaffView('audit')}
                onUrgent={setUrgent}
              />
            )}
            {staffView === 'cases' && <Cases onOpen={setOpenId} initialTab={queueTab} />}
            {staffView === 'team' && <TeamWorkload />}
            {staffView === 'insights' && (
              <Insights onOpenQueue={(tab) => { setQueueTab(tab); setStaffView('cases'); }} />
            )}
            {staffView === 'evaluation' && <Evaluation />}
            {staffView === 'inspector' && <DataInspector />}
            {staffView === 'audit' && <AuditLog />}
            {staffView === 'security' && <Security onOpenTeam={() => setStaffView('team')} />}
            {staffView === 'resources' && <Resources />}
          </div>
        )}

        <footer className="foot" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <span>SafeReport · Secure reporting &amp; AI-assisted prioritization · All staff access is audit-logged</span>
          <button className="btn ghost" style={{ padding: '4px 8px', fontSize: 13 }} onClick={() => goPublic('privacy')}>
            {t(lang, 'privacy_terms')}
          </button>
        </footer>
      </main>

      {mode === 'public' && <QuickExit />}
    </LangContext.Provider>
  );
}
