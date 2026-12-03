// Shared answers for the order template page tests: the list, a template page, the save and upload answers and a
// PDF. The server shapes are the ones in web/src/api/schema.d.ts (OrderTemplateListOut, OrderTemplateEditorPageOut).
import type { EditorDoc, FieldInfo } from "./editorDoc";

export const LIST_ANSWER = {
  can_change: true,
  rows: [
    {
      id: 3,
      order_type: 1,
      label: "Ажилд авах",
      source: "Анхдагч (стандарт)",
      needed: true,
      letterhead: true,
      updated_at: "2026-12-01T10:00:00+08:00",
    },
    {
      id: 4,
      order_type: 2,
      label: "Ажлаас гарах",
      source: "Өөрийн файл",
      needed: false,
      letterhead: false,
      updated_at: "2026-11-20T09:00:00+08:00",
    },
  ],
};

export const DOC: EditorDoc = {
  paragraphs: [
    { align: "center", bold: true, italic: false, size: 14, show_if: null, numbered: false, parts: [{ text: "ТУШААЛ" }] },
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

export const EDITED_DOC: EditorDoc = {
  paragraphs: [
    { align: "right", bold: false, italic: false, size: null, show_if: null, numbered: false, parts: [{ text: "Шинэ мөр" }] },
  ],
};

export const FIELDS: FieldInfo[] = [
  { name: "full_name", label: "Овог нэр", meaning: "Ажилтны бүтэн нэр", for_this_type: true },
  { name: "salary", label: "Цалин", meaning: "Сарын цалин", for_this_type: false },
];

export const UPDATED_AT = "2026-12-01T10:00:00+08:00";
export const NEW_UPDATED_AT = "2026-12-03T11:30:00+08:00";

// A template page as the server answers it. Override any field for the case under test.
export function pageAnswer(overrides: Record<string, unknown> = {}) {
  return {
    id: 3,
    label: "Ажилд авах",
    doc: DOC,
    fields: FIELDS,
    panel_groups: [{ group: "Ажилд орох", items: [FIELDS[0]] }],
    other_fields: [FIELDS[1]],
    updated_at: UPDATED_AT,
    can_change: true,
    show_letterhead: true,
    uses_starter: true,
    letterhead: {
      logo_place: "left",
      text_align: "center",
      logo_size: "medium",
      rule: true,
      lines: ["MACS ХХК", "Захирал Д. Бат"],
    },
    employee_choices: [{ pk: 7, label: "Бат Оюун" }],
    ...overrides,
  };
}

export function saveAnswer(overrides: Record<string, unknown> = {}) {
  return { ok: true, updated_at: NEW_UPDATED_AT, errors: [], stale: false, ...overrides };
}

// A small PDF answer for the preview.
export function pdfResponse(status = 200): Response {
  return new Response("%PDF-1.4", {
    status,
    headers: { "Content-Type": "application/pdf" },
  });
}

export async function jsonBody(request: Request): Promise<Record<string, unknown>> {
  const text = await request.text();
  return text ? (JSON.parse(text) as Record<string, unknown>) : {};
}
