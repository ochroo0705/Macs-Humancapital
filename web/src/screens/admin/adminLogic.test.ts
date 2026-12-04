import { describe, expect, it } from "vitest";
import { cellText, pageParams } from "./adminLogic";

describe("pageParams", () => {
  it("takes the search text and the page from the address", () => {
    expect(pageParams(new URLSearchParams("?q=ban&page=3"))).toEqual({ q: "ban", page: 3 });
  });

  it("defaults to an empty search on page 1", () => {
    expect(pageParams(new URLSearchParams(""))).toEqual({ q: "", page: 1 });
  });

  it("never goes below page 1", () => {
    expect(pageParams(new URLSearchParams("page=0")).page).toBe(1);
    expect(pageParams(new URLSearchParams("page=-2")).page).toBe(1);
  });

  it("treats a non-numeric page as page 1", () => {
    expect(pageParams(new URLSearchParams("page=abc")).page).toBe(1);
    expect(pageParams(new URLSearchParams("page=2x")).page).toBe(1);
  });
});

describe("cellText", () => {
  it("formats a date cell as YYYY-MM-DD", () => {
    expect(cellText({ kind: "date" }, "2026-11-30T09:05:00")).toBe("2026-11-30");
  });

  it("formats a datetime cell as YYYY-MM-DD HH:mm", () => {
    expect(cellText({ kind: "datetime" }, "2026-11-30T09:05:00")).toBe("2026-11-30 09:05");
  });

  it("returns every other cell as it is", () => {
    expect(cellText({ kind: "text" }, "2026-11-30T09:05:00")).toBe("2026-11-30T09:05:00");
    expect(cellText({ kind: "number" }, "12")).toBe("12");
  });
});
