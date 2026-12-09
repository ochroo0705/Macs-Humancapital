import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  useAssistantSettings,
  useSaveAssistantSettings,
  useTestAssistantConnection,
  type AssistantField,
  type AssistantValues,
} from "../../../api/adminAssistant";
import type { ApiFailure } from "../../../api/mutate";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { AppLink } from "../../../lib/AppLink";
import { BOXED } from "../../../widgets/FormFields";
import { Select } from "../../../widgets/Select";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { ConnectionTest } from "./ConnectionTest";

// The assistant settings (/admin-app/assistant-settings/): provider, model, write-only key and timeout, one save. The
// boxes and their help come from the API (AssistantSettingsFormOut); the key box is always empty, and only the help line
// says whether a key is stored. An empty key box keeps the saved key on the server. «Холбоос шалгах» tries the typed
// values and never saves (docs/UI_RULES.md §4f, §6a).

const TITLE = "Туслахын тохиргоо";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const TEST_FAILED = "Холбоос шалгаж чадсангүй.";
const READ_ONLY = "Зөвхөн харах эрхтэй.";
const MODEL_LIST_ID = "assistant-model-options";
// The proxy address box belongs to the MACS AI provider only (UI_RULES §2: a dependent field is hidden, and cleared when
// it cannot apply). The server keeps the same rule: the address is only needed, and only used, for this provider.
const PROXY_PROVIDER = "proxy";
const PROXY_FIELD = "proxy_url";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const TEXT_INPUT = `${BOXED} min-h-11`;
const SELECT_BOX =
  "w-full rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm min-h-11";

type Errors = Record<string, string[]>;

function baselineOf(fields: AssistantField[]): AssistantValues {
  return Object.fromEntries(fields.map((field) => [field.name, field.value]));
}

interface SettingsFieldProps {
  field: AssistantField;
  value: string;
  disabled: boolean;
  error: string[];
  models: string[];
  onChange: (value: string) => void;
}

