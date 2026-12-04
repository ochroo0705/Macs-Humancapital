import { describe, expect, it } from "vitest";
import {
  cleared,
  searchOf,
  specOf,
  viewOf,
  withColumns,
  withFilter,
  withGroup,
  withoutFilter,
  withSort,
  withView,
  type PaneSpec,
} from "./address";

// Golden strings: what app/assistant/ws_views.py _pairs + urlencode give for the same specs (order sort, f, cols, group,
// page). The first filter value holds "|", "&", "#", a space and Mongolian text.
const FIRST: PaneSpec = {
  columns: ["NAME", "DEPT"],
  filters: [{ column: "NAME", op: "contains", value: "a|b&c#d Бат" }],
  sort: [{ column: "NAME", dir: "asc" }],
  group: "",
};
const FIRST_SEARCH =
  "sort=NAME%3Aasc&f=NAME%7Ccontains%7Ca%7Cb%26c%23d+%D0%91%D0%B0%D1%82&cols=NAME%2CDEPT&page=0";

const SECOND: PaneSpec = {
  columns: [],
  filters: [{ column: "NOTE", op: "eq", value: "x&y#z|Монгол текст" }],
  sort: [],
  group: "DEPT",
};
const SECOND_SEARCH =
  "f=NOTE%7Ceq%7Cx%26y%23z%7C%D0%9C%D0%BE%D0%BD%D0%B3%D0%BE%D0%BB+%D1%82%D0%B5%D0%BA%D1%81%D1%82&group=DEPT&page=2";

const THIRD: PaneSpec = {
  columns: [],
  filters: [],
  sort: [
    { column: "DEPT", dir: "desc" },
    { column: "NAME", dir: "asc" },
  ],
  group: "",
};
const THIRD_SEARCH = "sort=DEPT%3Adesc&sort=NAME%3Aasc&page=5";

describe("searchOf", () => {
  it("matches Django's address for a sort, a filter with | & # and Mongolian text, and columns", () => {
    expect(searchOf(FIRST, 0)).toBe(FIRST_SEARCH);
  });

  it("matches Django's address for a filter and a group, on page 2", () => {
    expect(searchOf(SECOND, 2)).toBe(SECOND_SEARCH);
  });

  it("matches Django's address for two sort keys on page 5", () => {
    expect(searchOf(THIRD, 5)).toBe(THIRD_SEARCH);
  });

  it("writes page=0 for a cleared spec", () => {
    expect(searchOf(cleared())).toBe("page=0");
  });
});

describe("specOf", () => {
  it.each([
    ["first", FIRST],
    ["second", SECOND],
    ["third", THIRD],
  ])("round-trips the %s spec", (_name, spec) => {
    expect(specOf(searchOf(spec, 0))).toEqual(spec);
  });

  it("drops a leading ? and reads the values back", () => {
    expect(specOf("?" + FIRST_SEARCH)).toEqual(FIRST);
  });

  it("leaves out a sort without asc or desc and a filter with fewer than three parts", () => {
    expect(specOf("sort=NAME%3Aup&sort=DEPT%3Adesc&f=NAME%7Ceq&f=A%7Ceq%7Cx")).toEqual({
      columns: [],
      filters: [{ column: "A", op: "eq", value: "x" }],
      sort: [{ column: "DEPT", dir: "desc" }],
      group: "",
    });
  });
});

// Values with "+", "%", a space and a lone surrogate. Golden strings from Python's urlencode (quote_plus) over the same
// pairs Django's _pairs writes.
const PLUS: PaneSpec = {
  columns: [],
  filters: [{ column: "NAME", op: "eq", value: "1+2 50% a b" }],
  sort: [],
  group: "",
};
const PLUS_SEARCH = "f=NAME%7Ceq%7C1%2B2+50%25+a+b&page=0";

const MIXED: PaneSpec = {
  columns: ["A"],
  filters: [{ column: "NOTE", op: "contains", value: "100% + x+y%2B z" }],
  sort: [{ column: "NAME", dir: "asc" }],
  group: "DEPT",
};
const MIXED_SEARCH = "sort=NAME%3Aasc&f=NOTE%7Ccontains%7C100%25+%2B+x%2By%252B+z&cols=A&group=DEPT&page=1";

describe("values with + % and spaces", () => {
  it("encodes + and % the way Python's urlencode does", () => {
    expect(searchOf(PLUS, 0)).toBe(PLUS_SEARCH);
  });

  it("encodes a mixed value, with columns, group and page 1, as Python does", () => {
    expect(searchOf(MIXED, 1)).toBe(MIXED_SEARCH);
  });

  it("round-trips + % and spaces", () => {
    expect(specOf(searchOf(PLUS, 0))).toEqual(PLUS);
    expect(specOf(searchOf(MIXED, 1))).toEqual(MIXED);
  });

  it("reads a literal + in the address as a plus sign only when it is encoded as %2B", () => {
    expect(specOf("f=N%7Ceq%7Ca%2Bb").filters).toEqual([{ column: "N", op: "eq", value: "a+b" }]);
  });
});

