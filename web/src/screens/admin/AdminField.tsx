import type { ReactNode } from "react";
import type { AdminFieldOut } from "../../api/adminPanel";
import { formatDateTime } from "../../lib/formatDate";
import { BOXED } from "../../widgets/FormFields";
import { Checkbox } from "../../widgets/Checkbox";
import { DatePicker } from "../../widgets/DatePicker";
import { Select } from "../../widgets/Select";

// One box of the admin form (/admin-app/:slug/new/ and /admin-app/:slug/:pk/). The control is drawn by the kind the
// server sends; a read-only box, and a datetime (always read-only here), is plain text. The label gets " *" when the
// field is required, the help text and the errors sit under the box, and an error marks the box aria-invalid and is
// linked to it with aria-describedby. Every control is at least 44 px high (min-h-11, docs/UI_RULES.md touch targets).
// The value is text in every case: a checkbox is "true" or "false", a choice is its option value.
// Select and DatePicker keep their own look; the caller passes their box classes (their className replaces the default
// box classes) with min-h-11 added, so the widgets themselves are unchanged.

const BOOL_TRUE = "Тийм";
const BOOL_FALSE = "Үгүй";
const EMPTY_TEXT = "—";

export interface AdminFieldProps {
  field: AdminFieldOut;
  value: string;
  // The messages the last save gave this box (a refused save), shown in red under it.
  error?: string[];
  onChange: (value: string) => void;
}

const TEXT_INPUT = `${BOXED} min-h-11`;
const MONO_TEXTAREA = `${BOXED} min-h-11 font-mono`;
// The Select and DatePicker boxes: their default look (Select's FIELD, DatePicker's FIELD) plus the 44 px height.
const SELECT_BOX = "w-full rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm min-h-11";
const DATE_BOX = "w-full rounded-lg border border-slate-300 py-2 pl-3 pr-9 text-sm min-h-11";

function plainText(field: AdminFieldOut, value: string): string {
  if (field.kind === "datetime") return value === "" ? EMPTY_TEXT : formatDateTime(value);
  if (field.kind === "checkbox") return value === "true" ? BOOL_TRUE : BOOL_FALSE;
  if (field.kind === "choice") {
    const choice = field.choices.find((option) => option.value === value);
    return choice ? choice.label : value === "" ? EMPTY_TEXT : value;
  }
  return value === "" ? EMPTY_TEXT : value;
}

export function AdminField({ field, value, error = [], onChange }: AdminFieldProps) {
  const id = `admin-field-${field.name}`;
  const labelId = `${id}-label`;
  const errorId = `${id}-error`;
  const hasError = error.length > 0;
  const invalid = hasError || undefined;
  const describedBy = hasError ? errorId : undefined;
  const label = field.label + (field.required ? " *" : "");
  const locked = field.readonly || field.kind === "datetime";

  let control: ReactNode;
  if (locked) {
    // Read-only text: the label is a span named by id, so the value paragraph is labelled without a <label for>.
    control = (
      <p aria-labelledby={labelId} className="min-h-11 py-2 text-sm text-slate-800">
        {plainText(field, value)}
      </p>
    );
  } else if (field.kind === "checkbox") {
    // The check box draws its own label (and its row is at least 44 px high), so no separate label is drawn.
    control = (
      <Checkbox
        id={id}
        checked={value === "true"}
        onChange={(next) => onChange(next ? "true" : "false")}
        label={label}
      />
    );
  } else if (field.kind === "choice") {
    control = (
      <Select
        id={id}
        name={field.name}
        value={value}
        onChange={onChange}
        options={field.choices.map((choice) => ({ value: choice.value, label: choice.label }))}
        required={field.required}
        invalid={invalid}
        describedBy={describedBy}
        className={SELECT_BOX}
      />
    );
  } else if (field.kind === "date") {
    control = (
      <DatePicker
        id={id}
        name={field.name}
        value={value}
        onChange={onChange}
        required={field.required}
        invalid={invalid}
        describedBy={describedBy}
        className={DATE_BOX}
      />
    );
  } else if (field.kind === "textarea") {
    control = (
      <textarea
        id={id}
        name={field.name}
        rows={4}
        required={field.required}
        value={value}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
        className={TEXT_INPUT}
      />
    );
  } else if (field.kind === "json") {
    control = (
      <textarea
        id={id}
        name={field.name}
        rows={6}
        required={field.required}
        value={value}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        spellCheck={false}
        onChange={(event) => onChange(event.target.value)}
        className={MONO_TEXTAREA}
      />
    );
  } else {
    // text, email and number: one box. A number box shows the numeric keypad; the server reads the digits.
    control = (
      <input
        id={id}
        name={field.name}
        type={field.kind === "email" ? "email" : "text"}
        inputMode={field.kind === "number" ? "numeric" : undefined}
        required={field.required}
        value={value}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
        className={TEXT_INPUT}
      />
    );
  }

  return (
    <div className="block text-sm">
      {locked ? (
        <span id={labelId} className="block">
          {field.label}
        </span>
      ) : field.kind === "checkbox" ? null : (
        <label htmlFor={id} className="block">
          {field.label}
          {field.required ? " *" : null}
        </label>
      )}
      <div className="mt-1">{control}</div>
      {field.help ? <span className="mt-1 block text-xs text-slate-500">{field.help}</span> : null}
      {hasError ? (
        <div id={errorId}>
          {error.map((message, index) => (
            <span key={index} className="block text-xs text-red-600">
              {message}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}
