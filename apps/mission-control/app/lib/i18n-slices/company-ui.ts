/**
 * Text used by the sprint, epic, review, preview, Night Shift and runtime screens.
 *
 * The English sentence is the key, so a screen reads normally and a missing translation falls
 * back to English. `{0}`, `{1}` stand for values. `company-ui.test.ts` checks that these screens
 * hold no hard-coded text and that every sentence here is translated.
 */

import { useCallback } from "react";

import { useLocale } from "../../components/locale-provider";
import type { SupportedLocale } from "../i18n-formatters";
import { OPERATIONS_MESSAGES } from "./company-ui-operations";
import { PROJECT_MESSAGES } from "./company-ui-projects";
import type { Translation } from "./company-ui-types";

export const COMPANY_UI_MESSAGES: Record<string, Translation> = {
  ...OPERATIONS_MESSAGES,
  ...PROJECT_MESSAGES,
};

export type UiText = (text: string, ...values: Array<string | number>) => string;

export function translateCompanyUi(
  locale: SupportedLocale,
  text: string,
  ...values: Array<string | number>
): string {
  const template = locale === "en" ? text : (COMPANY_UI_MESSAGES[text]?.[locale] ?? text);
  return template.replace(/\{(\d+)\}/g, (match, index) => String(values[Number(index)] ?? match));
}

export const englishUi: UiText = (text, ...values) => translateCompanyUi("en", text, ...values);

export function useCompanyUi(): UiText {
  const { locale } = useLocale();
  return useCallback((text, ...values) => translateCompanyUi(locale, text, ...values), [locale]);
}
