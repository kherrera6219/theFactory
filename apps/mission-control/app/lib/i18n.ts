/**
 * Lightweight typed i18n/l10n foundation for Mission Control.
 *
 * Uses native `Intl.*` formatters and a strictly typed English base catalog
 * with partial locale overrides and automatic fallback to `DEFAULT_LOCALE`.
 */

export const SUPPORTED_LOCALES = ["en", "es", "fr", "ar"] as const;
export type SupportedLocale = (typeof SUPPORTED_LOCALES)[number];
export const DEFAULT_LOCALE: SupportedLocale = "en";

const RTL_LANG_CODES = new Set(["ar", "he", "fa", "ur"]);

const EN_MESSAGES = {
  "app.title": "theFactory Mission Control",
  "common.retry": "Retry",
  "common.cancel": "Cancel",
  "common.close": "Close",
  "common.loading": "Loading…",
  "common.search": "Search…",
  "error.panelTitle": "Panel Error",
  "error.panelDetail": "An error occurred while loading this panel. Detail: {detail}",
  "error.unknown": "Unknown error",
  "palette.label": "Command palette",
  "palette.placeholder": "Type to search, or pick a page below…",
  "palette.empty": "No results for \"{query}\"",
  "session.rateLimited": "Too many failed unlock attempts. Please wait {seconds}s and try again.",
} as const;

export type MessageKey = keyof typeof EN_MESSAGES;
type MessageCatalog = Record<MessageKey, string>;

const MESSAGE_CATALOGS: Record<SupportedLocale, Partial<MessageCatalog>> = {
  en: EN_MESSAGES,
  es: {
    "common.retry": "Reintentar",
    "common.cancel": "Cancelar",
    "common.close": "Cerrar",
    "common.loading": "Cargando…",
    "common.search": "Buscar…",
    "error.panelTitle": "Error del panel",
    "error.panelDetail": "Ocurrió un error al cargar este panel. Detalle: {detail}",
    "error.unknown": "Error desconocido",
    "palette.label": "Paleta de comandos",
    "palette.empty": "Sin resultados para \"{query}\"",
  },
  fr: {
    "common.retry": "Réessayer",
    "common.cancel": "Annuler",
    "common.close": "Fermer",
    "common.loading": "Chargement…",
    "common.search": "Rechercher…",
    "error.panelTitle": "Erreur du panneau",
    "error.panelDetail": "Une erreur est survenue lors du chargement. Détail : {detail}",
    "error.unknown": "Erreur inconnue",
    "palette.label": "Palette de commandes",
    "palette.empty": "Aucun résultat pour « {query} »",
  },
  ar: {
    "common.retry": "إعادة المحاولة",
    "common.cancel": "إلغاء",
    "common.close": "إغلاق",
    "common.loading": "جارٍ التحميل…",
    "common.search": "بحث…",
    "error.panelTitle": "خطأ في اللوحة",
    "error.panelDetail": "حدث خطأ أثناء تحميل هذه اللوحة. التفاصيل: {detail}",
    "error.unknown": "خطأ غير معروف",
    "palette.label": "لوحة الأوامر",
    "palette.empty": "لا توجد نتائج لـ \"{query}\"",
  },
};

export type MessageParams = Record<string, string | number>;

function normalizeLocaleTag(locale: string | undefined): string {
  return (locale ?? "").trim().replace(/_/g, "-").toLowerCase();
}

export function resolveSupportedLocale(locale?: string): SupportedLocale {
  const normalized = normalizeLocaleTag(locale);
  if (!normalized) {
    return DEFAULT_LOCALE;
  }
  const exact = SUPPORTED_LOCALES.find((candidate) => candidate === normalized);
  if (exact) {
    return exact;
  }
  const base = normalized.split("-")[0];
  return SUPPORTED_LOCALES.find((candidate) => candidate === base) ?? DEFAULT_LOCALE;
}

export function isRtlLocale(locale: string): boolean {
  const normalized = normalizeLocaleTag(locale);
  const base = normalized.split("-")[0];
  return RTL_LANG_CODES.has(base);
}

export function getDirection(locale: string): "ltr" | "rtl" {
  return isRtlLocale(locale) ? "rtl" : "ltr";
}

function interpolate(template: string, params?: MessageParams): string {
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

export function t(
  key: MessageKey,
  params?: MessageParams,
  locale: SupportedLocale = DEFAULT_LOCALE,
): string {
  const resolved = resolveSupportedLocale(locale);
  const template = MESSAGE_CATALOGS[resolved]?.[key] ?? EN_MESSAGES[key];
  return interpolate(template, params);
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
