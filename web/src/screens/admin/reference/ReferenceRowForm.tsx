import { useEffect, useState, type FormEvent } from "react";
import { useSaveReference } from "../../../api/adminReference";
import type { ApiFailure } from "../../../api/mutate";
import { BOXED } from "../../../widgets/FormFields";
import { Toggle } from "../../../widgets/Checkbox";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";

// One reference entry (a department or a position) edited in place: a row card at the top of the list (for an add) or in
// the row's place (for an edit), never a pop-up (docs/UI_RULES.md §4f-6). The name is checked on the client before any
// request; a refused save keeps the typed name and shows the server's messages under the box.

const NAME_LABEL = "Нэр *";
const NAME_REQUIRED = "Нэр хоосон байж болохгүй.";
const ACTIVE_LABEL = "Идэвхтэй";
const SAVE_BUTTON = "Хадгалах";
const CANCEL_BUTTON = "Болих";
const FIELD_BOX = `${BOXED} min-h-11`;
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const CANCEL_BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50 disabled:opacity-60";
const ERROR_TEXT = "text-sm text-red-600";

export interface ReferenceRowFormProps {
  kind: string;
  // null for an add; the entry's pk for an edit.
  pk: number | null;
  initialName: string;
  initialActive: boolean;
  onSaved: () => void;
  onCancel: () => void;
  // Reports whether the typed values differ from the starting ones, so the page can ask before leaving.
  onDirtyChange: (dirty: boolean) => void;
}

export function ReferenceRowForm({
  kind,
  pk,
  initialName,
  initialActive,
  onSaved,
  onCancel,
  onDirtyChange,
}: ReferenceRowFormProps) {
  const save = useSaveReference();
  const [name, setName] = useState(initialName);
  const [active, setActive] = useState(initialActive);
  const [nameErrors, setNameErrors] = useState<string[]>([]);
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [pending, setPending] = useState(false);

  const dirty = name !== initialName || active !== initialActive;
  useEffect(() => {
    onDirtyChange(dirty);
  }, [dirty, onDirtyChange]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (pending) return;
    const trimmed = name.trim();
    if (trimmed === "") {
      setNameErrors([NAME_REQUIRED]);
      setFormErrors([]);
      return;
    }
    setNameErrors([]);
    setFormErrors([]);
    setPending(true);
    try {
      const result = await save.mutateAsync({ kind, pk, values: { name: trimmed, active } });
      if (result.ok) {
        onSaved();
        return;
      }
      const otherErrors = Object.entries(result.field_errors)
        .filter(([field]) => field !== "name")
        .flatMap(([, messages]) => messages);
      setNameErrors(result.field_errors.name ?? []);
      setFormErrors([...result.form_errors, ...otherErrors]);
    } catch (error) {
      const failure = error as Partial<ApiFailure>;
      setFormErrors(failure.formErrors !== undefined && failure.formErrors.length > 0 ? failure.formErrors : [SAVE_FAILED_TEXT]);
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-3">
      <div className="space-y-1">
        <label htmlFor="reference-name" className="block text-sm font-medium text-slate-700">
          {NAME_LABEL}
        </label>
        <input
          id="reference-name"
          name="name"
          type="text"
          value={name}
          disabled={pending}
          aria-invalid={nameErrors.length > 0 || undefined}
          onChange={(event) => {
            setName(event.target.value);
            setNameErrors([]);
          }}
          className={FIELD_BOX}
        />
        {nameErrors.map((message, index) => (
          <p key={index} className={ERROR_TEXT}>
            {message}
          </p>
        ))}
      </div>

      <Toggle id="reference-active" checked={active} onChange={setActive} label={ACTIVE_LABEL} disabled={pending} />

      {formErrors.map((message, index) => (
        <p key={index} role="alert" className={ERROR_TEXT}>
          {message}
        </p>
      ))}

      <div className="flex flex-wrap gap-2">
        <button type="submit" disabled={pending} className={SAVE_BUTTON_CLASS}>
          {SAVE_BUTTON}
        </button>
        <button type="button" onClick={onCancel} disabled={pending} className={CANCEL_BUTTON_CLASS}>
          {CANCEL_BUTTON}
        </button>
      </div>
    </form>
  );
}
