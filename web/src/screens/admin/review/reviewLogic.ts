// Pure helpers of the review list (ReviewListPage.tsx). No React, no request: the page passes plain values.
import type { ActionResult } from "../../../api/adminReview";

// The ticked ids of the page. A new set each time: the state never changes in place.
export function toggleId(set: Set<number>, id: number): Set<number> {
  const next = new Set(set);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

// Only the ticks of rows on the page survive: an id that is not on the page is dropped.
export function pruneToPage(set: Set<number>, rows: { id: number }[]): Set<number> {
  const onPage = new Set(rows.map((row) => row.id));
  return new Set([...set].filter((id) => onPage.has(id)));
}

// The result line of an action: «N <done word>, M алгаслаа», then the refused reasons. The done word is the house
// word of the action (see doneWord).
export function resultLine(doneWord: string, result: ActionResult): string {
  const line = `${result.done} ${doneWord}, ${result.skipped} алгаслаа`;
  return result.refused.length > 0 ? `${line}. ${result.refused.join(" ")}` : line;
}

// The word the result line says for an action that was done: the same words as the Django admin actions. An action
// without one shows its label.
const DONE_WORDS: Record<string, string> = {
  approve: "зөвшөөрлөө",
  reject: "татгалзлаа",
  activate: "идэвхжлээ",
  deactivate: "идэвхгүй болголоо",
  revoke: "цуцаллаа",
};

export function doneWord(action: string, label: string): string {
  return DONE_WORDS[action] ?? label;
}

// The filter values of the address (`f.<name>=<value>`), by name, empty values left out.
export function filtersOf(search: URLSearchParams): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of search.entries()) {
    if (key.startsWith("f.") && value !== "") out[key.slice(2)] = value;
  }
  return out;
}

// The filter values as the query text `f.<name>=<value>&...`, sorted by name; empty when none is applied. Used to tell
// one filter state from another (a change clears the ticks).
export function filterQuery(values: Record<string, string>): string {
  const params = new URLSearchParams();
  for (const name of Object.keys(values).sort()) {
    if (values[name] !== "") params.set(`f.${name}`, values[name]);
  }
  return params.toString();
}

// The address a row opens, for the lists whose rows lead somewhere (the correction form for help-examples); null for
// a read-only row.
export function rowHref(slug: string, id: number): string | null {
  return slug === "help-examples" ? `/admin-app/help-examples/${id}/` : null;
}
