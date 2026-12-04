// The build manifest written to dist/build.json. The gateway reads it to pick a build for each tenant:
// a build is served when its minApiVersion <= the tenant apiVersion.
// Used only by vite.config.ts at build time (node APIs); the app itself never imports this module.
import { createHash } from "node:crypto";
import { readdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

export interface BuildManifest {
  hash: string;
  minApiVersion: number;
  built_at: string; // UTC, ISO 8601
}

export function buildManifest(hash: string, minApiVersion: number, builtAt: string): BuildManifest {
  return { hash, minApiVersion, built_at: builtAt };
}

// Reads hcMinApiVersion from the parsed package.json. Throws when it is missing or not a positive integer,
// so a build never starts with a value the gateway cannot use.
export function readMinApiVersion(pkg: unknown): number {
  const value = typeof pkg === "object" && pkg !== null ? (pkg as Record<string, unknown>).hcMinApiVersion : undefined;
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    throw new Error(
      `web/package.json field "hcMinApiVersion" must be a positive integer (for example 1); found ${JSON.stringify(value)}`,
    );
  }
  return value;
}

// Short hash of the asset file names. The order of the input does not matter.
export function hashAssetNames(names: string[]): string {
  return createHash("sha256").update([...names].sort().join("\n")).digest("hex").slice(0, 12);
}

// Writes dist/build.json. A missing assets folder counts as an empty list.
export function writeBuildManifest(distDir: string, minApiVersion: number, now: Date): BuildManifest {
  let assetNames: string[] = [];
  try {
    assetNames = readdirSync(resolve(distDir, "assets"));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
  const manifest = buildManifest(hashAssetNames(assetNames), minApiVersion, now.toISOString());
  writeFileSync(resolve(distDir, "build.json"), JSON.stringify(manifest, null, 2) + "\n", "utf-8");
  return manifest;
}
