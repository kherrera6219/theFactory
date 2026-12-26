import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  LOCALE_STORAGE_KEY,
  LocaleProvider,
  LocaleSwitcher,
  useLocale,
} from "./locale-provider";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function Probe() {
  const { locale, dir, setLocale, t } = useLocale();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <span data-testid="dir">{dir}</span>
      <span data-testid="label">{t("common.retry")}</span>
      <span data-testid="interpolated">{t("palette.empty", { query: "ops" })}</span>
      <button type="button" data-testid="set-ar" onClick={() => setLocale("ar")}>
        AR
      </button>
      <button type="button" data-testid="set-fr" onClick={() => setLocale("fr")}>
        FR
      </button>
    </div>
  );
}

describe("LocaleProvider, useLocale, and LocaleSwitcher", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.localStorage.clear();
    document.documentElement.lang = "en";
    document.documentElement.dir = "ltr";
    vi.spyOn(window.navigator, "languages", "get").mockReturnValue(["en-US"]);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    window.localStorage.clear();
    document.documentElement.lang = "en";
    document.documentElement.dir = "ltr";
    vi.restoreAllMocks();
  });

  it("returns graceful English defaults when useLocale is called outside LocaleProvider", async () => {
    await act(async () => {
      root.render(<Probe />);
    });

    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("en");
    expect(container.querySelector('[data-testid="dir"]')?.textContent).toBe("ltr");
    expect(container.querySelector('[data-testid="label"]')?.textContent).toBe("Retry");

    // Calling setLocale outside provider is a safe no-op.
    await act(async () => {
      (container.querySelector('[data-testid="set-ar"]') as HTMLButtonElement).click();
    });
    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("en");
  });

  it("hydrates persisted locale from localStorage and updates document lang/dir", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "ar");

    await act(async () => {
      root.render(
        <LocaleProvider>
          <Probe />
        </LocaleProvider>,
      );
    });

    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("ar");
    expect(container.querySelector('[data-testid="dir"]')?.textContent).toBe("rtl");
    expect(container.querySelector('[data-testid="label"]')?.textContent).toBe("إعادة المحاولة");
    expect(document.documentElement.lang).toBe("ar");
    expect(document.documentElement.dir).toBe("rtl");
  });

  it("falls back to navigator preferred locale when localStorage is empty", async () => {
    vi.spyOn(window.navigator, "languages", "get").mockReturnValue(["ja-JP", "es-MX"]);

    await act(async () => {
      root.render(
        <LocaleProvider>
          <Probe />
        </LocaleProvider>,
      );
    });

    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("es");
    expect(container.querySelector('[data-testid="dir"]')?.textContent).toBe("ltr");
    expect(document.documentElement.lang).toBe("es");
    expect(document.documentElement.dir).toBe("ltr");
  });

  it("persists changes via LocaleSwitcher and toggles RTL cleanly", async () => {
    await act(async () => {
      root.render(
        <LocaleProvider>
          <LocaleSwitcher />
          <Probe />
        </LocaleProvider>,
      );
    });

    const select = container.querySelector(
      '[data-testid="locale-switcher"]',
    ) as HTMLSelectElement | null;
    expect(select).not.toBeNull();
    expect(select?.getAttribute("aria-label")).toBe("Language");
    expect(select?.className).toBe("locale-switcher");
    expect(Array.from(select?.options ?? []).map((opt) => opt.value)).toEqual([
      "en",
      "es",
      "fr",
      "ar",
    ]);

    const setValue = (value: string) => {
      const setter = Object.getOwnPropertyDescriptor(
        HTMLSelectElement.prototype,
        "value",
      )?.set;
      setter?.call(select, value);
      select?.dispatchEvent(new Event("change", { bubbles: true }));
    };

    await act(async () => {
      setValue("ar");
    });

    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("ar");
    expect(document.documentElement.lang).toBe("ar");
    expect(document.documentElement.dir).toBe("rtl");
    expect(select?.getAttribute("aria-label")).toBe("اللغة");
    expect(container.querySelector('[data-testid="label"]')?.textContent).toBe("إعادة المحاولة");

    await act(async () => {
      setValue("fr");
    });

    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("fr");
    expect(document.documentElement.lang).toBe("fr");
    expect(document.documentElement.dir).toBe("ltr");
    expect(container.querySelector('[data-testid="interpolated"]')?.textContent).toBe(
      "Aucun résultat pour « ops »",
    );
  });

  it("survives localStorage read/write exceptions without throwing", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });

    await act(async () => {
      root.render(
        <LocaleProvider>
          <Probe />
        </LocaleProvider>,
      );
    });

    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("en");

    await act(async () => {
      (container.querySelector('[data-testid="set-fr"]') as HTMLButtonElement).click();
    });

    expect(container.querySelector('[data-testid="locale"]')?.textContent).toBe("fr");
    expect(document.documentElement.lang).toBe("fr");
  });
});
