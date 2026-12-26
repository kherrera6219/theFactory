import { afterEach, describe, expect, it, vi } from "vitest";

import {
  DEFAULT_LOCALE,
  LOCALE_LABELS,
  SUPPORTED_LOCALES,
  detectPreferredLocale,
  formatCurrency,
  formatDateTime,
  formatNumber,
  getCatalogForLocale,
  getCatalogKeys,
  getDirection,
  isRtlLocale,
  resolveSupportedLocale,
  t,
  toPseudoLocale,
} from "./i18n";

function extractPlaceholders(template: string): string[] {
  const matches = template.match(/\{[a-zA-Z0-9_]+\}/g) ?? [];
  return [...matches].sort();
}

describe("i18n foundation", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("exposes supported locales, labels, and English default", () => {
    expect(SUPPORTED_LOCALES).toEqual(["en", "es", "fr", "ar"]);
    expect(DEFAULT_LOCALE).toBe("en");
    expect(LOCALE_LABELS).toEqual({
      en: "English",
      es: "Español",
      fr: "Français",
      ar: "العربية",
    });
    expect(t("locale.label")).toBe("Language");
    expect(t("palette.label")).toBe("Command palette");
  });

  it("maintains 100% key and placeholder parity across en, es, fr, and ar", () => {
    const enKeys = getCatalogKeys();
    const enCatalog = getCatalogForLocale("en");
    expect(enKeys.length).toBeGreaterThanOrEqual(40);

    for (const locale of SUPPORTED_LOCALES) {
      const catalog = getCatalogForLocale(locale);
      const localeKeys = Object.keys(catalog).sort();
      expect(localeKeys).toEqual([...enKeys].sort());

      for (const key of enKeys) {
        const enValue = enCatalog[key];
        const localizedValue = catalog[key];
        expect(typeof enValue).toBe("string");
        expect(typeof localizedValue).toBe("string");
        expect((localizedValue ?? "").trim().length).toBeGreaterThan(0);
        expect(extractPlaceholders(localizedValue ?? "")).toEqual(
          extractPlaceholders(enValue ?? ""),
        );
      }
    }
  });

  it("preserves exact English defaults for shell navigation, errors, loading, and palette", () => {
    expect(t("brand.eyebrow")).toBe("HolyGrail");
    expect(t("brand.title")).toBe("Mission Control");
    expect(t("brand.subtitle")).toBe("Enterprise local operator console");
    expect(t("nav.primary")).toBe("Primary");
    expect(t("nav.home")).toBe("Home");
    expect(t("nav.missions")).toBe("Missions");
    expect(t("error.workspaceTitle")).toBe("Workspace Error");
    expect(t("error.retryPage")).toBe("Retry Page");
    expect(t("error.reloadPage")).toBe("Reload Page");
    expect(t("loading.workspace")).toBe("Loading workspace...");
    expect(t("common.search")).toBe("Search…");
    expect(t("session.rateLimited", { seconds: 30 })).toBe(
      "Too many failed unlock attempts. Please wait 30s and try again.",
    );
  });

  it("resolves exact, regional, empty, and unknown locale tags", () => {
    expect(resolveSupportedLocale("en")).toBe("en");
    expect(resolveSupportedLocale("ES-mx")).toBe("es");
    expect(resolveSupportedLocale("fr_CA")).toBe("fr");
    expect(resolveSupportedLocale("ar-EG")).toBe("ar");
    expect(resolveSupportedLocale("")).toBe("en");
    expect(resolveSupportedLocale(undefined)).toBe("en");
    expect(resolveSupportedLocale("ja-JP")).toBe("en");
  });

  it("detects preferred locale from explicit candidates or navigator fallbacks", () => {
    expect(detectPreferredLocale(["ja-JP", "fr-CA", "en-US"])).toBe("fr");
    expect(detectPreferredLocale(["de-DE", "ar_EG"])).toBe("ar");
    expect(detectPreferredLocale(["zh-CN", "ko-KR"])).toBe("en");
    expect(detectPreferredLocale([])).toBe("en");

    const languagesSpy = vi
      .spyOn(window.navigator, "languages", "get")
      .mockReturnValue(["ja-JP", "es-ES"]);
    expect(detectPreferredLocale()).toBe("es");
    languagesSpy.mockReturnValue([]);
    const languageSpy = vi
      .spyOn(window.navigator, "language", "get")
      .mockReturnValue("ar-SA");
    expect(detectPreferredLocale()).toBe("ar");
    languageSpy.mockReturnValue("sv-SE");
    expect(detectPreferredLocale()).toBe("en");
  });

  it("pseudo-localizes deterministically, expands text, and preserves interpolation placeholders", () => {
    const sample = 'No results for "{query}" ({count})';
    const pseudo = toPseudoLocale(sample);
    expect(pseudo.startsWith("[")).toBe(true);
    expect(pseudo.endsWith("]")).toBe(true);
    expect(pseudo).toBe(toPseudoLocale(sample));
    expect(pseudo).toContain("{query}");
    expect(pseudo).toContain("{count}");
    expect(pseudo.length).toBeGreaterThan(sample.length);

    const plain = "Retry";
    expect(toPseudoLocale(plain).length).toBeGreaterThan(plain.length);
  });

  it("detects text direction for LTR and RTL locales", () => {
    expect(getDirection("en")).toBe("ltr");
    expect(getDirection("fr-FR")).toBe("ltr");
    expect(getDirection("ar")).toBe("rtl");
    expect(getDirection("ar-SA")).toBe("rtl");
    expect(getDirection("he")).toBe("rtl");
    expect(getDirection("fa-IR")).toBe("rtl");
    expect(getDirection("ur")).toBe("rtl");
    expect(isRtlLocale("ar")).toBe(true);
    expect(isRtlLocale("en")).toBe(false);
  });

  it("translates keys, interpolates params, leaves missing placeholders intact, and falls back for unknown locales", () => {
    expect(t("common.retry")).toBe("Retry");
    expect(t("common.retry", undefined, "es")).toBe("Reintentar");
    expect(t("common.retry", undefined, "fr")).toBe("Réessayer");
    expect(t("common.retry", undefined, "ar")).toBe("إعادة المحاولة");
    expect(t("error.panelDetail", { detail: "boom" }, "en")).toBe(
      "An error occurred while loading this panel. Detail: boom",
    );
    expect(t("palette.empty", { query: "abc" }, "fr")).toBe("Aucun résultat pour « abc »");
    expect(t("error.panelDetail", undefined, "en")).toContain("{detail}");
    expect(t("session.rateLimited", { seconds: 30 }, "es")).toContain("30s");
    expect(t("session.rateLimited", { seconds: 30 }, "ja-JP" as never)).toBe(
      "Too many failed unlock attempts. Please wait 30s and try again.",
    );
  });

  it("formats currency, numbers, and dates using Intl and handles invalid inputs", () => {
    const usd = formatCurrency(1234.5, "en-US", "USD");
    expect(usd).toContain("1,234.50");
    expect(usd).toContain("$");
    expect(formatCurrency(Number.NaN, "en-US")).toBe("—");
    expect(formatCurrency(Number.POSITIVE_INFINITY, "en-US")).toBe("—");

    expect(formatNumber(9876543, "en-US")).toBe("9,876,543");
    expect(formatNumber(0.42, "en-US", { style: "percent" })).toBe("42%");
    expect(formatNumber(Number.NaN, "en-US")).toBe("—");

    const iso = "2026-12-25T15:30:00.000Z";
    const formattedIso = formatDateTime(iso, "en-US", { dateStyle: "short", timeZone: "UTC" });
    expect(formattedIso).toContain("26");
    const formattedDate = formatDateTime(new Date(iso), "en-US", {
      dateStyle: "short",
      timeZone: "UTC",
    });
    expect(formattedDate).toBe(formattedIso);
    expect(formatDateTime("not-a-date", "en-US")).toBe("Unknown");
  });
});
