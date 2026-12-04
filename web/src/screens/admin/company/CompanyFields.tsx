import type { ReactNode } from "react";
import type { CompanyField, CompanyValues } from "../../../api/adminCompany";
import { Checkbox } from "../../../widgets/Checkbox";
import { BOXED } from "../../../widgets/FormFields";
import { Select } from "../../../widgets/Select";

// The boxes of one company settings section (docs/UI_RULES.md §4f, §2g). Each field is drawn by its kind: a text,
// number or url box, a textarea, a tick box with its label beside it, or the app Select for a choice. The label gets
// " *" when required, the help text sits under the label, and the errors of the last refused save sit under the box
// (aria-invalid, linked with aria-describedby). Every control is at least 44 px high (min-h-11).
// The two kinds that other parts of the page own are not drawn here: a multichoice (the approval list, ApprovalPicker)
// and a file (the letterhead logo, LetterheadBlock). The parent renders those itself.

export interface CompanyFieldsProps {
  fields: CompanyField[];
  values: CompanyValues;
  // The messages of the last refused save, by field name. A box with no entry has no error.
  errors: Record<string, string[]>;
  disabled?: boolean;
  onChange: (name: string, value: string | boolean) => void;
}

const TEXT_INPUT = `${BOXED} min-h-11`;
const TEXTAREA = `${BOXED} min-h-24`;
// The Select box: its default look (the widget's FIELD) plus the 44 px height, as AdminField draws it.
const SELECT_BOX = "w-full rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm min-h-11";
const NOT_HERE: CompanyField["kind"][] = ["multichoice", "file"];

// The range of a number box, shown after its help text: "1-365". Empty when the field has no bounds.
function rangeText(field: CompanyField): string {
  if (field.min === null || field.max === null) return "";
  return `${field.min}-${field.max}`;
}

function helpText(field: CompanyField): string {
  const range = rangeText(field);
  if (field.help && range) return `${field.help} (${range})`;
  return field.help || range;
}

interface BoxProps {
  field: CompanyField;
  value: string | boolean | string[] | undefined;
  errors: string[];
  disabled: boolean;
  onChange: (name: string, value: string | boolean) => void;
}

function Box({ field, value, errors, disabled, onChange }: BoxProps): ReactNode {
  const id = `company-field-${field.name}`;
  const errorId = `${id}-error`;
  const hasError = errors.length > 0;
  const invalid = hasError || undefined;
  const describedBy = hasError ? errorId : undefined;
  const label = field.label + (field.required ? " *" : "");
  const text = typeof value === "string" ? value : "";
  const help = helpText(field);

  let control: ReactNode;
  if (field.kind === "checkbox") {
    // The tick box draws its own label beside it, so no separate label is drawn above it.
    control = (
      <Checkbox
        id={id}
        checked={value === true}
        onChange={(next) => onChange(field.name, next)}
        label={label}
        disabled={disabled}
      />
    );
  } else if (field.kind === "choice") {
    control = (
      <Select
        id={id}
        name={field.name}
        value={text}
        onChange={(next) => onChange(field.name, next)}
        options={field.choices.map(([optionValue, optionLabel]) => ({ value: optionValue, label: optionLabel }))}
        required={field.required}
        disabled={disabled}
        invalid={invalid}
        describedBy={describedBy}
        className={SELECT_BOX}
      />
    );
  } else if (field.kind === "textarea") {
    control = (
      <textarea
        id={id}
        name={field.name}
        rows={4}
        required={field.required}
        disabled={disabled}
        value={text}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(field.name, event.target.value)}
        className={TEXTAREA}
      />
    );
  } else {
    // text, url and number: one box. A number box shows the numeric keypad and the server reads the digits.
    control = (
      <input
        id={id}
        name={field.name}
        type={field.kind === "url" ? "url" : "text"}
        inputMode={field.kind === "number" ? "numeric" : undefined}
        required={field.required}
        disabled={disabled}
        value={text}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(field.name, event.target.value)}
        className={TEXT_INPUT}
      />
    );
  }

  return (
    <div className="text-sm">
      {field.kind === "checkbox" ? null : (
        <label htmlFor={id} className="block">
          {label}
        </label>
      )}
      <div className="mt-1">{control}</div>
      {help ? <span className="mt-1 block text-xs text-slate-500">{help}</span> : null}
      {hasError ? (
        <div id={errorId}>
          {errors.map((message, index) => (
            <span key={index} className="block text-xs text-red-600">
              {message}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function CompanyFields({ fields, values, errors, disabled = false, onChange }: CompanyFieldsProps): ReactNode {
  return (
    <div className="space-y-4">
      {fields
        .filter((field) => !NOT_HERE.includes(field.kind))
        .map((field) => (
          <Box
            key={field.name}
            field={field}
            value={values[field.name] ?? field.value}
            errors={errors[field.name] ?? []}
            disabled={disabled}
            onChange={onChange}
          />
        ))}
    </div>
  );
}
