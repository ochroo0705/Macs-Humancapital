import type { TemplateChoiceOut } from "../../../api/adminChecklists";
import { BOXED } from "../../../widgets/FormFields";
import { Checkbox } from "../../../widgets/Checkbox";
import { Select } from "../../../widgets/Select";
import { blankTask, moveTask, removeTask, type TaskDraft } from "./checklistLogic";

// The task rows of a checklist template (docs/UI_RULES.md §6e, §4f). One card per row on a phone, one grid row from
// 1024 px. Rows keep the order the user sees: move up and move down (no drag), remove, and «Даалгавар нэмэх» at the end.
// A row's errors are the server's (or clientErrors') `tasks.<i>.<field>` messages, shown under the row's own card, and
// the card carries data-error. The row card's id is `task-<i>`, the scroll target firstErrorTarget names.

const BUTTON =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50";
const ADD_BUTTON =
  "min-h-11 rounded-lg border border-violet-600 px-4 py-2 text-sm text-violet-700 hover:bg-violet-50 disabled:opacity-60";
const REMOVE_BUTTON = "min-h-11 rounded px-3 py-2 text-sm text-red-600 hover:bg-red-50 disabled:opacity-60";
const FIELD_LABEL = "block text-xs text-slate-500";
const OWNER_BOX = "w-full rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm min-h-11";
const INPUT = `${BOXED} min-h-11`;
const EMPTY = "Даалгавар байхгүй.";
const NO_OWNER_TEXT = "Хариуцагч сонгоно уу";

export interface TaskRowsEditorProps {
  rows: TaskDraft[];
  // The owner choices of the form: value ("manager" or "group:<id>") and label.
  ownerChoices: TemplateChoiceOut[];
  // The server's or the client's messages, keyed `tasks.<i>.<field>` (a bare `tasks` key is for the whole list).
  errors: Record<string, string[]>;
  disabled: boolean;
  onChange: (rows: TaskDraft[]) => void;
}

export function TaskRowsEditor({ rows, ownerChoices, errors, disabled, onChange }: TaskRowsEditorProps) {
  const owners = [{ value: "", label: NO_OWNER_TEXT }, ...ownerChoices];
  const listErrors = errors.tasks ?? [];

  const update = (index: number, patch: Partial<TaskDraft>) => {
    onChange(rows.map((row, position) => (position === index ? { ...row, ...patch } : row)));
  };

  return (
    <div className="space-y-3">
      {listErrors.map((message, index) => (
        <p key={index} role="alert" className="text-sm text-red-600">
          {message}
        </p>
      ))}

      {rows.length === 0 ? <p className="text-sm text-slate-500">{EMPTY}</p> : null}

      <ol className="space-y-3">
        {rows.map((row, index) => {
          const prefix = `tasks.${index}.`;
          const rowErrors = Object.entries(errors)
            .filter(([name]) => name.startsWith(prefix))
            .flatMap(([, messages]) => messages);
          const hasError = rowErrors.length > 0;
          const idBase = `task-${index}`;
          return (
            <li
              key={row.key}
              id={idBase}
              data-error={hasError ? "true" : undefined}
              className={`rounded-xl border bg-surface p-3 lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_7rem_auto_auto] lg:items-end lg:gap-3 ${
                hasError ? "border-red-400" : "border-slate-200"
              }`}
            >
              <div className="min-w-0">
                <label htmlFor={`${idBase}-title`} className={FIELD_LABEL}>
                  Даалгавар
                </label>
                <input
                  id={`${idBase}-title`}
                  type="text"
                  value={row.title}
                  disabled={disabled}
                  aria-invalid={hasError || undefined}
                  onChange={(event) => update(index, { title: event.target.value })}
                  className={`${INPUT} mt-1`}
                />
              </div>

              <div className="mt-2 min-w-0 lg:mt-0">
                <label htmlFor={`${idBase}-owner`} className={FIELD_LABEL}>
                  Хариуцах
                </label>
                <div className="mt-1">
                  <Select
                    id={`${idBase}-owner`}
                    name={`tasks-${index}-owner`}
                    value={row.owner}
                    onChange={(owner) => update(index, { owner })}
                    options={owners}
                    disabled={disabled}
                    ariaLabel="Хариуцах"
                    invalid={hasError || undefined}
                    className={OWNER_BOX}
                  />
                </div>
              </div>

              <div className="mt-2 lg:mt-0">
                <label htmlFor={`${idBase}-offset`} className={FIELD_LABEL}>
                  Хугацаа (өдөр)
                </label>
                <input
                  id={`${idBase}-offset`}
                  type="text"
                  inputMode="numeric"
                  value={row.due_offset_days}
                  disabled={disabled}
                  aria-invalid={hasError || undefined}
                  onChange={(event) => update(index, { due_offset_days: event.target.value })}
                  className={`${INPUT} mt-1`}
                />
              </div>

              <div className="mt-2 lg:mt-0">
                <Checkbox
                  id={`${idBase}-required`}
                  checked={row.required}
                  disabled={disabled}
                  label="Заавал"
                  onChange={(required) => update(index, { required })}
                />
              </div>

              {disabled ? null : (
                <div className="mt-2 flex flex-wrap gap-2 lg:mt-0">
                  <button
                    type="button"
                    className={BUTTON}
                    disabled={index === 0}
                    onClick={() => onChange(moveTask(rows, index, index - 1))}
                  >
                    Дээш
                  </button>
                  <button
                    type="button"
                    className={BUTTON}
                    disabled={index === rows.length - 1}
                    onClick={() => onChange(moveTask(rows, index, index + 1))}
                  >
                    Доош
                  </button>
                  <button type="button" className={REMOVE_BUTTON} onClick={() => onChange(removeTask(rows, index))}>
                    Хасах
                  </button>
                </div>
              )}

              {rowErrors.map((message, position) => (
                <p key={position} className="mt-2 text-sm text-red-600 lg:col-span-5">
                  {message}
                </p>
              ))}
            </li>
          );
        })}
      </ol>

      {disabled ? null : (
        <button type="button" className={ADD_BUTTON} onClick={() => onChange([...rows, blankTask()])}>
          Даалгавар нэмэх
        </button>
      )}
    </div>
  );
}
