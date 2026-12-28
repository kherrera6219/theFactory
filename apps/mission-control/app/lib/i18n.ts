/**
 * Lightweight typed i18n/l10n façade for Mission Control.
 *
 * Locale dictionaries live in `./i18n-catalogs/{en,es,fr,ar}.ts` (`< 800L` each)
 * with 100% key parity enforced at compile time (`MessageCatalog`) and runtime (`i18n.test.ts`).
 */

import { AR_MESSAGES } from "./i18n-catalogs/ar";
import { EN_MESSAGES, type MessageCatalog, type MessageKey } from "./i18n-catalogs/en";
import { ES_MESSAGES } from "./i18n-catalogs/es";
import { FR_MESSAGES } from "./i18n-catalogs/fr";
import {
  DEFAULT_LOCALE,
  LOCALE_LABELS,
  SUPPORTED_LOCALES,
  detectPreferredLocale,
  formatCurrency,
  formatDateTime,
  formatNumber,
  getDirection,
  interpolateMessage,
  isRtlLocale,
  resolveSupportedLocale,
  toPseudoLocale,
  type MessageParams,
  type SupportedLocale,
} from "./i18n-formatters";

export {
  DEFAULT_LOCALE,
  LOCALE_LABELS,
  SUPPORTED_LOCALES,
  detectPreferredLocale,
  formatCurrency,
  formatDateTime,
  formatNumber,
  getDirection,
  isRtlLocale,
  resolveSupportedLocale,
  toPseudoLocale,
  type MessageCatalog,
  type MessageKey,
  type MessageParams,
  type SupportedLocale,
};

const MESSAGE_CATALOGS: Record<SupportedLocale, MessageCatalog> = {
  en: EN_MESSAGES,
  es: ES_MESSAGES,
  fr: FR_MESSAGES,
  ar: AR_MESSAGES,
};

export function getCatalogKeys(): MessageKey[] {
  return Object.keys(EN_MESSAGES) as MessageKey[];
}

export function getCatalogForLocale(
  locale: SupportedLocale,
): Partial<Record<MessageKey, string>> {
  const resolved = resolveSupportedLocale(locale);
  return { ...MESSAGE_CATALOGS[resolved] };
}

export function t(
  key: MessageKey,
  params?: MessageParams,
  locale: SupportedLocale = DEFAULT_LOCALE,
): string {
  const resolved = resolveSupportedLocale(locale);
  const template = MESSAGE_CATALOGS[resolved]?.[key] ?? EN_MESSAGES[key];
  return interpolateMessage(template, params);
}
