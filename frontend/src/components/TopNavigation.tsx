import { useEffect, useRef, useState } from 'react';
import { ShieldCheck, Bell, Menu, X, LogOut, Sun, Moon } from 'lucide-react';
import type { PublicView, StaffView } from '../types';
import { LANG_LABELS, t, type Lang } from '../i18n';

type View = PublicView | StaffView;

export interface NotificationItem {
  id: number;
  case_id: string;
  reason: string;
  level: 'overdue' | 'soon' | 'ok';
  meta?: string;
}

export default function TopNavigation({
  mode, view, goPublic, goStaff, logged, urgentCount, onLogout, lang, setLang, onDisguise, theme = 'light', onToggleTheme, notifications = [], onOpenCase,
}: {
  mode: 'public' | 'staff';
  view: View;
  goPublic: (v: PublicView) => void;
  goStaff: (v: StaffView) => void;
  logged: boolean;
  urgentCount: number;
  onLogout: () => void;
  lang: Lang;
  setLang: (l: Lang) => void;
  onDisguise: () => void;
  theme?: 'light' | 'dark';
  onToggleTheme?: () => void;
  notifications?: NotificationItem[];
  onOpenCase?: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const notifRef = useRef<HTMLDivElement | null>(null);
  const username = localStorage.getItem('username') || '';
  const role = (localStorage.getItem('role') || '').replace('_', ' ');

  useEffect(() => {
    if (!notifOpen) return;
    function onDocClick(e: MouseEvent) {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
      }
    }
    function onEsc(e: KeyboardEvent) {
      if (e.key === 'Escape') setNotifOpen(false);
    }
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onEsc);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onEsc);
    };
  }, [notifOpen]);

  function nav(v: View) {
    setOpen(false);
    if (mode === 'public') goPublic(v as PublicView);
    else goStaff(v as StaffView);
  }

  const isAdmin = localStorage.getItem('role') === 'admin';
  const staffLinks: StaffView[] = isAdmin
    ? ['dashboard', 'cases', 'team', 'insights', 'evaluation', 'inspector', 'audit', 'security', 'resources']
    : ['dashboard', 'cases', 'audit', 'security', 'resources'];
  const labels: Record<View, string> = {
    home: t(lang, 'home'), report: t(lang, 'report'), track: t(lang, 'track'),
    resources: t(lang, 'resources'), privacy: t(lang, 'privacy_terms'),
    dashboard: 'Dashboard', cases: 'Triage queue', team: 'Team', insights: 'Insights',
    evaluation: 'Evaluation', inspector: 'Data inspector', audit: 'Audit logs', security: 'Security & AI',
  };

  return (
    <header className="topbar">
      <a className="skip-link" href="#main">Skip to content</a>
      <div className="topbar-inner">
        <button className="brand" onClick={() => nav(mode === 'public' ? 'home' : 'dashboard')} aria-label="SafeReport home">
          <span className="brand-mark"><ShieldCheck size={20} aria-hidden="true" /></span>
          SafeReport
        </button>

        {mode === 'public' ? (
          <nav className={`nav-links ${open ? 'open' : ''}`} aria-label="Primary">
            {(['home', 'report', 'track', 'resources'] as PublicView[]).map((v) => (
              <button key={v} onClick={() => nav(v)} aria-current={view === v ? 'page' : undefined}>
                {labels[v]}
              </button>
            ))}
          </nav>
        ) : logged ? (
          <nav className={`nav-links ${open ? 'open' : ''}`} aria-label="Staff">
            {staffLinks.map((v) => (
              <button key={v} onClick={() => nav(v)} aria-current={view === v ? 'page' : undefined}>
                {labels[v]}
              </button>
            ))}
          </nav>
        ) : <span />}

        <div className="topbar-right">
          {onToggleTheme && (
            <button
              className="btn ghost"
              style={{ padding: '6px 10px', fontSize: 13 }}
              onClick={onToggleTheme}
              aria-label={theme === 'dark' ? t(lang, 'theme_light') : t(lang, 'theme_dark')}
              title={theme === 'dark' ? t(lang, 'theme_light') : t(lang, 'theme_dark')}
            >
              {theme === 'dark' ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
              <span>{theme === 'dark' ? t(lang, 'theme_light') : t(lang, 'theme_dark')}</span>
            </button>
          )}
          {mode === 'public' && (
            <>
              <select
                aria-label="Language"
                value={lang}
                onChange={(e) => setLang(e.target.value as Lang)}
                style={{ padding: '6px 8px', borderRadius: 8, border: '1px solid var(--line)', fontSize: 13 }}
              >
                {(Object.keys(LANG_LABELS) as Lang[]).map((code) => (
                  <option key={code} value={code}>{LANG_LABELS[code]}</option>
                ))}
              </select>
              <button className="btn ghost" style={{ padding: '6px 10px', fontSize: 13 }} onClick={onDisguise}>
                {t(lang, 'disguise')}
              </button>
            </>
          )}
          {mode === 'staff' && logged && (
            <div ref={notifRef} style={{ position: 'relative' }}>
              <button
                className="notif"
                aria-label={`${urgentCount} high-risk or urgent notifications`}
                aria-expanded={notifOpen}
                onClick={() => setNotifOpen((v) => !v)}
                title="Case notifications"
              >
                <Bell size={17} aria-hidden="true" />
                {urgentCount > 0 && <span className="notif-badge">{urgentCount}</span>}
              </button>
              {notifOpen && (
                <div
                  role="dialog"
                  aria-label="Notifications"
                  style={{
                    position: 'absolute',
                    right: 0,
                    top: 44,
                    width: 330,
                    maxWidth: '90vw',
                    maxHeight: 400,
                    overflowY: 'auto',
                    background: 'var(--card)',
                    border: '1px solid var(--line)',
                    borderRadius: 'var(--r-card)',
                    boxShadow: 'var(--shadow-hover)',
                    padding: 12,
                    zIndex: 80,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, paddingBottom: 6, borderBottom: '1px solid var(--line)' }}>
                    <strong style={{ fontSize: 13.5, color: 'var(--heading)' }}>
                      Notifications ({notifications.length})
                    </strong>
                    <button
                      type="button"
                      className="btn ghost"
                      style={{ padding: '3px 8px', fontSize: 12 }}
                      onClick={() => { setNotifOpen(false); nav('cases'); }}
                    >
                      Triage queue
                    </button>
                  </div>
                  {notifications.length === 0 ? (
                    <p className="card-sub" style={{ margin: '8px 0', fontSize: 13 }}>
                      All caught up - no urgent case alerts right now.
                    </p>
                  ) : (
                    <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 6 }}>
                      {notifications.slice(0, 12).map((n) => (
                        <li key={n.id}>
                          <button
                            type="button"
                            onClick={() => {
                              setNotifOpen(false);
                              if (onOpenCase) onOpenCase(n.id);
                              else nav('cases');
                            }}
                            style={{
                              width: '100%',
                              textAlign: 'left',
                              padding: '8px 10px',
                              borderRadius: 'var(--r-inner)',
                              border: '1px solid var(--line)',
                              background: 'var(--card-warm)',
                              cursor: 'pointer',
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'center',
                              gap: 8,
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 700, fontSize: 13, color: 'var(--heading)' }}>{n.case_id}</div>
                              {n.meta && <div className="meta" style={{ fontSize: 11.5 }}>{n.meta}</div>}
                            </div>
                            <span className={`sla-chip ${n.level}`}>{n.reason}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}
          {mode === 'staff' && logged && (
            <span className="profile-chip" title={role}>
              <span className="profile-dot" aria-hidden="true">{username.slice(0, 1).toUpperCase()}</span>
              <span className="uname">{username} · {role}</span>
              <button className="btn ghost" style={{ padding: '6px 10px' }} onClick={onLogout} aria-label="Log out">
                <LogOut size={15} aria-hidden="true" />
              </button>
            </span>
          )}
          <button
            className="btn ghost menu-btn" style={{ padding: '8px 10px' }}
            onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Toggle menu"
          >
            {open ? <X size={18} aria-hidden="true" /> : <Menu size={18} aria-hidden="true" />}
          </button>
        </div>
      </div>
    </header>
  );
}
