/**
 * Locale detection, RTL directionality, pseudo-localization, and `Intl.*` formatters.
 */

export const SUPPORTED_LOCALES = ["en", "es", "fr", "ar"] as const;
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number];
export const DEFAULT_LOCALE: SupportedLocale = "en";

export const LOCALE_LABELS: Record<SupportedLocale, string> = {
  en: "English",
  es: "Español",
  fr: "Français",
  ar: "العربية",
};

export type MessageParams = Record<string, string | number>;

const RTL_LANG_CODES = new Set(["ar", "he", "fa", "ur"]);

function normalizeLocaleTag(locale: string | undefined): string {
  return (locale ?? "").trim().replace(/_/g, "-").toLowerCase();
}

function matchSupportedLocale(locale: string | undefined): SupportedLocale | null {
  const normalized = normalizeLocaleTag(locale);
  if (!normalized) {
    return null;
  }
  const exact = SUPPORTED_LOCALES.find((candidate) => candidate === normalized);
  if (exact) {
    return exact;
  }
  const base = normalized.split("-")[0];
  return SUPPORTED_LOCALES.find((candidate) => candidate === base) ?? null;
}

export function resolveSupportedLocale(locale?: string): SupportedLocale {
  return matchSupportedLocale(locale) ?? DEFAULT_LOCALE;
}

export function detectPreferredLocale(candidates?: readonly string[]): SupportedLocale {
  const list =
    candidates ??
    (typeof globalThis.navigator !== "undefined"
      ? globalThis.navigator.languages && globalThis.navigator.languages.length > 0
        ? globalThis.navigator.languages
        : globalThis.navigator.language
          ? [globalThis.navigator.language]
          : []
      : []);

  for (const candidate of list) {
    const match = matchSupportedLocale(candidate);
    if (match) {
      return match;
    }
  }
  return DEFAULT_LOCALE;
}

export function isRtlLocale(locale: string): boolean {
  const normalized = normalizeLocaleTag(locale);
  const base = normalized.split("-")[0];
  return RTL_LANG_CODES.has(base);
}

export function getDirection(locale: string): "ltr" | "rtl" {
  return isRtlLocale(locale) ? "rtl" : "ltr";
}

const PSEUDO_CHAR_MAP: Record<string, string> = {
  a: "àà",
  b: "ƀ",
  c: "ç",
  d: "ð",
  e: "ëë",
  f: "ƒ",
  g: "ğ",
  h: "ĥ",
  i: "ïï",
  j: "ĵ",
  k: "ķ",
  l: "ĺ",
  m: "ɱ",
  n: "ñ",
  o: "ôô",
  p: "ƥ",
  q: "ǫ",
  r: "ř",
  s: "š",
  t: "ţ",
  u: "üü",
  v: "ṽ",
  w: "ŵ",
  x: "ẋ",
  y: "ŷ",
  z: "ž",
  A: "ÀÀ",
  B: "Ɓ",
  C: "Ç",
  D: "Ð",
  E: "ËË",
  F: "Ƒ",
  G: "Ğ",
  H: "Ĥ",
  I: "ÏÏ",
  J: "Ĵ",
  K: "Ķ",
  L: "Ĺ",
  M: "Ṁ",
  N: "Ñ",
  O: "ÔÔ",
  P: "Ƥ",
  Q: "Ǫ",
  R: "Ř",
  S: "Š",
  T: "Ţ",
  U: "ÜÜ",
  V: "Ṽ",
  W: "Ŵ",
  X: "Ẋ",
  Y: "Ŷ",
  Z: "Ž",
};

/**
 * Deterministic pseudo-localization transformer for UI truncation checks.
 * Preserves `{placeholder}` interpolation tokens verbatim and wraps output in `[...]`.
 */
export function toPseudoLocale(text: string): string {
  const parts = text.split(/(\{[a-zA-Z0-9_]+\})/g);
  const transformed = parts
    .map((part) => {
      if (/^\{[a-zA-Z0-9_]+\}$/.test(part)) {
        return part;
      }
      let out = "";
      for (const ch of part) {
        out += PSEUDO_CHAR_MAP[ch] ?? ch;
      }
      return out;
    })
    .join("");
  return `[${transformed}]`;
}

export function interpolateMessage(template: string, params?: MessageParams): string {
  if (!params) {
    return template;
  }
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key: string) => {
    if (Object.prototype.hasOwnProperty.call(params, key)) {
      return String(params[key]);
    }
    return match;
  });
}

export function formatCurrency(
  amount: number,
  locale: string = DEFAULT_LOCALE,
  currency = "USD",
): string {
  if (!Number.isFinite(amount)) {
    return "—";
  }
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
  }).format(amount);
}

export function formatNumber(
  value: number,
  locale: string = DEFAULT_LOCALE,
  options?: Intl.NumberFormatOptions,
): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat(locale, options).format(value);
}

export function formatDateTime(
  value: string | Date,
  locale: string = DEFAULT_LOCALE,
  options: Intl.DateTimeFormatOptions = {
    dateStyle: "medium",
    timeStyle: "short",
  },
): string {
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "Unknown";
  }
  return new Intl.DateTimeFormat(locale, options).format(parsed);
}
