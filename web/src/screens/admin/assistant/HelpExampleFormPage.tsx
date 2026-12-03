import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { useExampleForm, useSaveExample } from "../../../api/adminAssistant";
import type { AdminFieldOut } from "../../../api/adminPanel";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { AdminField } from "../AdminField";

// The correction form («Сурсан жишээ, тест»): the add form (/admin-app/help-examples/new/, prefilled from ?source=<pk>)
// and the edit form of row :pk (/admin-app/help-examples/:pk/). The fields come from the API; the source field is hidden
// text that is sent back with the save but never drawn. The read-only block shows what Django's admin shows for a row
// (docs/UI_RULES.md §4f). After a save the name warning is shown; a saved add opens the new row with that warning.

const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const EMPTY_TEXT = "—";
const SOURCE_FIELD = "source";
const SOURCE_LIST = "/admin-app/help-questions/";
const LIST_PATH = "/admin-app/help-examples/";
const NAV_LINK = "inline-flex min-h-11 items-center text-violet-700 hover:underline";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";

type Errors = Record<string, string[]>;

function baselineOf(fields: AdminFieldOut[]): Record<string, string> {
  return Object.fromEntries(fields.map((field) => [field.name, field.value]));
}

// One line of the read-only block: a label and its text (a dash when empty).
function ReadonlyRow({ label, children }: { label: string; children: ReactNode }): ReactNode {
  return (
    <div>
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-slate-800">{children}</dd>
    </div>
  );
}

export function HelpExampleFormPage() {
  const { pk: pkParam } = useParams();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  // The edit route's pk as a number; the add route has none. A pk that is not a whole number is not a record.
  const pk = pkParam === undefined ? undefined : Number(pkParam);
  const badPk = pk !== undefined && !Number.isInteger(pk);
  const formPk = badPk ? undefined : pk;
  // The source is read only by the add route: it prefills the question of the row it came from.
  const source = formPk === undefined ? (searchParams.get("source") ?? "") : "";

  const query = useExampleForm(formPk, source);
  const data = query.data;
  const save = useSaveExample(formPk);

  const [edits, setEdits] = useState<Record<string, string>>({});
  // The values of the last saved edit, until the form refetch brings the stored ones.
  const [saved, setSaved] = useState<Record<string, string> | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(false);
  const [warning, setWarning] = useState("");
  const [pending, setPending] = useState(false);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  // The warning a saved add carries to the new row's page arrives in the router state; a new location resets to it.
  const stateWarning = (location.state as { warning?: unknown } | null)?.warning;
  useEffect(() => {
    setWarning(typeof stateWarning === "string" ? stateWarning : "");
  }, [location.key, stateWarning]);

  // A new form from the server (after a save, or another visit) drops the remembered saved values.
  useEffect(() => {
    setSaved(null);
  }, [data]);

  const baseline: Record<string, string> = data === undefined ? {} : (saved ?? baselineOf(data.fields));
  const valueOf = (name: string): string => edits[name] ?? baseline[name] ?? "";
  const dirty = Object.keys(edits).some((name) => edits[name] !== baseline[name]);

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("help-example-form", dirty);
  useUnsavedGuard();

  // Typing in a box drops that box's error and the saved note; the next save decides afresh.
  const setField = (name: string, value: string) => {
    setEdits((prev) => ({ ...prev, [name]: value }));
    setSavedNote(false);
    setFieldErrors((prev) => {
      if (!(name in prev)) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
  };

  if (badPk) return <NotFound />;

  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined) return;
    inFlight.current = true;
    setPending(true);
    let leaving = false;
    try {
      // Every writable box is posted, the hidden source included, an empty one as "".
      const values: Record<string, string> = Object.fromEntries(
        data.fields.filter((field) => !field.readonly).map((field) => [field.name, valueOf(field.name)]),
      );
      const result = await save.mutateAsync(values);
      if (result.ok) {
        if (formPk === undefined && result.id !== null) {
          // The page is leaving for the new row; the guard stays set so a second click sends nothing.
          leaving = true;
          setEdits({});
          navigate(`${LIST_PATH}${result.id}/`, { state: { warning: result.warning } });
          return;
        }
        setSaved({ ...baselineOf(data.fields), ...values });
        setEdits({});
        setFieldErrors({});
        setFormErrors([]);
        setWarning(result.warning);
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
      setFormErrors(failure.formErrors && failure.formErrors.length > 0 ? failure.formErrors : [SAVE_FAILED_TEXT]);
    } finally {
      if (!leaving) {
        inFlight.current = false;
        setPending(false);
      }
    }
  };

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className={NAV_LINK}>
          Админ хэсэг
        </AppLink>
        <span className="text-slate-400">/</span>
        <AppLink to={LIST_PATH} className={NAV_LINK}>
          Жагсаалт
        </AppLink>
      </nav>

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
          <h1 className="mt-3 text-xl font-semibold">{data.title}</h1>

          <form noValidate className="mt-4 max-w-2xl space-y-4" onSubmit={submit}>
            {formErrors.length > 0 ? (
              <div role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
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
            {warning !== "" ? (
              <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
                {warning}
              </p>
            ) : null}

            {data.fields
              .filter((field) => field.name !== SOURCE_FIELD)
              .map((field) => (
                <AdminField
                  key={field.name}
                  field={data.can_change ? field : { ...field, readonly: true }}
                  value={valueOf(field.name)}
                  error={fieldErrors[field.name]}
                  onChange={(value) => setField(field.name, value)}
                />
              ))}

            {data.can_change ? (
              <div className="flex items-center gap-2 pt-2">
                <button type="submit" disabled={pending} className={SAVE_BUTTON_CLASS}>
                  Хадгалах
                </button>
              </div>
            ) : null}
          </form>

          <dl className="mt-6 max-w-2xl space-y-3 text-sm">
            {data.readonly.name_warning !== "" ? (
              <ReadonlyRow label="Анхааруулга">
                <span className="text-amber-800">{data.readonly.name_warning}</span>
              </ReadonlyRow>
            ) : null}
            {data.readonly.asker_entries !== "" ? (
              <p className="text-slate-700">{data.readonly.asker_entries}</p>
            ) : null}
            <ReadonlyRow label="Эх асуулт">
              {data.readonly.source_id !== null ? (
                <AppLink to={SOURCE_LIST} className={NAV_LINK}>
                  {data.readonly.source_label}
                </AppLink>
              ) : (
                data.readonly.source_label || EMPTY_TEXT
              )}
            </ReadonlyRow>
            <ReadonlyRow label="Үүсгэсэн">{data.readonly.created_by || EMPTY_TEXT}</ReadonlyRow>
            <ReadonlyRow label="Үүсгэсэн огноо">{data.readonly.created_at || EMPTY_TEXT}</ReadonlyRow>
            <ReadonlyRow label="Сүүлд засварласан">{data.readonly.changed_at || EMPTY_TEXT}</ReadonlyRow>
          </dl>
        </>
      )}
    </>
  );
}
