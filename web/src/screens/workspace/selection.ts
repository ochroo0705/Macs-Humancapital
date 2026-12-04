import type { WorkspacePaneOut } from "../../api/assistantWorkspace";

// Row ticks and copy of the workspace table, as data (port of the pure helpers of app/static/js/workspace.js and the
// selection state of its page wiring). A tick is a position in the drawn pane: rows have no ids, so a key is "r<i>" for a
// flat pane and "s<section>-<i>" for a grouped one, in the order they are drawn. Copy and the Python twin
// (app/assistant/ws_excel.py: copy_clean, formula_safe) must give the same text for the same cell.

// The edge characters a copied cell loses: one explicit set, identical to ws_excel.py (COPY_EDGE). trim() and strip()
// defaults differ between the two languages, so neither is used.
const COPY_EDGE = /^[ \t\r\n\u00a0\ufeff\u2028\u2029\x1c-\x1f\x85]+|[ \t\r\n\u00a0\ufeff\u2028\u2029\x1c-\x1f\x85]+$/g;

// One copied cell: line breaks and tabs become spaces, the edge characters go, and then a cell that starts with
// = + - or @ gets one single quote in front, so Excel reads the paste as text. The rule is applied to the cleaned text.
export function cleanCell(text: unknown): string {
  const out = String(text == null ? "" : text)
    .replace(/[\t\r\n]+/g, " ")
    .replace(COPY_EDGE, "");
  return /^[=+\-@]/.test(out) ? "'" + out : out;
}

// The header line and the rows as tab-separated text, one line each.
export function tsvText(headers: string[], rows: string[][]): string {
  const lines = [headers.map(cleanCell).join("\t")];
  rows.forEach((row) => lines.push(row.map(cleanCell).join("\t")));
  return lines.join("\n");
}

// The bar's count line: «N мөр сонгосон», or with every matching row «M мөр сонгосон (бүгд)».
export function countLabel(n: number, all: boolean): string {
  return all ? n + " мөр сонгосон (бүгд)" : n + " мөр сонгосон";
}

// The «Бүх M мөрийг сонгох» link is offered when the header box holds every drawn row and more rows match.
export function moreOffered(
  all: boolean,
  headerChecked: boolean,
  drawn: number,
  total: number,
  canCopyAll: boolean,
): boolean {
  return !all && headerChecked && canCopyAll && total > drawn;
}

// ---- Keys and copy ----

function isGrouped(pane: WorkspacePaneOut): boolean {
  return pane.sections.length > 0;
}

// The keys of every drawn data row, in drawn order.
export function rowKeys(pane: WorkspacePaneOut): string[] {
  if (isGrouped(pane)) {
    return pane.sections.flatMap((section, s) => section.rows.map((_, i) => `s${s}-${i}`));
  }
  return pane.rows.map((_, i) => `r${i}`);
}

// The column names as the copy shows them; a grouped pane puts the group label first, as its rows do.
export function copyHeaders(pane: WorkspacePaneOut): string[] {
  const names = pane.headers.map((header) => header.label);
  return isGrouped(pane) ? [pane.group_label, ...names] : names;
}

// The ticked rows as text cells, in drawn order (not the order they were ticked). A grouped row gets its section title
// as the first value.
export function copyRows(pane: WorkspacePaneOut, picked: ReadonlySet<string>): string[][] {
  const out: string[][] = [];
  if (isGrouped(pane)) {
    pane.sections.forEach((section, s) => {
      section.rows.forEach((cells, i) => {
        if (picked.has(`s${s}-${i}`)) out.push([section.title, ...cells.map((c) => c.text)]);
      });
    });
    return out;
  }
  pane.rows.forEach((cells, i) => {
    if (picked.has(`r${i}`)) out.push(cells.map((c) => c.text));
  });
  return out;
}

// ---- Selection state ----

// `picked` holds the ticked keys; `all` means every matching row is selected (copy and exports then use the server).
export type Selection = { picked: ReadonlySet<string>; all: boolean };

export const empty: Selection = { picked: new Set<string>(), all: false };

// One row's tick box. Any change of one row leaves all-mode.
export function toggle(sel: Selection, key: string): Selection {
  const picked = new Set(sel.picked);
  if (picked.has(key)) picked.delete(key);
  else picked.add(key);
  return { picked, all: false };
}

// The header box: ticks or unticks every drawn key and leaves all-mode.
export function setAll(sel: Selection, keys: readonly string[], on: boolean): Selection {
  const picked = new Set(sel.picked);
  keys.forEach((key) => {
    if (on) picked.add(key);
    else picked.delete(key);
  });
  return { picked, all: false };
}

// The «Бүх M мөрийг сонгох» link: every matching row is selected; the ticks stay as they are.
export function chooseAllMatching(sel: Selection): Selection {
  return { picked: sel.picked, all: true };
}

// The header box's state: none when no drawn row is ticked (or there are no rows), all when every drawn row is,
// some otherwise.
export function headerState(sel: Selection, keys: readonly string[]): "none" | "some" | "all" {
  if (keys.length === 0) return "none";
  const n = keys.filter((key) => sel.picked.has(key)).length;
  if (n === 0) return "none";
  return n === keys.length ? "all" : "some";
}
