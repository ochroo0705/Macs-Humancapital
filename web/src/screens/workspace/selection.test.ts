import { describe, expect, it } from "vitest";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import {
  chooseAllMatching,
  cleanCell,
  copyHeaders,
  copyRows,
  countLabel,
  empty,
  headerState,
  moreOffered,
  rowKeys,
  setAll,
  toggle,
  tsvText,
  type Selection,
} from "./selection";

// Port of app/static/js/workspace.test.mjs (the four helpers) plus the selection state and the drawn-order rules.

type Cell = { text: string; label: string; numeric: boolean; after_number: boolean };

function cell(text: string): Cell {
  return { text, label: "", numeric: false, after_number: false };
}

function header(label: string) {
  return { name: label, label, sortable: true, numeric: false, after_number: false };
}

function flatPane(headers: string[], rows: string[][]): WorkspacePaneOut {
  return {
    headers: headers.map(header),
    rows: rows.map((r) => r.map(cell)),
    sections: [],
    group_label: "",
  } as unknown as WorkspacePaneOut;
}

function groupedPane(
  groupLabel: string,
  headers: string[],
  sections: { title: string; rows: string[][] }[],
): WorkspacePaneOut {
  return {
    headers: headers.map(header),
    rows: [],
    group_label: groupLabel,
    sections: sections.map((s) => ({
      title: s.title,
      count: s.rows.length,
      empty: s.rows.length === 0,
      rows: s.rows.map((r) => r.map(cell)),
    })),
  } as unknown as WorkspacePaneOut;
}

describe("cleanCell", () => {
  it("removes tabs and line breaks and trims", () => {
    expect(cleanCell("  a\tb\r\nc  ")).toBe("a b c");
    expect(cleanCell(null)).toBe("");
    expect(cleanCell(undefined)).toBe("");
    expect(cleanCell(12)).toBe("12");
  });

  it("makes a formula-like cell text with one single quote in front", () => {
    expect(cleanCell("=1+1")).toBe("'=1+1");
    expect(cleanCell(" =1")).toBe("'=1");
    expect(cleanCell("@x")).toBe("'@x");
    expect(cleanCell("-2")).toBe("'-2");
    expect(cleanCell("+5")).toBe("'+5");
    expect(cleanCell("\t=x")).toBe("'=x");
    expect(cleanCell("a=b")).toBe("a=b");
    expect(cleanCell("Aigerim")).toBe("Aigerim");
    expect(cleanCell("")).toBe("");
  });

  it("cleans first, then quotes: hidden whitespace cannot hide a formula start", () => {
    expect(cleanCell("\n=1+1")).toBe("'=1+1");
    expect(cleanCell(" =1+1")).toBe("'=1+1");
    expect(cleanCell("\t=x")).toBe("'=x");
    expect(cleanCell("\u00a0=1")).toBe("'=1");
    expect(cleanCell("\x1c=1")).toBe("'=1");
    expect(cleanCell("\ufeff+5")).toBe("'+5");
    expect(cleanCell("ok")).toBe("ok");
    expect(cleanCell("a=b")).toBe("a=b");
    expect(cleanCell("  ")).toBe("");
  });

  it("gives the same text as the Python copy_clean cases", () => {
    expect(cleanCell("=SUM(A1)")).toBe("'=SUM(A1)");
    expect(cleanCell("\t x \n")).toBe("x");
    expect(cleanCell(" y ")).toBe("y");
    expect(cleanCell("+1")).toBe("'+1");
    expect(cleanCell("@a")).toBe("'@a");
    expect(cleanCell("-")).toBe("'-");
  });

  it("keeps hostile text as plain text (no markup is touched)", () => {
    expect(cleanCell("<img src=x onerror=alert(1)>")).toBe("<img src=x onerror=alert(1)>");
  });
});

describe("tsvText", () => {
  it("writes the header line and one line per row", () => {
    expect(tsvText(["ID", "NAME"], [["1", "Aigerim"], ["2", "Bat\tX"]])).toBe("ID\tNAME\n1\tAigerim\n2\tBat X");
  });

  it("with no rows is the header alone", () => {
    expect(tsvText(["ID"], [])).toBe("ID");
  });
});

describe("countLabel", () => {
  it("says whether the count covers all matching rows", () => {
    expect(countLabel(3, false)).toBe("3 мөр сонгосон");
    expect(countLabel(250, true)).toBe("250 мөр сонгосон (бүгд)");
  });
});

