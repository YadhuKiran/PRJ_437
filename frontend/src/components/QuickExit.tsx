import { useEffect, useRef } from 'react';
import { LogOut } from 'lucide-react';
import { t, useLang } from '../i18n';

/* Persistent safety control for the victim-facing side.
   Leaves this site immediately without any frightening language. */
export default function QuickExit() {
  const lang = useLang();
  const lastKeyRef = useRef<{ key: string; ts: number }>({ key: '', ts: 0 });

  function exit() {
    try {
      localStorage.clear();
      sessionStorage.clear();
    } catch {
      // ignore storage errors in restricted contexts
    }
    try {
      window.location.replace('https://www.google.com');
    } catch {
      window.location.href = 'https://www.google.com';
    }
  }

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.repeat) return;
      if (e.key !== 'Tab' && e.key !== 'CapsLock') {
        lastKeyRef.current = { key: '', ts: 0 };
        return;
      }
      const now = Date.now();
      if (lastKeyRef.current.key === e.key && now - lastKeyRef.current.ts <= 450) {
        e.preventDefault();
        lastKeyRef.current = { key: '', ts: 0 };
        exit();
        return;
      }
      lastKeyRef.current = { key: e.key, ts: now };
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <button
      className="quick-exit"
      onClick={exit}
      title={`${t(lang, 'quick_exit')} (Tab x2 / CapsLock x2)`}
      aria-label={`${t(lang, 'quick_exit')} - leave this site immediately (or press Tab or Caps Lock twice)`}
    >
      <LogOut size={16} aria-hidden="true" /> {t(lang, 'quick_exit')}
    </button>
  );
}
