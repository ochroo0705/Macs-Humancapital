import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Navigate, useNavigate, useParams } from "react-router";
import {
  useAdminForm,
  useDeleteAdmin,
  useSaveAdmin,
  type AdminFieldOut,
  type AdminValues,
} from "../../api/adminPanel";
import type { ApiFailure } from "../../api/mutate";
import { AppLink } from "../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../lib/unsaved";
import { NotFound, Forbidden } from "../../routes/ErrorPage";
import { confirm } from "../../widgets/confirm";
import { SAVE_FAILED_TEXT } from "../employee/PageForm";
import { AdminField } from "./AdminField";

// One record of a model of the admin panel: the add form (/admin-app/:slug/new/) or the edit form of row :pk
// (/admin-app/:slug/:pk/). The fields, their kinds and what the user may do (can_change, can_delete) come from the API.
// A refused save keeps the typed values and shows the messages under their boxes. A saved edit stays here with a note; a
// saved add goes to the new row's page. A singleton model whose row exists sends the add route to that row.
// JSON boxes are checked here before the save, so a broken JSON is never sent.

const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const JSON_TEXT = "JSON буруу байна.";
const DELETE_TEXT = "Энэ бичлэгийг устгах уу?";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const DELETE_BUTTON_CLASS = "min-h-11 mr-auto rounded px-3 py-2 text-red-600 hover:bg-red-50 disabled:opacity-60";

type Errors = Record<string, string[]>;

function baselineOf(fields: AdminFieldOut[]): AdminValues {
  return Object.fromEntries(fields.map((field) => [field.name, field.value]));
}

function isValidJson(text: string): boolean {
  try {
    JSON.parse(text);
    return true;
  } catch {
    return false;
  }
}

