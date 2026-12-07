import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// A React screen never sends the visitor into the Django site: no full page load of an address Django serves.
// Source files that still do are listed in ALLOWED, one per line, each with what replaces it. The list only shrinks:
// a file that no longer uses a Django hand-off must be removed from it, and a new file may not be added.
// P6 of the Django UI retirement deletes the helpers themselves and this list is empty by then.

const here = dirname(fileURLToPath(import.meta.url));
const srcRoot = join(here, "..");

// The helpers that build an address on the Django origin.
const HANDOFF = /\b(legacyOrigin|openLegacyEmployee|legacyReportAddress)\b/;

const ALLOWED: string[] = [
  "lib/AppLink.tsx", // defines the helpers; legacyOrigin() serves the /admin/ branch until P4
];

function isSkipped(name: string, relPath: string): boolean {
  if (name.endsWith(".test.ts") || name.endsWith(".test.tsx")) return true;
  if (name === "schema.d.ts") return true;
  if (relPath.split(sep).includes("__mocks__")) return true;
  return false;
}

function walk(dir: string, out: string[]): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      walk(full, out);
    } else if (entry.endsWith(".ts") || entry.endsWith(".tsx")) {
      out.push(full);
    }
  }
  return out;
}

function filesUsingHandoff(): string[] {
  const hits: string[] = [];
  for (const full of walk(srcRoot, [])) {
    const rel = relative(srcRoot, full);
    if (isSkipped(full.split(sep).pop() ?? "", rel)) continue;
    if (HANDOFF.test(readFileSync(full, "utf8"))) hits.push(rel.split(sep).join("/"));
  }
  return hits.sort();
}

// A raw full page load of a site address: `href="/x"` (also `href={`/x`}`), `location.href = ...`, `location.assign(...)`.
// /api/ and in-page `#` anchors are fine. Each file here keeps the listed lines and nothing else.
const RAW_LOAD =
  /href=(?:"\/(?!api\/)[^"]*"|\{`\/(?!api\/)|\{"\/(?!api\/))|location\.href\s*=[^=]|location\.assign\(/;
const RAW_ALLOWED: string[] = [
  "screens/orders/OrdersPage.tsx", // plain anchor to /reports/orders/, a ported page (full load, no router link)
  "screens/reports/SelectionBar.tsx", // fills the print pop-up window
  "api/client.ts", // the injectable redirect used after a 401 (goes to /login, a React page)
  "lib/AppLink.tsx", // the one place that may hand off (see ALLOWED above)
  "screens/workspace/ToolRow.tsx", // print link to the Django print page of a saved table; P5 item
];

function filesWithRawLoad(): string[] {
  const hits: string[] = [];
  for (const full of walk(srcRoot, [])) {
    const rel = relative(srcRoot, full);
    if (isSkipped(full.split(sep).pop() ?? "", rel)) continue;
    if (RAW_LOAD.test(readFileSync(full, "utf8"))) hits.push(rel.split(sep).join("/"));
  }
  return hits.sort();
}

describe("no raw page load of a site address", () => {
  it("only the listed files load a site address with a plain anchor or location", () => {
    expect(filesWithRawLoad().filter((file) => !RAW_ALLOWED.includes(file))).toEqual([]);
  });
});

describe("no hand-off into the Django site", () => {
  it("only the files on the allow-list use a Django hand-off helper", () => {
    const extra = filesUsingHandoff().filter((file) => !ALLOWED.includes(file));
    expect(extra).toEqual([]);
  });

  it("every file on the allow-list still uses one (the list only shrinks)", () => {
    const used = filesUsingHandoff();
    const stale = ALLOWED.filter((file) => !used.includes(file));
    expect(stale).toEqual([]);
  });
});
