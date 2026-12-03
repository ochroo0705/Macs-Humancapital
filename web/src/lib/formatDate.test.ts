import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { formatDate, formatDateTime, formatDay } from "./formatDate";

const ENGLISH_MONTH = /January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec/;

describe("formatDate helpers", () => {
  const savedTz = process.env.TZ;

  beforeEach(() => {
    process.env.TZ = "Asia/Ulaanbaatar";
  });

  afterEach(() => {
    if (savedTz === undefined) delete process.env.TZ;
    else process.env.TZ = savedTz;
  });

  it("formatDateTime shows the browser's local time as YYYY-MM-DD HH:mm", () => {
    expect(formatDateTime("2026-11-30T12:05:00+08:00")).toBe("2026-11-30 12:05");
  });

  it("formatDateTime converts an offset time into the local zone", () => {
    // 04:05 UTC is 12:05 in Ulaanbaatar (UTC+8).
    expect(formatDateTime("2026-11-30T04:05:00Z")).toBe("2026-11-30 12:05");
  });

  it("formatDate gives YYYY-MM-DD and keeps a plain date as it is", () => {
    expect(formatDate("2026-11-30")).toBe("2026-11-30");
    expect(formatDate("2026-11-30T23:30:00Z")).toBe("2026-12-01");
  });

  it("formatDay writes the Mongolian day with «N-р сарын D», not a month name", () => {
    expect(formatDay("2026-11-30")).toBe("2026 оны 11-р сарын 30");
    expect(formatDay("2026-03-05")).toBe("2026 оны 3-р сарын 5");
  });

  it("returns an invalid input unchanged", () => {
    expect(formatDate("not a date")).toBe("not a date");
    expect(formatDateTime("not a date")).toBe("not a date");
    expect(formatDay("not a date")).toBe("not a date");
    expect(formatDay("2026-02-30")).toBe("2026-02-30");
  });

  it("no output has a.m., p.m. or an English month name", () => {
    const outputs = [
      formatDate("2026-11-30T12:05:00+08:00"),
      formatDateTime("2026-11-30T12:05:00+08:00"),
      formatDay("2026-11-30"),
    ];
    for (const text of outputs) {
      expect(text).not.toMatch(/a\.m\.|p\.m\./);
      expect(text).not.toMatch(ENGLISH_MONTH);
    }
  });
});
