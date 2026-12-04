// Pure helpers of the admin list page (AdminListPage.tsx). No React, no request: the page passes plain values.
import { formatDate, formatDateTime } from "../../lib/formatDate";

// The text of one cell. A date or datetime column is formatted in the browser's local time; every other cell is
// shown as the server sent it.
export function cellText(column: { kind: string }, cell: string): string {
  if (column.kind === "date") return formatDate(cell);
  if (column.kind === "datetime") return formatDateTime(cell);
  return cell;
}

// The search text and the page of the address. The page is a whole number from 1; anything else (missing, zero,
// negative, not a plain number) is page 1.
export function pageParams(search: URLSearchParams): { q: string; page: number } {
  const raw = search.get("page") ?? "";
  const page = /^\d+$/.test(raw) ? Math.max(1, Number(raw)) : 1;
  return { q: search.get("q") ?? "", page };
}
