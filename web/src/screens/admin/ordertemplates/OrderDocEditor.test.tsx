// The order template editor: the Tiptap page, the field chips and the formatting toolbar. Tiptap needs a few layout
// calls that jsdom does not have (ProseMirror asks for rects); they are stubbed here, not in the global setup.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createRef } from "react";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { EditorDoc, FieldInfo } from "./editorDoc";
import { OrderDocEditor, type OrderDocEditorHandle } from "./OrderDocEditor";

const FIELDS: FieldInfo[] = [
  { name: "full_name", label: "Овог нэр", meaning: "Ажилтны бүтэн нэр", for_this_type: true },
  { name: "salary", label: "Цалин", meaning: "Сарын цалин", for_this_type: false },
];

const DOC: EditorDoc = {
  paragraphs: [
    { align: "center", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "Тушаал" }] },
    {
      align: "left",
      bold: false,
      italic: false,
      size: null,
      show_if: null,
      numbered: false,
      parts: [{ text: "Нэр: " }, { field: "full_name" }],
    },
  ],
};

function onePara(extra: Partial<EditorDoc["paragraphs"][number]>): EditorDoc {
  return {
    paragraphs: [
      { align: "left", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "x" }], ...extra },
    ],
  };
}

const realCreateRange = document.createRange;
beforeAll(() => {
  const rect = { x: 0, y: 0, top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0, toJSON: () => ({}) };
  const rects = Object.assign([], { item: () => null }) as unknown as DOMRectList;
  document.createRange = () =>
    ({
      setStart: () => {},
      setEnd: () => {},
      collapse: () => {},
      selectNodeContents: () => {},
      commonAncestorContainer: document.body,
      getClientRects: () => rects,
      getBoundingClientRect: () => rect,
    }) as unknown as Range;
  Range.prototype.getClientRects = () => rects;
  Range.prototype.getBoundingClientRect = () => rect as DOMRect;
  Element.prototype.getClientRects = () => rects;
  if (!Element.prototype.getBoundingClientRect) {
    Element.prototype.getBoundingClientRect = () => rect as DOMRect;
  }
});

afterAll(() => {
  document.createRange = realCreateRange;
});

afterEach(() => {
  cleanup();
});

type Props = { doc?: EditorDoc | null; fields?: FieldInfo[]; canChange?: boolean };

// Renders the editor and waits until Tiptap has built it (it is created after the first render).
async function renderEditor(props: Props = {}) {
  const ref = createRef<OrderDocEditorHandle>();
  const onChange = vi.fn();
  const doc = props.doc === undefined ? DOC : props.doc;
  const view = render(
    <OrderDocEditor
      ref={ref}
      doc={doc}
      fields={props.fields ?? FIELDS}
      canChange={props.canChange ?? true}
      onChange={onChange}
    />,
  );
  await waitFor(() => expect(ref.current).not.toBeNull());
  await waitFor(() => expect(view.container.querySelector(".ProseMirror")).not.toBeNull());
  return { ref, onChange, ...view };
}

