import React, {createContext, useContext, useEffect, useState} from 'react';
import english from './en.json';

const readLanguage = () => new URL(location.href).searchParams.get('lang') === 'zh' ? 'zh' : 'en';
const Locale = createContext('en');
const identity = value => value;
const inEnglish = value => english[value] ?? value;

export function LocaleProvider({children}) {
  const [lang, setLang] = useState(readLanguage);
  useEffect(() => {
    const sync = () => setLang(readLanguage());
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.title = 'SafeTraj-SQL · ' + (lang === 'en' ? 'Trajectory Review' : '轨迹审阅');
  }, [lang]);
  return <Locale.Provider value={lang}>{children}</Locale.Provider>;
}

export const useLanguage = () => useContext(Locale);
export const useText = () => useLanguage() === 'en' ? inEnglish : identity;

export function LanguageSwitch() {
  const lang = useLanguage();
  function select(next) {
    if (lang === next) return;
    const url = new URL(location.href);
    url.searchParams.set('lang', next);
    history.pushState(history.state, '', url);
    window.dispatchEvent(new Event('popstate'));
  }
  return <div className="switch-pair lang-select" role="group" aria-label={lang === 'en' ? 'Language' : '语言'}>
    {['en','zh'].map(code => <button key={code} type="button" data-testid={'lang-'+code}
      aria-pressed={lang === code} aria-label={code === 'en' ? 'English' : lang === 'en' ? 'Chinese' : '中文'}
      onClick={() => select(code)}>{code === 'en' ? 'EN' : lang === 'en' ? 'ZH' : '中文'}</button>)}
  </div>;
}

// Rule names are evidence. Keep their stored spelling stable across language switches.
export function zoneLabel(name, lang) {
  if (!name) return name;
  if (name === '经典限速区' || name === 'Classic Speed Zone') return lang === 'en' ? 'Classic Speed Zone' : '经典限速区';
  const match = /^(Keep-Out|Speed Zone|禁区|限速区) (\d+)$/.exec(name);
  if (!match) return name;
  const keep = ['Keep-Out','禁区'].includes(match[1]);
  return (lang === 'en' ? (keep ? 'Keep-Out' : 'Speed Zone') : (keep ? '禁区' : '限速区')) + ' ' + match[2];
}
