// One input of the public self-form: label with the red star, a select for choices or a text, date or email box,
// and the error lines under it. Classes copied from app/employees/templates/employees/selfform/_field.html.
import { useId } from "react";
import type { ApplyFieldOut } from "./formState";

type Props = {
  field: ApplyFieldOut;
  value: string;
  // The error lines to show; defaults to the field's own errors (the server's refusal).
  errors?: string[];
  // The element id; a generated one when left out.
  id?: string;
  onChange: (value: string) => void;
};

const BOX = "min-h-11 w-full min-w-0 rounded-lg border border-slate-300 px-3 py-2 text-base";
const TYPES = ["text", "date", "email"];

export function FieldBox({ field, value, errors, id, onChange }: Props) {
  const generated = useId();
  const inputId = id ?? generated;
  const messages = errors ?? field.errors;
  const invalid = messages.length > 0;
  const choices = field.choices && field.choices.length > 0 ? field.choices : null;
  // The blank entry comes first; a server list that already starts with one is not given a second.
  const options = choices && choices[0].value !== "" ? [{ value: "", label: "" }, ...choices] : choices;
  const type = TYPES.includes(field.input_type) ? field.input_type : "text";
  // Each error line is tied to its input, so a screen reader reads the message with the field.
  const describedBy = invalid ? messages.map((_, i) => `${inputId}-error-${i}`).join(" ") : undefined;

  return (
    <div className="grid min-w-0 gap-1.5" data-has-error={invalid ? "" : undefined}>
      <label htmlFor={inputId} className="text-base font-medium">
        {field.label}
        {field.required && (
          <>
            {" "}
            <span className="text-red-600">*</span>
          </>
        )}
      </label>
      {options ? (
        <select
          id={inputId}
          name={field.name}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className={`${BOX} bg-surface`}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={inputId}
          name={field.name}
          type={type}
          value={value}
          maxLength={field.max_length ?? undefined}
          onChange={(event) => onChange(event.target.value)}
          className={BOX}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
        />
      )}
      {messages.map((message, i) => (
        <p key={i} id={`${inputId}-error-${i}`} className="text-xs text-red-600">
          {message}
        </p>
      ))}
    </div>
  );
}
