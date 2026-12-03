// Date text for the admin panel. Local browser time, as the logs and the Today page show it. A plain YYYY-MM-DD and the
// Mongolian day wording are written here; the local day text comes from widgets/dateLogic (isoOf), the same helper the
// date picker uses. An input that is not a date is returned unchanged.

import { isoOf } from "../widgets/dateLogic";

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

function pad(n: number): string {
  return (n < 10 ? "0" : "") + n;
}

// YYYY-MM-DD of an ISO date or timestamp, in the browser's local time.
export function formatDate(iso: string): string {
  if (ISO_DAY.test(iso)) return iso;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return isoOf(d);
}

// YYYY-MM-DD HH:mm of an ISO timestamp, in the browser's local time.
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${isoOf(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// «2026 оны 11-р сарын 30» for a YYYY-MM-DD day. A day that is not a real calendar day is returned unchanged.
export function formatDay(day: string): string {
  const m = ISO_DAY.exec(day);
  if (!m) return day;
  const year = +m[1];
  const month = +m[2];
  const date = +m[3];
  const check = new Date(year, month - 1, date);
  if (check.getFullYear() !== year || check.getMonth() !== month - 1 || check.getDate() !== date) return day;
  return `${year} оны ${month}-р сарын ${date}`;
}
