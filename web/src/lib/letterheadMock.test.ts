// The cases of app/static/js/letterhead_preview.test.mjs (the node tests of the classic script), ported to vitest.
import { describe, expect, it } from "vitest";
import { expandLines, mockStyle } from "./letterheadMock";

describe("mockStyle", () => {
  it("defaults are left logo, left text, medium logo, no rule", () => {
    const s = mockStyle({});
    expect(s.place).toBe("left");
    expect(s.textAlign).toBe("left");
    expect(s.logoSize).toBe("medium");
    expect(s.rule).toBe(false);
    expect(s.showLogo).toBe(true);
    expect(s.showText).toBe(true);
  });

  it("logo widths are 20, 30 and 45 mm on a 210 mm page", () => {
    expect(mockStyle({ logo_size: "small" }).logoWidthPct).toBe(9.5);
    expect(mockStyle({ logo_size: "medium" }).logoWidthPct).toBe(14.3);
    expect(mockStyle({ logo_size: "large" }).logoWidthPct).toBe(21.4);
  });

  it("logo only hides the text", () => {
    const s = mockStyle({ logo_place: "logo_only", rule: true });
    expect(s.place).toBe("logo_only");
    expect(s.showText).toBe(false);
    expect(s.showLogo).toBe(true);
    expect(s.rule).toBe(true);
  });

  it("classes name the place, alignment, size and rule", () => {
    const s = mockStyle({ logo_place: "top", text_align: "center", logo_size: "large", rule: true });
    expect(s.classes).toEqual(["lh-mock", "lh-place-top", "lh-align-center", "lh-size-large", "lh-rule"]);
  });

  it("an unknown place falls back to left, keeps a known size and adds the rule class", () => {
    const s = mockStyle({ logo_place: "bogus", logo_size: "large", rule: true });
    expect(s.place).toBe("left");
    expect(s.logoWidthPct).toBe(21.4);
    expect(s.classes).toContain("lh-rule");
  });

  it("unknown values fall back to the defaults, never to raw input", () => {
    const s = mockStyle({
      logo_place: "<script>",
      text_align: "justify",
      logo_size: "huge",
      rule: "on" as unknown as boolean,
    });
    expect(s.place).toBe("left");
    expect(s.textAlign).toBe("left");
    expect(s.logoSize).toBe("medium");
    expect(s.rule).toBe(false);
  });

  it("a missing argument gives the defaults", () => {
    expect(mockStyle().place).toBe("left");
  });

  it("a null argument gives the defaults, as the script's values || {} does", () => {
    expect(mockStyle(null).place).toBe("left");
    expect(mockStyle(null).logoSize).toBe("medium");
  });
});

describe("expandLines", () => {
  it("replaces the company and director tokens and drops empty lines", () => {
    const lines = expandLines("{company_name}\n\n  Захирал: {director_name}  \nУлаанбаатар", "MACS ХХК", "Б.Бат");
    expect(lines).toEqual(["MACS ХХК", "Захирал: Б.Бат", "Улаанбаатар"]);
  });

  it("with no names keeps the rest of the line", () => {
    expect(expandLines("{company_name} тел: 7711", "", "")).toEqual(["тел: 7711"]);
  });

  it("drops a line that is only a token when its name is empty", () => {
    expect(expandLines("{director_name}\nА", "Нэр", "")).toEqual(["А"]);
  });

  it("handles CRLF line ends", () => {
    expect(expandLines("{company_name}\r\n\r\nБ", "Нэр", "Дорж")).toEqual(["Нэр", "Б"]);
  });

  it("takes the names in the order given, not from any other source", () => {
    expect(expandLines("{company_name}\n{director_name}\nА", "Нэр", "Дорж")).toEqual(["Нэр", "Дорж", "А"]);
  });
});
