// The self-form's values and the pure rules around them. No React here: the reducer is a plain function.
// Ported from app/static/js/selfform_apply.js (the helpers and their tests) and the answer shape of
// app/employees/selfform/answers.py: person and contact are flat, education and family are lists of rows.
import type { components } from "../api/schema";

export type ApplyFieldOut = components["schemas"]["ApplyFieldOut"];
export type ApplyPageOut = components["schemas"]["ApplyPageOut"];

export type Row = Record<string, string>;
export type RowSection = "education" | "family";

export type FormValues = {
  person: Record<string, string>;
  contact: Record<string, string>;
  education: Row[];
  family: Row[];
};

export type Answers = {
  person: Record<string, string>;
  education: Row[];
  family: Row[];
  contact: Record<string, string>;
};

export type FormAction =
  | { type: "set"; path: string; value: string }
  | { type: "addRow"; section: RowSection; row: Row }
  | { type: "removeRow"; section: RowSection; index: number }
  | { type: "replaceAll"; values: FormValues };

// The last part of an answers_path: person.register_no -> register_no, education.0.org_name -> org_name.
export function keyOf(answersPath: string): string {
  const parts = answersPath.split(".");
  return parts[parts.length - 1] ?? answersPath;
}

function valuesOf(fields: ApplyFieldOut[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const field of fields) out[keyOf(field.answers_path)] = field.value;
  return out;
}

export function rowOf(fields: ApplyFieldOut[]): Row {
  return valuesOf(fields);
}

// A new row with every input empty, from a template row's fields.
export function blankRow(fields: ApplyFieldOut[]): Row {
  const out: Row = {};
  for (const field of fields) out[keyOf(field.answers_path)] = "";
  return out;
}

// The form as the server's page shows it: the stored answers, one row per stored row.
export function initialValues(page: ApplyPageOut): FormValues {
  return {
    person: valuesOf(page.person_fields),
    contact: valuesOf(page.contact_fields),
    education: page.education_rows.map((row) => rowOf(row.fields)),
    family: page.family_rows.map((row) => rowOf(row.fields)),
  };
}

function setPath(state: FormValues, path: string, value: string): FormValues {
  const [head, second, third, extra] = path.split(".");
  if (extra !== undefined || second === undefined) return state;
  if (head === "person" && third === undefined) return { ...state, person: { ...state.person, [second]: value } };
  if (head === "contact" && third === undefined) return { ...state, contact: { ...state.contact, [second]: value } };
  if ((head === "education" || head === "family") && third !== undefined && /^\d+$/.test(second)) {
    const index = Number(second);
    const rows = state[head];
    if (index >= rows.length) return state;
    const updated = rows.map((row, i) => (i === index ? { ...row, [third]: value } : row));
    return head === "education" ? { ...state, education: updated } : { ...state, family: updated };
  }
  return state;
}

export function reducer(state: FormValues, action: FormAction): FormValues {
  switch (action.type) {
    case "set":
      return setPath(state, action.path, action.value);
    case "addRow":
      return action.section === "education"
        ? { ...state, education: [...state.education, action.row] }
        : { ...state, family: [...state.family, action.row] };
    case "removeRow": {
      const keep = (_row: Row, i: number) => i !== action.index;
      return action.section === "education"
        ? { ...state, education: state.education.filter(keep) }
        : { ...state, family: state.family.filter(keep) };
    }
    case "replaceAll":
      return action.values;
  }
}

function isBlankRow(row: Row): boolean {
  return Object.values(row).every((value) => value.trim() === "");
}

// The answers the server takes: blank rows are left out (as postform._rows does), the order is kept.
export function toAnswers(values: FormValues): Answers {
  return {
    person: { ...values.person },
    education: values.education.filter((row) => !isBlankRow(row)),
    family: values.family.filter((row) => !isBlankRow(row)),
    contact: { ...values.contact },
  };
}