describe("a lone surrogate", () => {
  it("is written as U+FFFD, as Python's replace handler gives it, and does not throw", () => {
    const spec: PaneSpec = {
      columns: [],
      filters: [{ column: "NOTE", op: "eq", value: "\uD800" }],
      sort: [],
      group: "",
    };
    expect(() => searchOf(spec, 0)).not.toThrow();
    expect(searchOf(spec, 0)).toBe("f=NOTE%7Ceq%7C%EF%BF%BD&page=0");
  });

  it("keeps a well-formed surrogate pair as it is", () => {
    const spec: PaneSpec = {
      columns: [],
      filters: [{ column: "NOTE", op: "eq", value: "😀" }],
      sort: [],
      group: "",
    };
    expect(searchOf(spec, 0)).toBe("f=NOTE%7Ceq%7C%F0%9F%98%80&page=0");
  });
});

describe("group", () => {
  it("the last group value wins, as Django's QueryDict.get does", () => {
    expect(specOf("group=A&group=B&page=0").group).toBe("B");
  });
});

describe("helpers", () => {
  it("a clicked sort replaces the sort list with COL:asc, then COL:desc", () => {
    const asc = withSort(cleared(), "NAME");
    expect(asc.sort).toEqual([{ column: "NAME", dir: "asc" }]);
    const desc = withSort(asc, "NAME");
    expect(desc.sort).toEqual([{ column: "NAME", dir: "desc" }]);
    expect(searchOf(desc)).toBe("sort=NAME%3Adesc&page=0");
  });

  it("a click on another column replaces the sort, it does not add to it", () => {
    const next = withSort(withSort(cleared(), "NAME"), "DEPT");
    expect(next.sort).toEqual([{ column: "DEPT", dir: "asc" }]);
  });

  it("withoutFilter(1) keeps the other filters in order", () => {
    let spec = cleared();
    spec = withFilter(spec, { column: "A", op: "eq", value: "1" });
    spec = withFilter(spec, { column: "B", op: "eq", value: "2" });
    spec = withFilter(spec, { column: "C", op: "gt", value: "3" });
    expect(withoutFilter(spec, 1).filters).toEqual([
      { column: "A", op: "eq", value: "1" },
      { column: "C", op: "gt", value: "3" },
    ]);
  });

  it("withColumns and withGroup set their part and leave the rest", () => {
    const spec = withGroup(withColumns(FIRST, ["DEPT"]), "");
    expect(spec.columns).toEqual(["DEPT"]);
    expect(spec.group).toBe("");
    expect(spec.sort).toEqual(FIRST.sort);
  });

  it("cleared() is the default spec", () => {
    expect(cleared()).toEqual({ columns: [], filters: [], sort: [], group: "" });
  });
});

describe("the view in the address", () => {
  it("test_view_of_defaults_to_chart", () => {
    expect(viewOf("")).toBe("chart");
    expect(viewOf("?page=0")).toBe("chart");
    expect(viewOf("view=chart")).toBe("chart");
    expect(viewOf("view=TABLE")).toBe("chart");
  });

  it("test_view_of_table_only_for_view_table", () => {
    expect(viewOf("view=table")).toBe("table");
    expect(viewOf("?sort=NAME%3Aasc&view=table&page=0")).toBe("table");
    expect(viewOf("view=table&view=chart")).toBe("chart");
  });

  it("test_with_view_table_adds_the_parameter_and_keeps_the_rest", () => {
    expect(withView("sort=NAME%3Aasc&page=2", "table")).toBe("sort=NAME%3Aasc&page=2&view=table");
    expect(withView("?f=NAME%7Ccontains%7Ca%2Bb&page=0", "table")).toBe(
      "f=NAME%7Ccontains%7Ca%2Bb&page=0&view=table",
    );
    expect(withView("", "table")).toBe("view=table");
  });

  it("test_with_view_chart_removes_it", () => {
    expect(withView("view=table&page=2", "chart")).toBe("page=2");
    expect(withView("view=table", "chart")).toBe("");
    expect(withView("page=2", "chart")).toBe("page=2");
  });

  it("test_search_of_round_trip_keeps_view_when_asked", () => {
    const search = withView(searchOf(FIRST, 1), "table");
    expect(viewOf(search)).toBe("table");
    expect(specOf(search)).toEqual(FIRST);
    expect(withView(search, "chart")).toBe(searchOf(FIRST, 1));
  });
});
