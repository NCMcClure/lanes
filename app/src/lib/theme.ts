export type Theme = 'light' | 'dark';

export const THEME_STORAGE_KEY = 'nm.theme';
const SYSTEM_DARK_QUERY = '(prefers-color-scheme: dark)';

export function parsePref(raw: unknown): Theme | null {
  return raw === 'light' || raw === 'dark' ? raw : null;
}

export function resolveTheme(pref: Theme | null, systemDark: boolean): Theme {
  return pref ?? (systemDark ? 'dark' : 'light');
}

/** The preference to store after a toggle from `current`; null clears it. */
export function togglePref(current: Theme, systemDark: boolean): Theme | null {
  const next: Theme = current === 'dark' ? 'light' : 'dark';
  return next === resolveTheme(null, systemDark) ? null : next;
}

/**
 * Runs inline in <head> so the first paint is already in the right theme.
 * It cannot import, so it repeats resolveTheme in a line; theme.test.ts holds
 * the two to the same behaviour.
 */
export const THEME_INIT_SCRIPT = `(function(){var p=null;try{p=localStorage.getItem('${THEME_STORAGE_KEY}')}catch(e){}var d=p==='dark'||(p!=='light'&&matchMedia('${SYSTEM_DARK_QUERY}').matches);document.documentElement.classList.toggle('dark',d)})();`;

/* --- the browser side ------------------------------------------------------ */

export function systemPrefersDark(): boolean {
  return window.matchMedia(SYSTEM_DARK_QUERY).matches;
}

export function readPref(): Theme | null {
  try {
    return parsePref(window.localStorage.getItem(THEME_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function writePref(pref: Theme | null): void {
  try {
    if (pref) window.localStorage.setItem(THEME_STORAGE_KEY, pref);
    else window.localStorage.removeItem(THEME_STORAGE_KEY);
  } catch {
    // Storage is blocked: the choice lasts for this page view only.
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle('dark', theme === 'dark');
}

/** Calls back when the system theme changes; returns the unsubscribe. */
export function onSystemThemeChange(callback: () => void): () => void {
  const query = window.matchMedia(SYSTEM_DARK_QUERY);
  query.addEventListener('change', callback);
  return () => query.removeEventListener('change', callback);
}
