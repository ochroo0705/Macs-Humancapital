// Pure helpers of the checklist template screen: the task rows the user edits, the reasons of the chosen kind, the
// values sent on save and where to scroll after a refused save. No React and no requests here.
import type { TemplateFormOut, TemplateValuesIn } from "../../../api/adminChecklists";

// What the screen sends on save. The server's row schema: the offset is a number, the reasons are strings.
export type SaveValues = TemplateValuesIn;

// One task row as the user edits it. `key` is a client-only row key (it keeps React's rows apart while rows move);
// the offset is text while it is typed, and becomes a number on save.
export type TaskDraft = {
  key: string;
  id: number | null;
  title: string;
  owner: string;
  due_offset_days: string;
  required: boolean;
};

// The whole template as the screen holds it before a save.
export type ChecklistDraft = {
  kind: string;
  name: string;
  is_default: boolean;
  active: boolean;
  reasons: string[];
  tasks: TaskDraft[];
};

// The fixed order of the template's own fields, for the scroll target after a refused save.
const FIELD_ORDER = ["kind", "name", "is_default", "active", "reasons"];

let keySequence = 0;

function nextKey(): string {
  keySequence += 1;
  return `row-${keySequence}`;
}

// A new, empty task row: owner unset, offset 0, required.
export function blankTask(): TaskDraft {
  return { key: nextKey(), id: null, title: "", owner: "", due_offset_days: "0", required: true };
}

// The task rows of a saved template, as drafts in the server's order.
export function draftsOf(form: TemplateFormOut): TaskDraft[] {
  return form.tasks.map((row) => ({
    key: nextKey(),
    id: row.id,
    title: row.title,
    owner: row.owner,
    due_offset_days: String(row.due_offset_days),
    required: row.required,
  }));
}

// Moves the row at `from` to `to`, both clamped to the list's ends. Returns a new list; the input is not changed.
export function moveTask<T>(rows: readonly T[], from: number, to: number): T[] {
  const next = [...rows];
  if (from < 0 || from >= next.length) return next;
  const target = Math.min(Math.max(to, 0), next.length - 1);
  const [row] = next.splice(from, 1);
  next.splice(target, 0, row);
  return next;
}

// Drops the row at `index`. The other rows keep their identity and keys.
export function removeTask<T>(rows: readonly T[], index: number): T[] {
  return rows.filter((_row, position) => position !== index);
}

// The reasons the chosen kind offers, as [value, label] pairs, in the form's order.
export function visibleReasons(form: TemplateFormOut, kind: string): [string, string][] {
  return (form.reason_choices[kind] ?? []).map((choice): [string, string] => [choice.value, choice.label]);
}

// The reasons that the chosen kind still offers. Used when the kind changes: a value of the other kind is dropped.
export function dropForeignReasons(reasons: string[], kind: string, form: TemplateFormOut): string[] {
  const offered = new Set(visibleReasons(form, kind).map(([value]) => value));
  return reasons.filter((reason) => offered.has(reason));
}

// A whole number, negative allowed, with surrounding spaces ignored.
const OFFSET_PATTERN = /^-?\d+$/;

// The checks the screen runs before a save, per task row: the offset must be a whole number, and the title must not be
// blank. Keys are `tasks.<i>.<field>` (the row's index on screen), so firstErrorTarget can scroll to the row. The page
// must run this first and refuse the save when it is not empty; valuesOf depends on that.
export function clientErrors(rows: TaskDraft[]): Record<string, string[]> {
  const errors: Record<string, string[]> = {};
  rows.forEach((row, index) => {
    if (!OFFSET_PATTERN.test(row.due_offset_days.trim())) {
      errors[`tasks.${index}.due_offset_days`] = ["Хугацаа бүхэл тоо байх ёстой."];
    }
    if (row.title.trim() === "") {
      errors[`tasks.${index}.title`] = ["Даалгаврын нэр хоосон байж болохгүй."];
    }
  });
  return errors;
}

// One row's offset as a number. The page runs clientErrors first, so only a valid offset reaches the server; a text
// that is not a whole number is sent as 0 here, so valuesOf never emits NaN.
function offsetOf(text: string): number {
  const trimmed = text.trim();
  return OFFSET_PATTERN.test(trimmed) ? Number(trimmed) : 0;
}

// The values sent on save: the header fields, the reasons, and the rows in the order the user sees them. Call
// clientErrors first and send nothing when it is not empty.
export function valuesOf(state: ChecklistDraft): SaveValues {
  return {
    kind: state.kind,
    name: state.name,
    is_default: state.is_default,
    active: state.active,
    reasons: [...state.reasons],
    tasks: state.tasks.map((row) => ({
      id: row.id,
      title: row.title,
      owner: row.owner,
      due_offset_days: offsetOf(row.due_offset_days),
      required: row.required,
    })),
  };
}

// The element to scroll to after a refused save, given the field errors (`field_errors` of the answer). The template's
// own fields come first, in FIELD_ORDER (then any other field name, in the order given); then the task rows by
// ascending index. A row's error is `task-<i>` (a bare `tasks` key counts as row 0); any other error is its field name.
export function firstErrorTarget(errors: Record<string, string[]>): string | null {
  const failing = (name: string) => (errors[name] ?? []).length > 0;
  const isTaskKey = (name: string) => name === "tasks" || name.startsWith("tasks.");
  const fixed = FIELD_ORDER.find(failing);
  if (fixed !== undefined) return fixed;
  const other = Object.keys(errors).find((name) => failing(name) && !isTaskKey(name));
  if (other !== undefined) return other;
  let first: number | null = null;
  for (const name of Object.keys(errors)) {
    const match = /^tasks(?:\.(\d+))?(?:\.|$)/.exec(name);
    if (match && failing(name)) {
      const index = match[1] === undefined ? 0 : Number(match[1]);
      if (first === null || index < first) first = index;
    }
  }
  return first === null ? null : `task-${first}`;
}
