/**
 * True when the server refused because an optional feature is switched off.
 *
 * Other conflicts also use HTTP 409, such as an item that is already being merged. Those
 * must not hide the whole panel behind a "feature disabled" notice.
 */
export function isFeatureDisabled(status: number, detail: string): boolean {
  return status === 409 && /\b[A-Z][A-Z0-9_]*_ENABLED\b/.test(detail);
}
