// The order template page: a Tiptap editor on a sheet of white paper, with a formatting toolbar and field chips.
// The document is the server's EditorDoc (editorDoc.ts); a port of app/static/js/order_template_editor.js.
import { Node, mergeAttributes } from "@tiptap/core";
import { Document } from "@tiptap/extension-document";
import { History } from "@tiptap/extension-history";
import { Paragraph } from "@tiptap/extension-paragraph";
import { Text } from "@tiptap/extension-text";
import { EditorContent, useEditor, type Editor } from "@tiptap/react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import {
  ALIGNS,
  fieldIndex,
  fromEditorJson,
  sizeOptions,
  toEditorJson,
  type Align,
  type EditorDoc,
  type FieldInfo,
  type PmDoc,
} from "./editorDoc";
import "./orderDocEditor.css";

export type OrderDocEditorHandle = {
  insertField: (name: string) => void;
  getDoc: () => EditorDoc;
};

type Props = {
  doc: EditorDoc | null;
  fields: FieldInfo[];
  canChange: boolean;
  onChange: (doc: EditorDoc) => void;
};

const ALIGN_LABELS: Record<Align, string> = { left: "Зүүн", center: "Төвд", right: "Баруун", justify: "Тэгшлэх" };
const WARN_TITLE = "Энэ төрөлд хоосон гарна";
const NUMBERED_TITLE = "Дугаарласан зүйл (өмнөх зүйлсээс үргэлжилнэ)";

type ParaAttrs = {
  align: Align;
  bold: boolean;
  italic: boolean;
  size: number | null;
  numbered: boolean;
  showIf: string | null;
};
const DEFAULT_ATTRS: ParaAttrs = { align: "left", bold: false, italic: false, size: null, numbered: false, showIf: null };

const TOOL_BUTTON =
  "min-h-11 min-w-11 rounded-md border border-transparent px-2 text-sm text-slate-800 hover:border-slate-400 aria-pressed:border-slate-800 aria-pressed:bg-slate-800 aria-pressed:text-white";

// The paragraph's style as the PDF draws it: one alignment, bold, italic, size in pt.
function paragraphStyle(a: ParaAttrs): string {
  let style = `text-align:${(ALIGNS as readonly string[]).includes(a.align) ? a.align : "left"};`;
  if (a.bold) style += "font-weight:700;";
  if (a.italic) style += "font-style:italic;";
  if (a.size) style += `font-size:${a.size}pt;`;
  return style;
}

// The paragraph and chip nodes. Built once per editor: a chip reads the field list through `fields`, which the
// component keeps current.
function createExtensions(fields: { current: Map<string, FieldInfo> }) {
  const ParagraphNode = Paragraph.extend({
    addAttributes() {
      return {
        align: { default: "left", rendered: false },
        bold: { default: false, rendered: false },
        italic: { default: false, rendered: false },
        size: { default: null, rendered: false },
        numbered: { default: false, rendered: false },
        showIf: { default: null, rendered: false },
      };
    },
    renderHTML({ node, HTMLAttributes }) {
      const a = node.attrs as ParaAttrs;
      const shown: Record<string, string> = { "data-align": a.align, style: paragraphStyle(a) };
      if (a.numbered) shown["data-numbered"] = "true";
      if (a.showIf) {
        const info = fields.current.get(a.showIf);
        shown["data-show-if"] = a.showIf;
        shown["data-show-if-label"] = info?.label || a.showIf;
      }
      return ["p", mergeAttributes(HTMLAttributes, shown), 0];
    },
  });

  const FieldNode = Node.create({
    name: "field",
    group: "inline",
    inline: true,
    atom: true,
    selectable: true,
    addAttributes() {
      return { name: { default: null } };
    },
    parseHTML() {
      return [
        {
          tag: "span[data-field]",
          getAttrs: (node) => ({ name: (node as HTMLElement).getAttribute("data-field") }),
        },
      ];
    },
    renderHTML({ node, HTMLAttributes }) {
      const name = (node.attrs.name as string | null) ?? "";
      const info = fields.current.get(name);
      const warn = !info || !info.for_this_type;
      // The chip shows its short label; the warning and the long meaning go in the tooltip.
      const hint = [warn ? WARN_TITLE : "", info?.meaning ?? ""].filter(Boolean).join(". ");
      const attrs: Record<string, string> = {
        "data-field": name,
        class: warn ? "ote-chip ote-chip--warn" : "ote-chip",
      };
      if (hint) attrs.title = hint;
      return ["span", mergeAttributes(HTMLAttributes, attrs), info?.label || name];
    },
  });

  return [Document, ParagraphNode, Text, FieldNode, History];
}

// The document as the editor starts with it: an empty document gets one empty paragraph (a ProseMirror doc needs one).
function startContent(doc: EditorDoc | null): PmDoc {
  const json = toEditorJson(doc ?? { paragraphs: [] });
  if (json.content.length === 0) {
    json.content = [{ type: "paragraph", attrs: { ...DEFAULT_ATTRS } }];
  }
  return json;
}

// The attributes of the paragraph the cursor is in (the defaults when there is none).
function activeAttrs(editor: Editor): ParaAttrs {
  const parent = editor.state.selection.$from.parent;
  if (parent.type.name !== "paragraph") return DEFAULT_ATTRS;
  const a = parent.attrs;
  return {
    align: (ALIGNS as readonly string[]).includes(a.align) ? (a.align as Align) : "left",
    bold: a.bold === true,
    italic: a.italic === true,
    size: typeof a.size === "number" ? a.size : null,
    numbered: a.numbered === true,
    showIf: typeof a.showIf === "string" && a.showIf ? a.showIf : null,
  };
}

