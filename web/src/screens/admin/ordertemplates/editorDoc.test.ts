// Port of app/static/js/order_template_editor.test.mjs (the converters and the field lookup), plus the size list,
// the dirty check and the field lookup's own cases.
import { describe, expect, it } from "vitest";
import {
  fieldIndex,
  fromEditorJson,
  isDirty,
  sizeOptions,
  toEditorJson,
  type EditorDoc,
  type FieldInfo,
  type PmDoc,
} from "./editorDoc";

// An EditorDoc (the shape of app/employees/services/order_template_editor.py): a centred bold paragraph, a blank
// paragraph, and a paragraph with two field chips and text between them.
const doc: EditorDoc = {
  paragraphs: [
    { align: "center", bold: true, italic: false, size: 14, show_if: null, numbered: false, parts: [{ text: "ТУШААЛ" }] },
    { align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [] },
    {
      align: "justify",
      bold: false,
      italic: true,
      size: 11,
      show_if: null,
      numbered: false,
      parts: [
        { text: "Ажилтан " },
        { field: "employee_full_name" },
        { text: " ажлаас гарсантай холбогдуулан, " },
        { field: "order_date" },
        { text: " өдрөөс эхлэн." },
      ],
    },
  ],
};

describe("editorDoc converters", () => {
  it("fromEditorJson(toEditorJson(doc)) gives back the same doc", () => {
    expect(fromEditorJson(toEditorJson(doc))).toEqual(doc);
  });

  it("toEditorJson writes a ProseMirror doc with paragraph and field nodes", () => {
    const json = toEditorJson(doc);
    expect(json.type).toBe("doc");
    expect(json.content[0].type).toBe("paragraph");
    expect(json.content[0].attrs).toEqual({ align: "center", bold: true, italic: false, size: 14, numbered: false, showIf: null });
    const chip = json.content[2].content?.[1];
    expect(chip).toEqual({ type: "field", attrs: { name: "employee_full_name" } });
  });

  it("toEditorJson of a size null paragraph has no size attribute", () => {
    const json = toEditorJson({
      paragraphs: [{ align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "x" }] }],
    });
    expect(Object.prototype.hasOwnProperty.call(json.content[0].attrs, "size")).toBe(false);
  });

  it("an unknown align falls back to left in fromEditorJson", () => {
    const json: PmDoc = {
      type: "doc",
      content: [
        {
          type: "paragraph",
          attrs: { align: "middle", bold: false, italic: false, size: null },
          content: [{ type: "text", text: "a" }],
        },
      ],
    };
    expect(fromEditorJson(json).paragraphs[0].align).toBe("left");
  });

  it("an empty paragraph (no parts) round trips to parts []", () => {
    const blank: EditorDoc = {
      paragraphs: [{ align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [] }],
    };
    const json = toEditorJson(blank);
    expect(json.content[0].content).toBeUndefined();
    const back = fromEditorJson(json);
    expect(back.paragraphs[0].parts).toEqual([]);
    expect(back).toEqual(blank);
  });

  it("text with leading and trailing spaces is preserved", () => {
    const spaced: EditorDoc = {
      paragraphs: [{ align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "  Тушаал  " }] }],
    };
    const back = fromEditorJson(toEditorJson(spaced));
    expect(back.paragraphs[0].parts[0]).toEqual({ text: "  Тушаал  " });
    expect(back).toEqual(spaced);
  });

  it("two chips side by side round trip with no text between them", () => {
    const adjacent: EditorDoc = {
      paragraphs: [
        {
          align: "right",
          bold: false,
          italic: false,
          size: 12,
          show_if: null,
          numbered: false,
          parts: [{ field: "employee_full_name" }, { field: "order_date" }],
        },
      ],
    };
    expect(fromEditorJson(toEditorJson(adjacent))).toEqual(adjacent);
  });

  it("special characters and Cyrillic text round trip unchanged", () => {
    const text = '<b>Ажилтан</b> & "Өгөгдөл" \'тест\' < > &amp; Ү ө';
    const special: EditorDoc = {
      paragraphs: [
        {
          align: "left",
          bold: false,
          italic: false,
          size: null,
          show_if: null,
          numbered: false,
          parts: [{ text }, { field: "order_date" }, { text: ` ${text}` }],
        },
      ],
    };
    const json = toEditorJson(special);
    expect(json.content[0].content?.[0]).toEqual({ type: "text", text });
    expect(fromEditorJson(json)).toEqual(special);
  });

  it("a field node without attrs is dropped instead of throwing", () => {
    const json = {
      type: "doc",
      content: [
        {
          type: "paragraph",
          attrs: { align: "left", bold: false, italic: false, size: null },
          content: [{ type: "field" }, { type: "text", text: "a" }],
        },
      ],
    } as unknown as PmDoc;
    expect(fromEditorJson(json).paragraphs[0].parts).toEqual([{ text: "a" }]);
  });

  it("a numbered, conditional paragraph survives the round trip", () => {
    const item: EditorDoc = {
      paragraphs: [
        { align: "left", bold: false, italic: false, size: null, show_if: "salary", numbered: true, parts: [{ text: "Цалин" }] },
      ],
    };
    const json = toEditorJson(item);
    expect(json.content[0].attrs).toMatchObject({ numbered: true, showIf: "salary" });
    expect(fromEditorJson(json)).toEqual(item);
  });
});

