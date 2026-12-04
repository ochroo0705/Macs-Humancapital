// The order template editor's document: the converters between the server's EditorDoc (the shape of
// app/employees/services/order_template_editor.py) and the Tiptap (ProseMirror) JSON the editor shows. A port of
// app/static/js/order_template_editor.js; the behaviour is the same, the types are new.

export const ALIGNS = ["left", "center", "right", "justify"] as const;
export type Align = (typeof ALIGNS)[number];

// The font sizes offered in the toolbar (pt). A stored size outside this list is still shown (sizeOptions).
export const SIZES: readonly number[] = [10, 11, 12, 13, 14, 15, 16, 17, 18];

// One run of a paragraph: plain text, or a field chip (the field's name).
export type EditorPart = { text: string } | { field: string };

export type EditorParagraph = {
  align: Align;
  bold: boolean;
  italic: boolean;
  size: number | null;
  show_if: string | null;
  numbered: boolean;
  parts: EditorPart[];
};

export type EditorDoc = { paragraphs: EditorParagraph[] };

// A ProseMirror node as Tiptap reads and writes it. Attributes are open: the paragraph and field nodes define theirs.
export type PmNode = {
  type: string;
  attrs?: Record<string, unknown>;
  content?: PmNode[];
  text?: string;
};

export type PmDoc = { type: "doc"; content: PmNode[] };

// One field of the help list, as the server sends it. `for_this_type` is false for a field that does not fill for
// this order type (still offered, flagged). `group` is set on the grouped list only.
export type FieldInfo = {
  name: string;
  label: string;
  meaning: string;
  for_this_type: boolean;
  group?: string;
};

// EditorDoc -> ProseMirror JSON. A null size writes no size attribute; an empty paragraph has no content.
export function toEditorJson(doc: EditorDoc): PmDoc {
  const paragraphs = doc?.paragraphs ?? [];
  return {
    type: "doc",
    content: paragraphs.map((p) => {
      const attrs: Record<string, unknown> = {
        align: (ALIGNS as readonly string[]).includes(p.align) ? p.align : "left",
        bold: !!p.bold,
        italic: !!p.italic,
        numbered: !!p.numbered,
        showIf: typeof p.show_if === "string" && p.show_if ? p.show_if : null,
      };
      if (p.size !== null && p.size !== undefined) attrs.size = p.size;
      const node: PmNode = { type: "paragraph", attrs };
      const content = (p.parts ?? []).map(partToNode).filter((n): n is PmNode => n !== null);
      if (content.length) node.content = content;
      return node;
    }),
  };
}

// ProseMirror JSON -> EditorDoc. An unknown align becomes "left"; a missing size becomes null.
export function fromEditorJson(json: PmDoc): EditorDoc {
  const content = json && Array.isArray(json.content) ? json.content : [];
  const paragraphs: EditorParagraph[] = [];
  content.forEach((node) => {
    if (!node || node.type !== "paragraph") return;
    const a = node.attrs ?? {};
    paragraphs.push({
      align: (ALIGNS as readonly string[]).includes(a.align as string) ? (a.align as Align) : "left",
      bold: a.bold === true,
      italic: a.italic === true,
      size: typeof a.size === "number" ? a.size : null,
      show_if: typeof a.showIf === "string" && a.showIf ? a.showIf : null,
      numbered: a.numbered === true,
      parts: (node.content ?? []).map(nodeToPart).filter((p): p is EditorPart => p !== null),
    });
  });
  return { paragraphs };
}

// A part to a node. An empty text part has no node (as in the JS original).
function partToNode(part: EditorPart): PmNode | null {
  if (part && "field" in part) return { type: "field", attrs: { name: part.field } };
  if (part && "text" in part && part.text !== "") return { type: "text", text: part.text };
  return null;
}

// A node to a part. A field node without a name is dropped.
function nodeToPart(node: PmNode): EditorPart | null {
  if (node && node.type === "text") return { text: node.text ?? "" };
  if (node && node.type === "field" && node.attrs && typeof node.attrs.name === "string") {
    return { field: node.attrs.name };
  }
  return null;
}

// The field list by name. A Map, so a name such as "constructor" finds nothing unless the list holds it.
// For a repeated name the last entry wins (as in the JS original). Entries without a name are skipped.
export function fieldIndex(list: readonly FieldInfo[]): Map<string, FieldInfo> {
  const map = new Map<string, FieldInfo>();
  (list ?? []).forEach((f) => {
    if (f && f.name) map.set(f.name, f);
  });
  return map;
}

// The sizes to offer for a paragraph whose stored size is `current`: the plain list, with an off-list stored size
// added in numeric order (so a stored 21 sits after 18 and the select shows the real size).
export function sizeOptions(current: number | null): number[] {
  const sizes = [...SIZES];
  if (current !== null && current !== undefined && !sizes.includes(current)) {
    sizes.push(current);
    sizes.sort((x, y) => x - y);
  }
  return sizes;
}

// Whether two documents differ, compared after normalising both (so an empty text part or an unknown align does
// not count as a change). Used by the unsaved-changes guard.
export function isDirty(a: EditorDoc, b: EditorDoc): boolean {
  return JSON.stringify(normalise(a)) !== JSON.stringify(normalise(b));
}

function normalise(doc: EditorDoc): EditorDoc {
  return fromEditorJson(toEditorJson(doc));
}