// The next row index: one more than the highest in use, 0 when there are none.
export function nextRowIndex(indices: number[]): number {
  let max = -1;
  for (const index of indices) {
    if (index > max) max = index;
  }
  return max + 1;
}

export function canAddRow(count: number, max: number): boolean {
  return count < max;
}

// The on-screen index of the k-th non-blank row: the server numbers only the rows it receives (toAnswers drops blank
// ones), so its error keys count from there. -1 when there is no such row.
export function screenIndexOf(rows: Row[], k: number): number {
  let seen = -1;
  for (let i = 0; i < rows.length; i++) {
    if (isBlankRow(rows[i])) continue;
    seen++;
    if (seen === k) return i;
  }
  return -1;
}

const ROW_PATH = /^(education|family)\.(\d+)\.(.+)$/;

// Server error keys (education.N.x, family.N.x) rewritten to the on-screen row indices the values were sent from.
// A key whose row is not found keeps its server path, so it shows nowhere rather than on the wrong row.
export function errorsOnScreen(errors: Record<string, string[]>, values: FormValues): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [path, messages] of Object.entries(errors)) {
    let key = path;
    const match = ROW_PATH.exec(path);
    if (match) {
      const rows = match[1] === "education" ? values.education : values.family;
      const index = screenIndexOf(rows, Number(match[2]));
      if (index >= 0) key = `${match[1]}.${index}.${match[3]}`;
    }
    out[key] = [...(out[key] ?? []), ...messages];
  }
  return out;
}

// Send is enabled only when both ticks are on.
export function sendEnabled(agreed: boolean | undefined, consent: boolean | undefined): boolean {
  return Boolean(agreed && consent);
}

const LEFT_OUT_OF_DRAFT = ["photo", "agreed_correct", "consent"];

// A copy of the fields with the photo and both ticks left out: a draft never carries them.
export function draftOnly(fields: Record<string, unknown>): Record<string, unknown> {
  const out = { ...fields };
  for (const name of LEFT_OUT_OF_DRAFT) delete out[name];
  return out;
}

export type SummaryFields = {
  person: ApplyFieldOut[];
  education: ApplyFieldOut[];
  family: ApplyFieldOut[];
  contact: ApplyFieldOut[];
};

export type SummaryGroup = { title: string; items: { label: string; value: string }[] };

// The step and block titles of the form, copied from apply.html.
export const PERSON_TITLE = "Хувийн мэдээлэл";
const EDUCATION_TITLE = "Боловсрол";
const FAMILY_TITLE = "Гэр бүлийн гишүүн";
const CONTACT_TITLE = "Яаралтай үед холбогдох хүн";

function itemsOf(record: Record<string, string>, fields: ApplyFieldOut[]): SummaryGroup["items"] {
  const items: SummaryGroup["items"] = [];
  for (const field of fields) {
    const raw = (record[keyOf(field.answers_path)] ?? "").trim();
    if (!raw) continue;
    const choice = field.choices?.find((option) => option.value === raw);
    items.push({ label: field.label, value: choice ? choice.label : raw });
  }
  return items;
}

// The typed values for the send step: one group per block, empty values left out, a choice shown by its label.
// Rows are numbered by their place in the list, blank ones included (as the desktop form numbers them).
export function summaryOf(values: FormValues, fields: SummaryFields): SummaryGroup[] {
  const groups: SummaryGroup[] = [];
  const person = itemsOf(values.person, fields.person);
  if (person.length) groups.push({ title: PERSON_TITLE, items: person });
  values.education.forEach((row, i) => {
    const items = itemsOf(row, fields.education);
    if (items.length) groups.push({ title: `${EDUCATION_TITLE} ${i + 1}`, items });
  });
  values.family.forEach((row, i) => {
    const items = itemsOf(row, fields.family);
    if (items.length) groups.push({ title: `${FAMILY_TITLE} ${i + 1}`, items });
  });
  const contact = itemsOf(values.contact, fields.contact);
  if (contact.length) groups.push({ title: CONTACT_TITLE, items: contact });
  return groups;
}