// One box of the settings form. The look matches AdminField (§4f): the label above, the help and the errors below.
function SettingsField({
  field,
  value,
  disabled,
  error,
  models,
  onChange,
}: SettingsFieldProps): ReactNode {
  const id = `assistant-${field.name}`;
  const errorId = `${id}-error`;
  const hasError = error.length > 0;
  const invalid = hasError || undefined;
  const describedBy = hasError ? errorId : undefined;

  let control: ReactNode;
  if (field.kind === "choice") {
    control = (
      <Select
        id={id}
        name={field.name}
        value={value}
        onChange={onChange}
        options={field.choices.map(([optionValue, label]) => ({
          value: optionValue,
          label,
        }))}
        required={field.required}
        disabled={disabled}
        invalid={invalid}
        describedBy={describedBy}
        className={SELECT_BOX}
      />
    );
  } else if (field.kind === "password") {
    // Write-only: the box never shows a stored key, and the browser is asked not to suggest one.
    control = (
      <input
        id={id}
        name={field.name}
        type="password"
        autoComplete="new-password"
        value={value}
        disabled={disabled}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
        className={TEXT_INPUT}
      />
    );
  } else if (field.kind === "number") {
    control = (
      <input
        id={id}
        name={field.name}
        type="text"
        inputMode="numeric"
        required={field.required}
        value={value}
        disabled={disabled}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
        className={TEXT_INPUT}
      />
    );
  } else {
    // The model box: a typed name not in the list is allowed, so the list is only a suggestion.
    control = (
      <input
        id={id}
        name={field.name}
        type="text"
        autoComplete="off"
        list={field.name === "model" ? MODEL_LIST_ID : undefined}
        required={field.required}
        value={value}
        disabled={disabled}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
        className={TEXT_INPUT}
      />
    );
  }

  return (
    <div className="block text-sm">
      <label htmlFor={id} className="block">
        {field.label}
        {field.required ? " *" : null}
      </label>
      <div className="mt-1">{control}</div>
      {field.name === "model" ? (
        <datalist id={MODEL_LIST_ID}>
          {models.map((model) => (
            <option key={model} value={model} />
          ))}
        </datalist>
      ) : null}
      {field.help ? (
        <span className="mt-1 block text-xs text-slate-500">{field.help}</span>
      ) : null}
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

export function AssistantSettingsPage() {
  const query = useAssistantSettings();
  const data = query.data;
  const save = useSaveAssistantSettings();
  const test = useTestAssistantConnection();

  const [edits, setEdits] = useState<AssistantValues>({});
  // The values of the last saved edit, until the settings refetch brings the stored ones.
  const [saved, setSaved] = useState<AssistantValues | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(false);
  const [testLine, setTestLine] = useState<string | null>(null);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  // A new form from the server drops the remembered saved values.
  useEffect(() => {
    setSaved(null);
  }, [data]);

  const baseline: AssistantValues =
    data === undefined ? {} : (saved ?? baselineOf(data.fields));
  const valueOf = (name: string): string => edits[name] ?? baseline[name] ?? "";
  const dirty = Object.keys(edits).some(
    (name) => edits[name] !== baseline[name],
  );

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("assistant-settings", dirty);
  useUnsavedGuard();

  // Typing in a box drops that box's error and the saved note; the next save decides afresh.
  const setField = (name: string, value: string) => {
    setEdits((prev) => ({ ...prev, [name]: value }));
    setSavedNote(false);
    // A connection answer belongs to the values it was asked for; an edit makes it stale.
    setTestLine(null);
    setFieldErrors((prev) => {
      if (!(name in prev)) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
  };

  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  // The fields as they stand on the page (typed or stored). The proxy address is sent empty for any other provider.
  const valuesNow = (): AssistantValues =>
    Object.fromEntries(
      (data?.fields ?? []).map((field) => [
        field.name,
        field.name === PROXY_FIELD && valueOf("provider") !== PROXY_PROVIDER
          ? ""
          : valueOf(field.name),
      ]),
    );

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined) return;
    inFlight.current = true;
    try {
      const values = valuesNow();
      const result = await save.mutateAsync(values);
      if (result.ok) {
        // The key is never stored in the page's baseline: the server does not send it back, so the box goes empty.
        setSaved({ ...baselineOf(data.fields), ...values, api_key: "" });
        setEdits({});
        setFieldErrors({});
        setFormErrors([]);
        setSavedNote(true);
        return;
      }
      setSavedNote(false);
      setFieldErrors(result.field_errors);
      setFormErrors(
        result.form_errors.length > 0
          ? result.form_errors
          : Object.keys(result.field_errors).length > 0
            ? []
            : [SAVE_FAILED_TEXT],
      );
    } catch (error) {
      setSavedNote(false);
      const failure = error as Partial<ApiFailure>;
      setFieldErrors(failure.fieldErrors ?? {});
      setFormErrors(
        failure.formErrors && failure.formErrors.length > 0
          ? failure.formErrors
          : [SAVE_FAILED_TEXT],
      );
    } finally {
      inFlight.current = false;
    }
  };

  const runTest = async () => {
    if (data === undefined || test.isPending) return;
    try {
      const result = await test.mutateAsync(valuesNow());
      setTestLine(result.message);
    } catch {
      setTestLine(TEST_FAILED);
    }
  };

  const pending = save.isPending;
  const selectedProvider = valueOf("provider");
  const models =
    data?.providers.find((provider) => provider.value === selectedProvider)
      ?.models ?? [];

  return (
    <>
      {data === undefined ? (
        query.isError ? (
          <p role="alert" className="mt-4 text-sm text-red-600">
            {LOAD_FAILED}
          </p>
        ) : (
          <p className="mt-4 text-sm text-slate-500">{LOADING}</p>
        )
      ) : (
        <>
          <h1 className="mt-3 text-xl font-semibold">{TITLE}</h1>

          <form
            noValidate
            className="mt-4 max-w-2xl space-y-4"
            onSubmit={submit}
          >
            {formErrors.length > 0 ? (
              <div
                role="alert"
                className="rounded bg-red-50 p-2 text-sm text-red-700"
              >
                {formErrors.map((message, index) => (
                  <p key={index}>{message}</p>
                ))}
              </div>
            ) : null}
            {savedNote ? (
              <p role="status" className="text-sm text-emerald-700">
                {SAVED_TEXT}
              </p>
            ) : null}

            {data.fields
              .filter(
                (field) =>
                  field.name !== PROXY_FIELD ||
                  selectedProvider === PROXY_PROVIDER,
              )
              .map((field) => (
                <SettingsField
                  key={field.name}
                  field={field}
                  value={valueOf(field.name)}
                  disabled={!data.can_change}
                  error={fieldErrors[field.name] ?? []}
                  models={models}
                  onChange={(value) => setField(field.name, value)}
                />
              ))}

            {data.can_change ? (
              <>
                <ConnectionTest
                  pending={test.isPending}
                  line={testLine}
                  onTest={() => void runTest()}
                />
                <div className="flex items-center gap-2 pt-2">
                  <button
                    type="submit"
                    disabled={pending}
                    className={SAVE_BUTTON_CLASS}
                  >
                    Хадгалах
                  </button>
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-600">{READ_ONLY}</p>
            )}
          </form>
        </>
      )}
    </>
  );
}
