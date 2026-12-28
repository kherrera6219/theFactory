"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  DEFAULT_LOCALE,
  LOCALE_LABELS,
  SUPPORTED_LOCALES,
  detectPreferredLocale,
  getDirection,
  resolveSupportedLocale,
  t as translateMessage,
  type MessageKey,
  type MessageParams,
  type SupportedLocale,
} from "../lib/i18n";

export const LOCALE_STORAGE_KEY = "thefactory.locale";

export type LocaleContextValue = {
  locale: SupportedLocale;
  dir: "ltr" | "rtl";
  setLocale: (next: SupportedLocale) => void;
  t: (key: MessageKey, params?: MessageParams) => string;
};

const DEFAULT_CONTEXT: LocaleContextValue = {
  locale: DEFAULT_LOCALE,
  dir: "ltr",
  setLocale: () => {},
  t: (key, params) => translateMessage(key, params, DEFAULT_LOCALE),
};

export const LocaleContext = createContext<LocaleContextValue>(DEFAULT_CONTEXT);

function applyDocumentLocale(locale: SupportedLocale): void {
  if (typeof document === "undefined") {
    return;
  }
  document.documentElement.lang = locale;
  document.documentElement.dir = getDirection(locale);
}

export function LocaleProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<SupportedLocale>(DEFAULT_LOCALE);

  useEffect(() => {
    let stored: string | null = null;
    try {
      stored = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    } catch {
      stored = null;
    }
    const resolved = stored ? resolveSupportedLocale(stored) : detectPreferredLocale();
    setLocaleState(resolved);
    applyDocumentLocale(resolved);
  }, []);

  const setLocale = useCallback((next: SupportedLocale) => {
    const resolved = resolveSupportedLocale(next);
    setLocaleState(resolved);
    applyDocumentLocale(resolved);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, resolved);
    } catch {
      // Ignore storage errors (private browsing, quota, disabled storage).
    }
  }, []);

  const dir = getDirection(locale);

  const translate = useCallback(
    (key: MessageKey, params?: MessageParams) => translateMessage(key, params, locale),
    [locale],
  );

  const value = useMemo<LocaleContextValue>(
    () => ({
      locale,
      dir,
      setLocale,
      t: translate,
    }),
    [locale, dir, setLocale, translate],
  );

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale(): LocaleContextValue {
  return useContext(LocaleContext);
}

export function LocaleSwitcher() {
  const { locale, setLocale, t } = useLocale();

  return (
    <select
      aria-label={t("locale.label")}
      title={locale !== "en" ? t("locale.betaHint") : undefined}
      data-testid="locale-switcher"
      className="locale-switcher"
      value={locale}
      onChange={(event) => {
        setLocale(resolveSupportedLocale(event.target.value));
      }}
    >
      {SUPPORTED_LOCALES.map((code) => (
        <option key={code} value={code} lang={code}>
          {code === "en" ? LOCALE_LABELS[code] : `${LOCALE_LABELS[code]} (Beta)`}
        </option>
      ))}
    </select>
  );
}
