import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// Photos and the company logo are served by the API (/api/v1/employees/<pk>/photo, /api/v1/company/logo).
// No screen may build or hard-code a /media URL, so this test fails when any non-test source contains "/media/".

const here = dirname(fileURLToPath(import.meta.url));
const srcRoot = join(here, "..");

const FORBIDDEN = "/media/";

function isSkipped(name: string, relPath: string): boolean {
  if (name.endsWith(".test.ts") || name.endsWith(".test.tsx")) return true;
  if (/\.(setup|test-setup|tests-setup)\.(ts|tsx)$/.test(name)) return true;
  if (/^(setupTests|test-setup|testSetup|vitest\.setup)\.(ts|tsx)$/.test(name)) return true;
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

describe("no hard-coded /media URLs in web sources", () => {
  it("no non-test .ts/.tsx source under web/src contains /media/", () => {
    const files = walk(srcRoot, []);
    const failures: string[] = [];
    for (const file of files) {
      const rel = relative(srcRoot, file);
      const name = file.split(/[\\/]/).pop() ?? file;
      if (isSkipped(name, rel)) continue;
      const text = readFileSync(file, "utf-8");
      if (text.includes(FORBIDDEN)) {
        failures.push(`"${rel}" contains "${FORBIDDEN}" (use /api/v1/employees/<pk>/photo or /api/v1/company/logo)`);
      }
    }
    expect(failures, failures.join("\n")).toEqual([]);
  });
});