function sameAttrs(x: ParaAttrs, y: ParaAttrs): boolean {
  return (
    x.align === y.align &&
    x.bold === y.bold &&
    x.italic === y.italic &&
    x.size === y.size &&
    x.numbered === y.numbered &&
    x.showIf === y.showIf
  );
}

// Sets attributes on every paragraph the selection touches, in one transaction (as the JS original does).
function setParagraphAttrs(editor: Editor, attrs: Partial<ParaAttrs>) {
  const { state } = editor;
  const tr = state.tr;
  state.doc.nodesBetween(state.selection.from, state.selection.to, (node, pos) => {
    if (node.type.name === "paragraph") {
      tr.setNodeMarkup(pos, undefined, { ...node.attrs, ...attrs });
    }
  });
  editor.view.dispatch(tr);
}

export const OrderDocEditor = forwardRef<OrderDocEditorHandle, Props>(function OrderDocEditor(
  { doc, fields, canChange, onChange },
  ref,
) {
  const readOnly = !canChange || !doc;
  const fieldMap = fieldIndex(fields);
  const fieldsRef = useRef(fieldMap);
  fieldsRef.current = fieldMap;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  // Built once: Tiptap creates the editor once, so the extensions and the first content are kept for its life.
  const [extensions] = useState(() => createExtensions(fieldsRef));
  const [content] = useState(() => startContent(doc));

  const editor = useEditor({
    extensions,
    content,
    editable: !readOnly,
    immediatelyRender: false,
    onUpdate({ editor: e }) {
      onChangeRef.current(fromEditorJson(e.getJSON() as unknown as PmDoc));
    },
  });

  // A read-only page stays read-only when the right changes. setEditable without emitUpdate: no change is reported.
  useEffect(() => {
    editor?.setEditable(!readOnly, false);
  }, [editor, readOnly]);

  // The toolbar follows the paragraph under the cursor: read on creation and on every transaction (as the JS original).
  const [active, setActive] = useState<ParaAttrs>(DEFAULT_ATTRS);
  useEffect(() => {
    if (!editor) return;
    const sync = () => {
      const next = activeAttrs(editor);
      setActive((prev) => (sameAttrs(prev, next) ? prev : next));
    };
    sync();
    editor.on("transaction", sync);
    return () => {
      editor.off("transaction", sync);
    };
  }, [editor]);

  useImperativeHandle(
    ref,
    () => ({
      insertField(name: string) {
        if (!editor || readOnly) return;
        editor.chain().focus().insertContent({ type: "field", attrs: { name } }).run();
      },
      getDoc() {
        return editor ? fromEditorJson(editor.getJSON() as unknown as PmDoc) : (doc ?? { paragraphs: [] });
      },
    }),
    [editor, readOnly, doc],
  );

  const sizeValue = active.size ? String(active.size) : "";
  const showIfValue = active.showIf && fieldMap.has(active.showIf) ? active.showIf : "";

  // A toolbar button: the mousedown is cancelled so a click keeps the text selection in the page.
  const toolButton = (label: string, title: string, onClick: () => void, pressed?: boolean) => (
    <button
      key={title}
      type="button"
      title={title}
      aria-label={title}
      aria-pressed={pressed}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className={TOOL_BUTTON}
    >
      {label}
    </button>
  );

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200">
      {readOnly ? null : (
        <div
          role="toolbar"
          aria-label="Формат"
          className="flex flex-wrap items-center gap-1 border-b border-slate-200 bg-surface p-1.5"
        >
          {toolButton("B", "Тод", () => editor && setParagraphAttrs(editor, { bold: !active.bold }), active.bold)}
          {toolButton("I", "Налуу", () => editor && setParagraphAttrs(editor, { italic: !active.italic }), active.italic)}
          <select
            aria-label="Фонтын хэмжээ"
            title="Фонтын хэмжээ"
            value={sizeValue}
            onChange={(e) =>
              editor && setParagraphAttrs(editor, { size: e.target.value === "" ? null : Number(e.target.value) })
            }
            className="min-h-11 rounded-md border border-slate-300 bg-surface px-1.5 text-sm text-slate-800"
          >
            <option value="">Үндсэн</option>
            {sizeOptions(active.size).map((s) => (
              <option key={s} value={String(s)}>
                {s}
              </option>
            ))}
          </select>
          {ALIGNS.map((align) =>
            toolButton(
              ALIGN_LABELS[align],
              ALIGN_LABELS[align],
              () => editor && setParagraphAttrs(editor, { align }),
              active.align === align,
            ),
          )}
          {toolButton(
            "1.",
            NUMBERED_TITLE,
            () => editor && setParagraphAttrs(editor, { numbered: !active.numbered }),
            active.numbered,
          )}
          <select
            aria-label="Харуулах нөхцөл"
            title="Энэ мөрийг хэзээ харуулах"
            value={showIfValue}
            onChange={(e) => editor && setParagraphAttrs(editor, { showIf: e.target.value === "" ? null : e.target.value })}
            className="min-h-11 max-w-64 rounded-md border border-slate-300 bg-surface px-1.5 text-sm text-slate-800"
          >
            <option value="">Үргэлж харуулах</option>
            {fields.map((f) => (
              <option key={f.name} value={f.name}>
                {`Зөвхөн «${f.label || f.name}» утгатай үед`}
              </option>
            ))}
          </select>
          {toolButton("↶", "Буцаах", () => editor?.commands.undo())}
          {toolButton("↷", "Сэргээх", () => editor?.commands.redo())}
        </div>
      )}
      <EditorContent editor={editor} className="ote-page min-h-[22rem] bg-white px-6 py-8 font-sans text-[11pt] leading-relaxed text-[#111]" />
    </div>
  );
});