describe("fieldIndex", () => {
  it("a field named constructor is found only when the list holds it", () => {
    const map = fieldIndex([{ name: "constructor", label: "Х", meaning: "", for_this_type: true }]);
    expect(map.get("constructor")?.label).toBe("Х");
    expect(fieldIndex([]).get("constructor")).toBeUndefined();
    expect(fieldIndex([]).get("toString")).toBeUndefined();
    expect(fieldIndex([{ name: "toString", label: "", meaning: "", for_this_type: false }]).get("hasOwnProperty")).toBeUndefined();
  });

  it("keys the list by name and ignores entries without a name", () => {
    const list: FieldInfo[] = [
      { name: "order_date", label: "Огноо", meaning: "", for_this_type: true },
      { name: "", label: "x", meaning: "", for_this_type: true },
    ];
    const map = fieldIndex(list);
    expect(map.size).toBe(1);
    expect(map.get("order_date")?.label).toBe("Огноо");
  });
});

describe("sizeOptions", () => {
  it("is the plain 10 to 18 list when the current size is on it or missing", () => {
    expect(sizeOptions(12)).toEqual([10, 11, 12, 13, 14, 15, 16, 17, 18]);
    expect(sizeOptions(null)).toEqual([10, 11, 12, 13, 14, 15, 16, 17, 18]);
  });

  it("places an off-list stored size in numeric order", () => {
    expect(sizeOptions(21)).toEqual([10, 11, 12, 13, 14, 15, 16, 17, 18, 21]);
    expect(sizeOptions(9)).toEqual([9, 10, 11, 12, 13, 14, 15, 16, 17, 18]);
  });
});

describe("isDirty", () => {
  it("is false for equal docs and true after a text change", () => {
    const copy = fromEditorJson(toEditorJson(doc));
    expect(isDirty(doc, copy)).toBe(false);
    const changed = fromEditorJson(toEditorJson(doc));
    changed.paragraphs[0].parts = [{ text: "ТУШААЛ!" }];
    expect(isDirty(doc, changed)).toBe(true);
  });

  it("is false when the only difference is a dropped empty text part", () => {
    const a: EditorDoc = {
      paragraphs: [{ align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "" }, { text: "a" }] }],
    };
    const b: EditorDoc = {
      paragraphs: [{ align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "a" }] }],
    };
    expect(isDirty(a, b)).toBe(false);
  });
});
