import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  buildManifest,
  hashAssetNames,
  readMinApiVersion,
  writeBuildManifest,
} from "./buildInfo";

describe("buildManifest", () => {
  it("returns hash, minApiVersion and built_at", () => {
    expect(buildManifest("abc123def456", 1, "2026-12-03T10:00:00.000Z")).toEqual({
      hash: "abc123def456",
      minApiVersion: 1,
      built_at: "2026-12-03T10:00:00.000Z",
    });
  });

  it("keeps the minimum API version as a number", () => {
    expect(buildManifest("h", 7, "2026-12-03T00:00:00.000Z").minApiVersion).toBe(7);
  });
});

describe("readMinApiVersion", () => {
  it("accepts a positive integer", () => {
    expect(readMinApiVersion({ hcMinApiVersion: 1 })).toBe(1);
  });

  it.each([
    ["missing field", {}],
    ["undefined", { hcMinApiVersion: undefined }],
    ["string", { hcMinApiVersion: "1" }],
    ["fraction", { hcMinApiVersion: 1.5 }],
    ["zero", { hcMinApiVersion: 0 }],
    ["negative", { hcMinApiVersion: -2 }],
    ["not an object", null],
  ])("throws on %s", (_label, pkg) => {
    expect(() => readMinApiVersion(pkg)).toThrow(/hcMinApiVersion/);
  });
});

describe("hashAssetNames", () => {
  it("is the same regardless of input order", () => {
    expect(hashAssetNames(["b.js", "a.css", "c.js"])).toBe(hashAssetNames(["c.js", "b.js", "a.css"]));
  });

  it("differs for different names", () => {
    expect(hashAssetNames(["main-abc.js"])).not.toBe(hashAssetNames(["main-xyz.js"]));
  });

  it("returns 12 hex characters, also for an empty list", () => {
    expect(hashAssetNames(["a.js"])).toMatch(/^[0-9a-f]{12}$/);
    expect(hashAssetNames([])).toMatch(/^[0-9a-f]{12}$/);
  });
});

describe("writeBuildManifest", () => {
  let dir: string;

  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "build-info-"));
  });

  afterEach(() => {
    rmSync(dir, { recursive: true, force: true });
  });

  it("writes build.json from the asset names in dist/assets", () => {
    mkdirSync(join(dir, "assets"));
    writeFileSync(join(dir, "assets", "main-1.js"), "x");
    writeFileSync(join(dir, "assets", "style-2.css"), "y");

    writeBuildManifest(dir, 1, new Date("2026-12-03T10:00:00.000Z"));

    const written = JSON.parse(readFileSync(join(dir, "build.json"), "utf-8"));
    expect(written).toEqual({
      hash: hashAssetNames(["main-1.js", "style-2.css"]),
      minApiVersion: 1,
      built_at: "2026-12-03T10:00:00.000Z",
    });
  });

  it("handles a missing assets folder by hashing an empty list", () => {
    writeBuildManifest(dir, 1, new Date("2026-12-03T10:00:00.000Z"));

    expect(existsSync(join(dir, "build.json"))).toBe(true);
    const written = JSON.parse(readFileSync(join(dir, "build.json"), "utf-8"));
    expect(written.hash).toBe(hashAssetNames([]));
    expect(written.minApiVersion).toBe(1);
  });
});
