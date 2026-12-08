import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// The path list (`PORTED`), its helper (`isPorted`) and the manifest plugin (`ported.json`) were deleted in P6 of the
// Django UI retirement: the router alone decides which paths the React app serves. This guard keeps them from coming
// back. No file under src/ or in vite.config.ts may name them, so the allow-list is empty.

const here = dirname(fileURLToPath(import.meta.url));
const srcRoot = join(here, "..");
const webRoot = join(srcRoot, "..");

const PORTED_NAME = /PORTED|ported\.json|vite-plugin-ported|lib\/ported|isPorted\(/;

const ALLOWED: string[] = [];

function isSkipped(name: string): boolean {
  return name === "noPortedImports.test.ts";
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

function filesNamingPorted(): string[] {
  const hits: string[] = [];
  for (const full of walk(srcRoot, [])) {
    const rel = relative(srcRoot, full).split(sep).join("/");
    if (isSkipped(full.split(sep).pop() ?? "")) continue;
    if (PORTED_NAME.test(readFileSync(full, "utf8"))) hits.push(rel);
  }
  if (PORTED_NAME.test(readFileSync(join(webRoot, "vite.config.ts"), "utf8"))) hits.push("../vite.config.ts");
  return hits.sort();
}

describe("no file names the deleted path list or its helper", () => {
  it("no file under src/ or vite.config.ts mentions PORTED, ported.json, vite-plugin-ported, lib/ported or isPorted(", () => {
    const extra = filesNamingPorted().filter((file) => !ALLOWED.includes(file));
    expect(extra).toEqual([]);
  });
});
