# P3-07 · Measure OpenAI prompt reuse without double counting

**Suggested agent IDs** 03, 04, 06

**Deliverable** OpenAI input reconciliation and reuse report

## Quick guidance

For OpenAI prompt caching, preserve the identical rendered prefix and move volatile task details after it. For Responses, inspect usage.input_tokens_details.cached_tokens. Treat cached input as part of total input. Measure actual reuse and cost per accepted result across comparable requests.

## How to apply it

1. Check the selected model and endpoint for eligibility, retention options and data policy. Keep reusable instructions, tools and examples stable. A shared conversation or routing key alone cannot guarantee a cache hit. Do not reuse content across unauthorized scopes.
2. Compare repeated calls with identical shared content, then change only the final task. Track the model, prefix fingerprint, reported total input, cached input, output, duration and result. For Chat Completions use the corresponding prompt_tokens_details field when present.
3. When counts are reported, verify cached input is between zero and total input. Subtract cached input once to obtain the ordinary input portion. Apply the applicable rates separately and include retries. Treat missing counters as unknown unless the endpoint documents another meaning.

## Worked example

An illustrative Responses call has 12,000 input tokens, 9,000 cached and 500 output. Price 3,000 ordinary input tokens, 9,000 cached input tokens and 500 output tokens. The cached share of input is 75 percent.

## Acceptance check

The example reconciles to 12,000 input tokens. An out-of-range cached value raises a measurement issue. A request with unreported cache usage cannot establish a savings percentage.

## References

- [OpenAI • Prompt caching](https://platform.openai.com/docs/guides/prompt-caching)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
