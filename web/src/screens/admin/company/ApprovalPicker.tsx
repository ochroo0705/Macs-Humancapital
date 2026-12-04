import { useId, useState, type ReactNode } from "react";
import type { CompanyField } from "../../../api/adminCompany";
import { Checkbox } from "../../../widgets/Checkbox";
import { matchesSearch } from "../accounts/permLogic";

// The approval list of the company settings page: the names of the fields an employee may change and HR must approve.
// The choices are [value, label] pairs from the form; the value is what is saved. A search narrows what is shown and
// never what is ticked. «Бүгдийг сонгох» and «Цэвэрлэх» act only on the shown names, so the ticks outside a search
// stay as they were. The counter counts every choice, not only the shown ones. The parent owns the saved values and
// gets the next list, in the order of the choices (a value that is not a choice keeps its place at the end).

export interface ApprovalPickerProps {
  field: CompanyField;
  value: string | boolean | string[];
  disabled?: boolean;
  // The messages of the last refused save for this list, shown under it.
  error?: string[];
  onChange: (next: string[]) => void;
}

const SEARCH_CLASS =
  "mt-1 min-h-11 w-full max-w-md rounded-lg border border-slate-300 bg-surface px-3 text-sm text-slate-800 focus-visible:ring-2 focus-visible:ring-violet-600";
const BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-3 text-sm text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600 disabled:cursor-not-allowed disabled:text-slate-400";

export function ApprovalPicker({ field, value, disabled = false, error = [], onChange }: ApprovalPickerProps): ReactNode {
  const headingId = useId();
  const [query, setQuery] = useState("");

  const choices = field.choices;
  const order = choices.map(([choiceValue]) => choiceValue);
  const ticked = new Set(Array.isArray(value) ? value : []);
  const shown = choices.filter(([, label]) => matchesSearch(label, "", query));
  const checkedCount = choices.filter(([choiceValue]) => ticked.has(choiceValue)).length;
  const allShownTicked = shown.length > 0 && shown.every(([choiceValue]) => ticked.has(choiceValue));
  const hasError = error.length > 0;

  // Sends the next list in the order of the choices; a stray value (not a choice) goes last.
  function emit(next: Set<string>) {
    const rank = (item: string) => {
      const index = order.indexOf(item);
      return index === -1 ? order.length : index;
    };
    onChange([...next].sort((a, b) => rank(a) - rank(b)));
  }

  function setItem(choiceValue: string, on: boolean) {
    if (disabled) return;
    const next = new Set(ticked);
    if (on) next.add(choiceValue);
    else next.delete(choiceValue);
    emit(next);
  }

  function setShown(on: boolean) {
    if (disabled) return;
    const next = new Set(ticked);
    for (const [choiceValue] of shown) {
      if (on) next.add(choiceValue);
      else next.delete(choiceValue);
    }
    emit(next);
  }

  return (
    <div role="group" aria-labelledby={headingId} className="space-y-3 text-sm">
      <div>
        <p id={headingId} className="font-medium text-slate-700">
          {field.label}{" "}
          <span className="font-normal text-slate-500">{`${checkedCount}/${choices.length}`}</span>
        </p>
        {field.help ? <p className="mt-1 text-xs text-slate-500">{field.help}</p> : null}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <input
          type="search"
          aria-label="Хайх"
          placeholder="Хайх"
          value={query}
          disabled={disabled}
          onChange={(event) => setQuery(event.target.value)}
          className={SEARCH_CLASS}
        />
        <button
          type="button"
          disabled={disabled || shown.length === 0}
          onClick={() => setShown(!allShownTicked)}
          className={BUTTON_CLASS}
        >
          {allShownTicked ? "Цэвэрлэх" : "Бүгдийг сонгох"}
        </button>
      </div>

      {shown.length === 0 ? (
        <p className="text-slate-500">Олдсонгүй</p>
      ) : (
        <ul className="space-y-1">
          {shown.map(([choiceValue, label]) => (
            <li key={choiceValue} className="min-w-0">
              <Checkbox
                checked={ticked.has(choiceValue)}
                disabled={disabled}
                onChange={(on) => setItem(choiceValue, on)}
                label={label}
              />
            </li>
          ))}
        </ul>
      )}

      {hasError ? (
        <div>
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
