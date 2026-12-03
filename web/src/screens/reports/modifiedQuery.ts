// The reset button's state: a report view is "modified" when its query differs from the query of its clear address
// (the neutral view). Only the query is compared: the order of the parameters and of the repeated values of a
// multi-select filter does not matter, an encoded space equals a plus, and an empty value or the batch position
// (offset) does not count. The bare address (no parameters) is the default view and always counts as neutral,
// even when the clear address carries a query such as ?view=plain. Pure helper; ToolRibbon uses it to style the
// reset link (UI_RULES, reports).

// The parameters that do not make a view modified: empty values, and the batch position.
const IGNORED_KEYS = ["offset"];

// The meaningful parameters of a query in one fixed order, so two queries compare equal when they hold the same
// parameters. Accepts a query with or without a leading "?".
function canonical(query: string): string {
  const pairs: [string, string][] = [];
  new URLSearchParams(query).forEach((value, key) => {
    if (value === "" || IGNORED_KEYS.indexOf(key) !== -1) return;
    pairs.push([key, value]);
  });
  pairs.sort((a, b) => (a[0] !== b[0] ? (a[0] < b[0] ? -1 : 1) : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return new URLSearchParams(pairs).toString();
}

// True when the page's query (batch position already removed) differs from the query of the clear address.
// clearUrl is a path with an optional ?query, and may be "" (a layout with no filter bar): then only a filter counts.
// The bare address (no parameters once empty values and offset are dropped) is the default view, so it is neutral
// (false) even when clearUrl carries a query.
export function isModifiedQuery(query: string, clearUrl: string): boolean {
  const current = canonical(query.replace(/^\?/, ""));
  if (current === "") return false;
  const at = clearUrl.indexOf("?");
  const clearQuery = at === -1 ? "" : clearUrl.slice(at + 1);
  return current !== canonical(clearQuery);
}
