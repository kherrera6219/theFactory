import { describe, expect, it } from "vitest";

import { DEFAULT_MODEL_OPTION, modelOptionFor } from "./model-options";

describe("modelOptionFor legacy alias normalization", () => {
  it("normalizes legacy OpenAI, Anthropic, and Gemini aliases cleanly", () => {
    expect(modelOptionFor("gpt-6.1-terrea")).toMatchObject({
      provider: "openai",
      model: "gpt-6.1-terra",
    });
    expect(modelOptionFor("gpt-5.6")).toMatchObject({
      provider: "openai",
      model: "gpt-6.1-terra",
    });
    expect(modelOptionFor("claude-ops-5.5")).toMatchObject({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
    expect(modelOptionFor("claude-opus-5.5")).toMatchObject({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
    expect(modelOptionFor("claude-opus-4-8")).toMatchObject({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
    expect(modelOptionFor("gemini-4-argon")).toMatchObject({
      provider: "gemini",
      model: "gemini-4-tiered",
    });
    expect(modelOptionFor("gemini-helium")).toMatchObject({
      provider: "gemini",
      model: "gemini-4-helium",
    });
  });

  it("preserves provider affinity instead of mis-displaying unknown Anthropic/OpenAI slots as Gemini", () => {
    expect(modelOptionFor("claude-unknown-9", "anthropic")).toMatchObject({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
    expect(modelOptionFor("custom-slot", "anthropic")).toMatchObject({
      provider: "anthropic",
      model: "claude-opus-5-5",
    });
    expect(modelOptionFor("gpt-future-9", "openai")).toMatchObject({
      provider: "openai",
      model: "gpt-6.1-terra",
    });
    expect(modelOptionFor(null)).toEqual(DEFAULT_MODEL_OPTION);
  });
});
