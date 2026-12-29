import { computeLineDiff, type DiffLine } from "./file-tree";

export type HunkDecision = "keep" | "revert";
export type DiffLayoutMode = "unified" | "split";
export type ReviewCommentSeverity = "must_fix" | "nit" | "question";

export interface ElementPickerDomContext {
  selector: string;
  tag_name: string;
  role?: string | null;
  accessible_label?: string | null;
  contrast_ratio?: number | null;
  computed_styles: Record<string, string>;
}

export interface InlineCommentDraft {
  comment_id: string;
  file_path: string;
  start_line: number;
  end_line: number;
  side: "old" | "new";
  mention_agent_id: string;
  severity: ReviewCommentSeverity;
  instruction: string;
  dom_context?: ElementPickerDomContext;
}

export interface DiffHunk {
  hunkId: string;
  entryStart: number;
  entryEnd: number;
  oldStart: number;
  oldLines: number;
  newStart: number;
  newLines: number;
  lines: DiffLine[];
}

export interface SideBySideRow {
  left: DiffLine | null;
  right: DiffLine | null;
}

export function buildDiffHunks(
  beforeText: string,
  afterText: string,
  contextLines = 3,
): DiffHunk[] {
  if (!beforeText && !afterText) {
    return [];
  }
  const entries: DiffLine[] = !beforeText
    ? afterText
        .replace(/\r\n/g, "\n")
        .split("\n")
        .map((line, idx) => ({ type: "add", line, newLine: idx + 1 }))
    : computeLineDiff(beforeText, afterText);

  const changeIndices: number[] = [];
  for (let i = 0; i < entries.length; i++) {
    if (entries[i]?.type !== "same") {
      changeIndices.push(i);
    }
  }
  if (changeIndices.length === 0) {
    return [];
  }

  const ranges: Array<[number, number]> = [];
  for (const idx of changeIndices) {
    const start = Math.max(0, idx - contextLines);
    const end = Math.min(entries.length - 1, idx + contextLines);
    const last = ranges[ranges.length - 1];
    if (last && start <= last[1] + 1) {
      last[1] = Math.max(last[1], end);
    } else {
      ranges.push([start, end]);
    }
  }

  return ranges.map(([start, end], index) => {
    const slice = entries.slice(start, end + 1);
    const oldNums = slice
      .map((e) => e.oldLine)
      .filter((n): n is number => typeof n === "number");
    const newNums = slice
      .map((e) => e.newLine)
      .filter((n): n is number => typeof n === "number");
    return {
      hunkId: `hunk-${index + 1}`,
      entryStart: start,
      entryEnd: end,
      oldStart: oldNums[0] ?? 1,
      oldLines: oldNums.length,
      newStart: newNums[0] ?? 1,
      newLines: newNums.length,
      lines: slice,
    };
  });
}

export function buildSideBySideRows(hunk: DiffHunk): SideBySideRow[] {
  const rows: SideBySideRow[] = [];
  let idx = 0;
  const lines = hunk.lines;
  while (idx < lines.length) {
    const cur = lines[idx];
    if (!cur) break;
    if (cur.type === "same") {
      rows.push({ left: cur, right: cur });
      idx += 1;
      continue;
    }
    const dels: DiffLine[] = [];
    const adds: DiffLine[] = [];
    while (idx < lines.length && lines[idx]?.type === "del") {
      dels.push(lines[idx]!);
      idx += 1;
    }
    while (idx < lines.length && lines[idx]?.type === "add") {
      adds.push(lines[idx]!);
      idx += 1;
    }
    const maxPair = Math.max(dels.length, adds.length);
    for (let k = 0; k < maxPair; k++) {
      rows.push({ left: dels[k] ?? null, right: adds[k] ?? null });
    }
  }
  return rows;
}

export function applyHunkDecisions(
  beforeText: string,
  afterText: string,
  decisions: Record<string, HunkDecision>,
  contextLines = 3,
): string {
  const revertIds = new Set(
    Object.entries(decisions)
      .filter(([, decision]) => decision === "revert")
      .map(([id]) => id),
  );
  if (revertIds.size === 0) {
    return afterText;
  }
  const entries: DiffLine[] = !beforeText
    ? afterText
        .replace(/\r\n/g, "\n")
        .split("\n")
        .map((line, idx) => ({ type: "add", line, newLine: idx + 1 }))
    : computeLineDiff(beforeText, afterText);
  const hunks = buildDiffHunks(beforeText, afterText, contextLines);
  const revertedIndices = new Set<number>();
  for (const hunk of hunks) {
    if (revertIds.has(hunk.hunkId)) {
      for (let i = hunk.entryStart; i <= hunk.entryEnd; i++) {
        revertedIndices.add(i);
      }
    }
  }
  if (revertedIndices.size === 0) {
    return afterText;
  }

  const rebuilt: string[] = [];
  entries.forEach((entry, idx) => {
    if (revertedIndices.has(idx)) {
      if (entry.type === "same" || entry.type === "del") {
        rebuilt.push(entry.line);
      }
    } else if (entry.type === "same" || entry.type === "add") {
      rebuilt.push(entry.line);
    }
  });
  return rebuilt.join("\n");
}