describe("moreOffered", () => {
  it("needs the header box, a copy address, more rows than drawn and not all-mode yet", () => {
    expect(moreOffered(false, true, 100, 250, true)).toBe(true);
    expect(moreOffered(false, false, 100, 250, true)).toBe(false); // header box not ticked
    expect(moreOffered(false, true, 100, 100, true)).toBe(false); // every row is drawn already
    expect(moreOffered(true, true, 100, 250, true)).toBe(false); // already all rows
    expect(moreOffered(false, true, 100, 250, false)).toBe(false); // no server address
  });
});

describe("rowKeys", () => {
  it("gives r<i> for a flat pane", () => {
    expect(rowKeys(flatPane(["A"], [["1"], ["2"]]))).toEqual(["r0", "r1"]);
  });

  it("gives s<section>-<i> for a grouped pane, in drawn order", () => {
    const pane = groupedPane("Хэлтэс", ["A"], [
      { title: "Х1", rows: [["1"], ["2"]] },
      { title: "Х2", rows: [["3"]] },
    ]);
    expect(rowKeys(pane)).toEqual(["s0-0", "s0-1", "s1-0"]);
  });

  it("has no keys for zero rows", () => {
    expect(rowKeys(flatPane(["A"], []))).toEqual([]);
    expect(rowKeys(groupedPane("G", ["A"], [{ title: "Х", rows: [] }]))).toEqual([]);
  });
});

describe("copyHeaders", () => {
  it("puts the group label first when the pane is grouped", () => {
    expect(copyHeaders(groupedPane("Хэлтэс", ["ID", "Нэр"], [{ title: "Х", rows: [] }]))).toEqual([
      "Хэлтэс",
      "ID",
      "Нэр",
    ]);
  });

  it("is the header labels alone for a flat pane", () => {
    expect(copyHeaders(flatPane(["ID", "Нэр"], []))).toEqual(["ID", "Нэр"]);
  });
});

describe("copyRows", () => {
  it("follows the drawn order, not the pick order", () => {
    const pane = flatPane(["A"], [["a"], ["b"], ["c"]]);
    const picked = new Set(["r2", "r0"]);
    expect(copyRows(pane, picked)).toEqual([["a"], ["c"]]);
  });

  it("gives a grouped row its section title as the first value, in drawn order", () => {
    const pane = groupedPane("Хэлтэс", ["A"], [
      { title: "Х1", rows: [["1"], ["2"]] },
      { title: "Х2", rows: [["3"]] },
    ]);
    const picked = new Set(["s1-0", "s0-1"]);
    expect(copyRows(pane, picked)).toEqual([
      ["Х1", "2"],
      ["Х2", "3"],
    ]);
  });

  it("includes every ticked row of a folded group (folding is not an input)", () => {
    const pane = groupedPane("G", ["A"], [{ title: "Х1", rows: [["1"], ["2"]] }]);
    expect(copyRows(pane, new Set(["s0-0", "s0-1"]))).toEqual([
      ["Х1", "1"],
      ["Х1", "2"],
    ]);
  });
});

describe("selection state", () => {
  const keys = ["r0", "r1", "r2"];

  it("starts empty, not in all-mode", () => {
    expect(empty).toEqual({ picked: new Set(), all: false });
  });

  it("toggle adds and removes one key", () => {
    const on = toggle(empty, "r0");
    expect(on.picked.has("r0")).toBe(true);
    const off = toggle(on, "r0");
    expect(off.picked.has("r0")).toBe(false);
  });

  it("toggle leaves all-mode", () => {
    const sel: Selection = { picked: new Set(["r0"]), all: true };
    expect(toggle(sel, "r1").all).toBe(false);
  });

  it("setAll ticks or unticks the given keys and leaves all-mode", () => {
    const on = setAll({ picked: new Set(), all: true }, keys, true);
    expect([...on.picked].sort()).toEqual(keys);
    expect(on.all).toBe(false);
    const off = setAll(on, keys, false);
    expect(off.picked.size).toBe(0);
  });

  it("chooseAllMatching turns all-mode on and keeps the ticks", () => {
    const sel = chooseAllMatching({ picked: new Set(["r0"]), all: false });
    expect(sel.all).toBe(true);
    expect(sel.picked.has("r0")).toBe(true);
  });

  it("headerState is none, some or all", () => {
    expect(headerState(empty, keys)).toBe("none");
    expect(headerState(toggle(empty, "r0"), keys)).toBe("some");
    expect(headerState(setAll(empty, keys, true), keys)).toBe("all");
  });

  it("zero rows have no keys and header state none", () => {
    expect(headerState(empty, [])).toBe("none");
    expect(headerState({ picked: new Set(), all: true }, [])).toBe("none");
  });
});