describe("OrderDocEditor", () => {
  it("renders the stored paragraphs in the page", async () => {
    const { container } = await renderEditor();
    const paras = container.querySelectorAll(".ProseMirror p");
    expect(paras).toHaveLength(2);
    expect(paras[0].textContent).toBe("Тушаал");
    expect(paras[0].getAttribute("data-align")).toBe("center");
    expect(paras[1].textContent).toContain("Нэр:");
  });

  it("draws a field part as a chip with the field's short label", async () => {
    const { container } = await renderEditor();
    const chip = container.querySelector('span[data-field="full_name"]') as HTMLElement;
    expect(chip).not.toBeNull();
    expect(chip.className).toContain("ote-chip");
    expect(chip.className).not.toContain("ote-chip--warn");
    expect(chip.textContent).toBe("Овог нэр");
    expect(chip.title).toBe("Ажилтны бүтэн нэр");
  });

  it("flags an unknown field and a field that does not fill for this type", async () => {
    const { container } = await renderEditor({
      doc: onePara({ parts: [{ field: "ghost" }, { field: "salary" }] }),
    });
    const ghost = container.querySelector('span[data-field="ghost"]') as HTMLElement;
    expect(ghost.className).toContain("ote-chip--warn");
    expect(ghost.textContent).toBe("ghost");
    expect(ghost.title).toBe("Энэ төрөлд хоосон гарна");

    const salary = container.querySelector('span[data-field="salary"]') as HTMLElement;
    expect(salary.className).toContain("ote-chip--warn");
    expect(salary.title).toBe("Энэ төрөлд хоосон гарна. Сарын цалин");
  });

  it("clicking Bold on the cursor paragraph sets bold in getDoc()", async () => {
    const { ref, onChange } = await renderEditor();
    fireEvent.click(screen.getByRole("button", { name: "Тод" }));
    expect(ref.current?.getDoc().paragraphs[0].bold).toBe(true);
    expect(onChange).toHaveBeenCalled();
    expect(onChange.mock.calls.at(-1)?.[0].paragraphs[0].bold).toBe(true);
  });

  it("the Bold button reads pressed when the cursor is in a bold paragraph", async () => {
    await renderEditor({ doc: onePara({ bold: true }) });
    expect(screen.getByRole("button", { name: "Тод" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Налуу" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("the size select shows an off-list stored size as an extra option", async () => {
    await renderEditor({ doc: onePara({ size: 21 }) });
    const select = screen.getByRole("combobox", { name: "Фонтын хэмжээ" }) as HTMLSelectElement;
    const values = within(select).getAllByRole("option").map((o) => (o as HTMLOptionElement).value);
    expect(values).toEqual(["", "10", "11", "12", "13", "14", "15", "16", "17", "18", "21"]);
    expect(select.value).toBe("21");
  });

  it("insertField adds a field part at the cursor and reports the document", async () => {
    const { ref, onChange } = await renderEditor();
    act(() => {
      ref.current?.insertField("salary");
    });
    expect(onChange).toHaveBeenCalled();
    const last = onChange.mock.calls.at(-1)?.[0] as EditorDoc;
    const parts = last.paragraphs.flatMap((p) => p.parts);
    expect(parts).toContainEqual({ field: "salary" });
  });

  it("undo reverts a formatting change", async () => {
    const { ref } = await renderEditor();
    fireEvent.click(screen.getByRole("button", { name: "Тод" }));
    expect(ref.current?.getDoc().paragraphs[0].bold).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Буцаах" }));
    expect(ref.current?.getDoc().paragraphs[0].bold).toBe(false);
  });

  it("does not report a change on the first render", async () => {
    const { onChange } = await renderEditor();
    expect(onChange).not.toHaveBeenCalled();
  });

  it("an empty document opens with one empty paragraph", async () => {
    const { ref } = await renderEditor({ doc: { paragraphs: [] } });
    const out = ref.current?.getDoc();
    expect(out?.paragraphs).toHaveLength(1);
    expect(out?.paragraphs[0].parts).toEqual([]);
  });

  it("read-only hides the toolbar and the page is not editable", async () => {
    const { container } = await renderEditor({ canChange: false });
    expect(screen.queryByRole("toolbar", { name: "Формат" })).toBeNull();
    const page = container.querySelector(".ProseMirror") as HTMLElement;
    expect(page.getAttribute("contenteditable")).toBe("false");
  });

  it("read-only also applies when there is no document", async () => {
    const { container } = await renderEditor({ doc: null });
    expect(screen.queryByRole("toolbar", { name: "Формат" })).toBeNull();
    expect(container.querySelector(".ProseMirror")?.getAttribute("contenteditable")).toBe("false");
  });

  it("show_if naming a missing field leaves the show-if select on «Үргэлж харуулах»", async () => {
    await renderEditor({ doc: onePara({ show_if: "ghost" }) });
    const select = screen.getByRole("combobox", { name: "Харуулах нөхцөл" }) as HTMLSelectElement;
    expect(select.value).toBe("");
    expect(within(select).getByRole("option", { name: "Үргэлж харуулах" })).toBeTruthy();
  });

  it("show_if naming a field of the list selects that field", async () => {
    await renderEditor({ doc: onePara({ show_if: "salary" }) });
    const select = screen.getByRole("combobox", { name: "Харуулах нөхцөл" }) as HTMLSelectElement;
    expect(select.value).toBe("salary");
    expect(within(select).getByRole("option", { name: "Зөвхөн «Цалин» утгатай үед" })).toBeTruthy();
  });
});
