import type { SupportedLocale } from "../i18n-formatters";

export type Translation = Record<Exclude<SupportedLocale, "en">, string>;
