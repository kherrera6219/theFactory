import { describe, expect, it } from "vitest";

import {
  DEFAULT_LOCALE,
  SUPPORTED_LOCALES,
  formatCurrency,
  formatDateTime,
  formatNumber,
  getDirection,
  isRtlLocale,
  resolveSupportedLocale,
  t,
} from "./i18n";

describe("i18n foundation", () => {
  it("exposes supported locales including English and RTL Arabic", () => {
    expect(SUPPORTED_LOCALES).toContain("en");
    expect(SUPPORTED_LOCALES).toContain("ar");
    expect(DEFAULT_LOCALE).toBe("en");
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

  it("translates keys, interpolates params, leaves missing placeholders intact, and falls back to English", () => {
    expect(t("common.retry")).toBe("Retry");
    expect(t("common.retry", undefined, "es")).toBe("Reintentar");
    expect(t("common.retry", undefined, "fr")).toBe("Réessayer");
    expect(t("common.retry", undefined, "ar")).toBe("إعادة المحاولة");
    expect(t("error.panelDetail", { detail: "boom" }, "en")).toBe(
      "An error occurred while loading this panel. Detail: boom",
    );
    expect(t("palette.empty", { query: "abc" }, "fr")).toBe("Aucun résultat pour « abc »");
    expect(t("error.panelDetail", undefined, "en")).toContain("{detail}");
    // Key not overridden in non-English catalog falls back to English
    expect(t("session.rateLimited", { seconds: 30 }, "es")).toBe(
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