export function AdminFormPage() {
  const { slug = "", pk: pkParam } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // The edit route's pk, as a number. The add route has no pk. A pk that is not a whole number is not a record.
  const pk = pkParam === undefined ? undefined : Number(pkParam);
  const badPk = pk !== undefined && !Number.isInteger(pk);
  const formPk = badPk ? undefined : pk;

  const query = useAdminForm(slug, formPk);
  const data = query.data;
  const saveForm = useSaveAdmin(slug, data?.id ?? undefined);
  // Only the edit form of a row with an id shows «Устгах»; the id is 0 otherwise and the button is hidden.
  const deleteForm = useDeleteAdmin(slug, data?.id ?? 0);

  const [edits, setEdits] = useState<AdminValues>({});
  // The values of the last saved edit, until the form refetch brings the stored ones.
  const [saved, setSaved] = useState<AdminValues | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(false);
  const [pending, setPending] = useState(false);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  // A new form from the server (after a save, or another visit) drops the remembered saved values.
  useEffect(() => {
    setSaved(null);
  }, [data]);

  const baseline: AdminValues = data === undefined ? {} : (saved ?? baselineOf(data.fields));
  const valueOf = (name: string): string => edits[name] ?? baseline[name] ?? "";
  const dirty = Object.keys(edits).some((name) => edits[name] !== baseline[name]);

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("admin-form", dirty);
  useUnsavedGuard();

  // The page's title, as the other pages set it; the previous title comes back on leave.
  const title = data?.title;
  useEffect(() => {
    if (title === undefined) return;
    const previous = document.title;
    document.title = title + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [title]);

  // Typing in a box drops that box's error and the saved note; the next save decides afresh.
  const setField = (name: string, value: string) => {
    setEdits((prev) => ({ ...prev, [name]: value }));
    setSavedNote(false);
    setFieldErrors((prev) => (name in prev ? Object.fromEntries(Object.entries(prev).filter(([key]) => key !== name)) : prev));
  };

  // A refused save: its field errors under their boxes, its form errors at the top. A refusal with neither gets the
  // general save message.
  const refuse = (fe: Errors, messages: string[]) => {
    setFieldErrors(fe);
    setFormErrors(messages.length > 0 ? messages : Object.keys(fe).length > 0 ? [] : [SAVE_FAILED_TEXT]);
  };

  // A pk that is not a whole number, or an unknown model or row (the query fails), gets the not-found screen below.
  if (badPk) return <NotFound />;

  // A user without the right is refused on the first request, and an unknown model or row is not found (as the others).
  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  // The singleton rule: the add route of a model whose one row exists goes to that row.
  if (formPk === undefined && data !== undefined && !data.is_new && data.id !== null) {
    return <Navigate to={`/admin-app/${slug}/${data.id}/`} replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined) return;
    // The JSON boxes are checked first: a broken one is shown on its box and nothing is sent.
    const jsonErrors: Errors = {};
    for (const field of data.fields) {
      const text = valueOf(field.name);
      // A blank JSON box is sent as "" (the server decides whether a required one may be empty).
      if (field.kind === "json" && !field.readonly && text.trim() !== "" && !isValidJson(text)) {
        jsonErrors[field.name] = [JSON_TEXT];
      }
    }
    if (Object.keys(jsonErrors).length > 0) {
      setFieldErrors(jsonErrors);
      setFormErrors([]);
      return;
    }
    // The in-flight mark is set before the request, so a second click in the same tick sends nothing.
    inFlight.current = true;
    setPending(true);
    let closing = false;
    try {
      // Every writable box is posted, an empty one as "".
      const values: AdminValues = Object.fromEntries(
        data.fields.filter((field) => !field.readonly).map((field) => [field.name, valueOf(field.name)]),
      );
      const result = await saveForm.mutateAsync(values);
      if (result.ok) {
        const stored: AdminValues = { ...baselineOf(data.fields), ...values };
        if (formPk === undefined && result.id !== null) {
          // The guard stays set: the page is leaving, and a second click must not send again.
          closing = true;
          setEdits({});
          navigate(`/admin-app/${slug}/${result.id}/`);
          return;
        }
        setSaved(stored);
        setEdits({});
        setFieldErrors({});
        setFormErrors([]);
        setSavedNote(true);
        // The form itself is refreshed, so the page shows the stored values and the next visit is current.
        void queryClient.invalidateQueries({ queryKey: ["admin", "form", slug] });
        return;
      }
      setSavedNote(false);
      refuse(result.field_errors, result.form_errors);
    } catch (error) {
      setSavedNote(false);
      const failure = error as Partial<ApiFailure>;
      refuse(failure.fieldErrors ?? {}, failure.formErrors ?? []);
    } finally {
      if (!closing) {
        inFlight.current = false;
        setPending(false);
      }
    }
  };

  // «Устгах» asks first; a row in use is refused and the page stays with the message.
  const remove = async () => {
    if (inFlight.current || data === undefined || data.id === null) return;
    inFlight.current = true;
    setPending(true);
    let closing = false;
    try {
      if (!(await confirm(DELETE_TEXT))) return;
      const result = await deleteForm.mutateAsync();
      if (result.ok) {
        closing = true;
        navigate(`/admin-app/${slug}/`);
        return;
      }
      setFormErrors([SAVE_FAILED_TEXT]);
    } catch (error) {
      const messages = (error as Partial<ApiFailure>).formErrors ?? [];
      setFormErrors(messages.length > 0 ? messages : [SAVE_FAILED_TEXT]);
    } finally {
      if (!closing) {
        inFlight.current = false;
        setPending(false);
      }
    }
  };

  const showDelete = data !== undefined && formPk !== undefined && data.id !== null && data.can_delete;

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className="text-violet-700 hover:underline">
          Админ хэсэг
        </AppLink>
        <span className="text-slate-400">/</span>
        <AppLink to={`/admin-app/${slug}/`} className="text-violet-700 hover:underline">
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

            {data.fields.map((field) => (
              <AdminField
                key={field.name}
                field={data.can_change ? field : { ...field, readonly: true }}
                value={valueOf(field.name)}
                error={fieldErrors[field.name]}
                onChange={(value) => setField(field.name, value)}
              />
            ))}

            <div className="flex items-center gap-2 pt-2">
              {showDelete ? (
                <button
                  type="button"
                  disabled={pending}
                  onClick={() => void remove()}
                  className={DELETE_BUTTON_CLASS}
                >
                  Устгах
                </button>
              ) : null}
              {data.can_change ? (
                <button type="submit" disabled={pending} className={SAVE_BUTTON_CLASS}>
                  Хадгалах
                </button>
              ) : null}
            </div>
          </form>
        </>
      )}
    </>
  );
}
