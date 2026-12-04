// Pure helpers of the review list (no React, no request).
import { describe, expect, it } from "vitest";
import { doneWord, filterQuery, filtersOf, pruneToPage, resultLine, rowHref, toggleId } from "./reviewLogic";

describe("toggleId", () => {
  it("adds an id that is not ticked and removes one that is, without changing the given set", () => {
    const before = new Set([4]);
    const added = toggleId(before, 9);
    expect([...added].sort()).toEqual([4, 9]);
    expect([...toggleId(added, 4)]).toEqual([9]);
    expect([...before]).toEqual([4]);
  });
});

describe("pruneToPage", () => {
  it("drops ids that are not on the page", () => {
    const kept = pruneToPage(new Set([4, 7, 9]), [{ id: 4 }, { id: 9 }]);
    expect([...kept].sort()).toEqual([4, 9]);
  });
});

describe("resultLine", () => {
  it("prints the done and skipped counts in the house words", () => {
    expect(resultLine("зөвшөөрлөө", { done: 2, skipped: 1, refused: [] })).toBe("2 зөвшөөрлөө, 1 алгаслаа");
  });

  it("prints the refused reasons after the counts", () => {
    const line = resultLine("зөвшөөрлөө", { done: 1, skipped: 1, refused: ["Өөрийн санал зөвшөөрөгдөхгүй."] });
    expect(line).toContain("1 зөвшөөрлөө, 1 алгаслаа");
    expect(line).toContain("Өөрийн санал зөвшөөрөгдөхгүй.");
  });
});

describe("doneWord", () => {
  it("gives the Django success word of each action, and the label when there is none", () => {
    expect(doneWord("approve", "Зөвшөөрөх")).toBe("зөвшөөрлөө");
    expect(doneWord("reject", "Татгалзах")).toBe("татгалзлаа");
    expect(doneWord("unknown", "Тэмдэг")).toBe("Тэмдэг");
  });
});

describe("filterQuery", () => {
  it("writes the non-empty filters as f.<name>=<value>, sorted by name", () => {
    expect(filterQuery({ status: "PROPOSED", entry: "", active: "true" })).toBe("f.active=true&f.status=PROPOSED");
  });

  it("is empty when no filter holds a value", () => {
    expect(filterQuery({ status: "" })).toBe("");
  });
});

describe("filtersOf", () => {
  it("reads the f.<name> parameters of the address by name, dropping empty ones", () => {
    const search = new URLSearchParams("q=ban&page=2&f.status=PROPOSED&f.entry=");
    expect(filtersOf(search)).toEqual({ status: "PROPOSED" });
  });
});

describe("rowHref", () => {
  it("opens the correction form for a help-examples row and nothing for other lists", () => {
    expect(rowHref("help-examples", 5)).toBe("/admin-app/help-examples/5/");
    expect(rowHref("verified-queries", 5)).toBeNull();
  });
});
