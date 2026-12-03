import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
// The table pane's address as data: the spec the pane shows, and the query string that means it. The query string is
// the same one Django's _pairs (app/assistant/ws_views.py) writes, in the same order: sort, f, cols, group, then page.
// A value is encoded the way urlencode does it (quote_plus), so a "|", "&", "#", "+", "%", a space or Mongolian text reach
// the server exactly as the viewer typed them. specOf reads the string back; it is a faithful round trip, and the server
// still decides what is usable.

export type PaneFilter = { column: string; op: string; value: string };
export type PaneSort = { column: string; dir: "asc" | "desc" };
export type PaneSpec = {
  columns: string[];
  filters: PaneFilter[];
  sort: PaneSort[];
  group: string;
};

// A lone surrogate (half of no pair) cannot be encoded as UTF-8; it becomes U+FFFD, as Python's "replace" error handler
// gives it. A well-formed pair is left as it is.
const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;

// One value encoded as Python's quote_plus does it: UTF-8 bytes in %XX (upper case), a space as "+", and the characters
// that encodeURIComponent leaves alone but Python encodes (!'()*) encoded too. "~" stays as it is, as in Python 3.7+.
function formValue(text: string): string {
  return encodeURIComponent(text.replace(LONE_SURROGATE, "�"))
    .replace(/[!'()*]/g, (ch) => "%" + ch.charCodeAt(0).toString(16).toUpperCase())
    .replace(/%20/g, "+");
}

function pair(name: string, value: string): string {
  return `${name}=${formValue(value)}`;
}

// The query string of a spec and page, with no leading "?". Every value is written, the page always (so the address has
// a query string). An empty column list and an empty group are left out, as the server does.
export function searchOf(spec: PaneSpec, page = 0): string {
  const parts: string[] = [];
  for (const item of spec.sort) parts.push(pair("sort", `${item.column}:${item.dir}`));
  for (const item of spec.filters) parts.push(pair("f", `${item.column}|${item.op}|${item.value}`));
  if (spec.columns.length > 0) parts.push(pair("cols", spec.columns.join(",")));
  if (spec.group) parts.push(pair("group", spec.group));
  parts.push(pair("page", String(page)));
  return parts.join("&");
}

// The spec a query string means. A leading "?" is dropped. A sort without a direction of asc or desc, a filter with
// fewer than three parts, and an empty column name are left out; a value keeps every "|" after the second. The last
// group value wins, as Django's QueryDict.get does.
export function specOf(search: string): PaneSpec {
  const raw = search.startsWith("?") ? search.slice(1) : search;
  const params = new URLSearchParams(raw);

  const sort: PaneSort[] = [];
  for (const text of params.getAll("sort")) {
    const at = text.indexOf(":");
    if (at < 0) continue;
    const column = text.slice(0, at);
    const dir = text.slice(at + 1);
    if (column && (dir === "asc" || dir === "desc")) sort.push({ column, dir });
  }

  const filters: PaneFilter[] = [];
  for (const text of params.getAll("f")) {
    const parts = text.split("|");
    if (parts.length < 3) continue;
    filters.push({ column: parts[0], op: parts[1], value: parts.slice(2).join("|") });
  }

  const columns: string[] = [];
  for (const text of params.getAll("cols")) {
    for (const name of text.split(",")) if (name) columns.push(name);
  }

  const groups = params.getAll("group");
  return { columns, filters, sort, group: groups.length > 0 ? groups[groups.length - 1] : "" };
}

// The spec with one filter added at the end.
export function withFilter(spec: PaneSpec, filter: PaneFilter): PaneSpec {
  return { ...spec, filters: [...spec.filters, filter] };
}

// The spec with the filter at `index` taken away; the others keep their order.
export function withoutFilter(spec: PaneSpec, index: number): PaneSpec {
  return { ...spec, filters: spec.filters.filter((_, at) => at !== index) };
}

// A click on a column heading: the sort list becomes this one column. The direction flips when the column is sorted
// ascending now; any other state (not sorted, or descending) gives ascending, as the table's headings do.
export function withSort(spec: PaneSpec, column: string): PaneSpec {
  const current = spec.sort.find((item) => item.column === column)?.dir;
  const dir: "asc" | "desc" = current === "asc" ? "desc" : "asc";
  return { ...spec, sort: [{ column, dir }] };
}

// The spec with these columns shown (an empty list shows the default columns).
export function withColumns(spec: PaneSpec, columns: string[]): PaneSpec {
  return { ...spec, columns: [...columns] };
}

// The spec grouped by this column ("" for no grouping).
export function withGroup(spec: PaneSpec, column: string): PaneSpec {
  return { ...spec, group: column };
}

// The spec with nothing set: the default columns, no filters, no sort, no grouping.
export function cleared(): PaneSpec {
  return { columns: [], filters: [], sort: [], group: "" };
}

// The pane's spec as the address helpers read it (the server's dir is a string; only asc and desc are sent). Lives here,
// not in TablePane, so PaneTable can use it without importing TablePane (which imports PaneTable).
export function paneSpecOf(spec: WorkspacePaneOut["spec"]): PaneSpec {
  return {
    columns: [...spec.columns],
    filters: spec.filters.map((f) => ({ column: f.column, op: f.op, value: f.value })),
    sort: spec.sort.map((s) => ({ column: s.column, dir: s.dir === "desc" ? "desc" : "asc" })),
    group: spec.group,
  };
}

// The pane's view, as the address says it: "table" only for view=table (the last one wins, as Django's QueryDict.get
// does); anything else, or no view, is the chart. Only a tab with a chart has the other view (WorkspacePage decides).
export type PaneView = "table" | "chart";

export function viewOf(search: string): PaneView {
  const values = new URLSearchParams(search).getAll("view");
  return values.length > 0 && values[values.length - 1] === "table" ? "table" : "chart";
}

// The parameter name of one "name=value" part of a query string, decoded as far as it can be (a broken escape keeps its
// text, so such a part is kept as it is).
function nameOf(part: string): string {
  const raw = part.split("=")[0].replace(/\+/g, " ");
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

// The query string with its view set: "table" adds view=table at the end, "chart" leaves the address without a view (the
// chart is the default). Every other part is kept exactly as written, in its order, as Django's _view_url keeps them.
// The result has no leading "?", as searchOf's does.
export function withView(search: string, view: PaneView): string {
  const raw = search.startsWith("?") ? search.slice(1) : search;
  const kept = raw.split("&").filter((part) => part !== "" && nameOf(part) !== "view");
  if (view === "table") kept.push("view=table");
  return kept.join("&");
}
