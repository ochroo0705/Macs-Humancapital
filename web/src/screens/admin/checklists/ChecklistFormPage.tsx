import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import {
  checklistKeys,
  useChecklistForm,
  useDeleteChecklist,
  useSaveChecklist,
  type TemplateFormOut,
} from "../../../api/adminChecklists";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { BOXED } from "../../../widgets/FormFields";
import { Checkbox } from "../../../widgets/Checkbox";
import { confirm } from "../../../widgets/confirm";
import { Select } from "../../../widgets/Select";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { ReasonChips } from "./ReasonChips";
import { TaskRowsEditor } from "./TaskRowsEditor";
import {
  clientErrors,
  draftsOf,
  dropForeignReasons,
  firstErrorTarget,
  valuesOf,
  visibleReasons,
  type ChecklistDraft,
} from "./checklistLogic";

// One checklist template (docs/UI_RULES.md §4f): the add form (/admin-app/checklist-templates/new/) or the edit form of
// template :pk (/admin-app/checklist-templates/:pk/). The header fields, the reasons of the chosen kind and the task rows
// are one form and one «Хадгалах»: a save writes the template and all its rows, or nothing. The client checks the task
// rows first and sends nothing while one is wrong. A refused save keeps every typed value and scrolls to the first error.

const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LIST_PATH = "/admin-app/checklist-templates/";
const NEW_HEADING = "Шинэ загвар";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const SAVE_BUTTON = "Хадгалах";
const DELETE_BUTTON = "Устгах";
const DELETE_TEXT = "Энэ загварыг устгах уу? Эхэлсэн жагсаалтууд хэвээр үлдэнэ.";
const READ_ONLY_NOTE = "Зөвхөн харах эрхтэй.";
const REASONS_LABEL = "Шалтгаан / ажлын төрөл";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const DELETE_BUTTON_CLASS = "min-h-11 rounded px-3 py-2 text-red-600 hover:bg-red-50 disabled:opacity-60";
const FIELD_BOX = `${BOXED} min-h-11`;
const SELECT_BOX = "w-full rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm min-h-11";
// The names the page shows under its own boxes; any other field name the server sends goes to the top as a message.
const HEADER_FIELDS = ["kind", "name", "is_default", "active", "reasons"];

type Errors = Record<string, string[]>;

// Scrolls to the element with this id (a field, or a task row `task-<i>`); the motion is off with reduced motion.
function scrollToField(id: string): void {
  const element = document.getElementById(id);
  if (!element) return;
  const reduced = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  element.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
}

// The page's own copy of the form: header fields, reasons and rows, as the user has them now.
function draftOf(form: TemplateFormOut): ChecklistDraft {
  return {
    kind: form.kind,
    name: form.name,
    is_default: form.is_default,
    active: form.active,
    reasons: [...form.reasons],
    tasks: draftsOf(form),
  };
}

// The draft as typed: every field and row text as it is, for the unsaved comparison (no conversion).
function rawOf(draft: ChecklistDraft): string {
  return JSON.stringify({
    kind: draft.kind,
    name: draft.name,
    is_default: draft.is_default,
    active: draft.active,
    reasons: draft.reasons,
    tasks: draft.tasks.map((row) => [row.id, row.title, row.owner, row.due_offset_days, row.required]),
  });
}

// A copy of the errors without the given keys (the box the user just typed in, or the task rows once they change).
function withoutKeys(errors: Errors, drop: (name: string) => boolean): Errors {
  return Object.fromEntries(Object.entries(errors).filter(([name]) => !drop(name)));
}

const isTaskKey = (name: string) => name === "tasks" || name.startsWith("tasks.");

export function ChecklistFormPage() {
  const { pk: pkParam } = useParams();
  // The edit route's pk as a number. The add route has no pk. A pk that is not a whole number is not a template.
  const pk = pkParam === undefined ? null : Number(pkParam);
  if (pk !== null && !Number.isInteger(pk)) return <NotFound />;
  // The key remounts the form for another template, so nothing typed carries over.
  return <ChecklistForm key={pkParam ?? "new"} pk={pk} />;
}

function ChecklistForm({ pk }: { pk: number | null }) {
  const queryClient = useQueryClient();
  const query = useChecklistForm(pk);
  const form = query.data;
  // The editor is remounted with fresh server data after a save of an existing template (see reload below).
  const [session, setSession] = useState(0);
  const [notice, setNotice] = useState(false);

  // A user without the right is refused on the first request, and an unknown template is not found.
  if (query.isError && form === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
    return (
      <p role="alert" className="mt-4 text-sm text-red-600">
        {LOAD_FAILED}
      </p>
    );
  }
  if (form === undefined) return <p className="mt-4 text-sm text-slate-500">{LOADING}</p>;

  // After a saved edit the form is fetched again, so the page shows what the server stored (new rows get their ids).
  const reload = async () => {
    await queryClient.invalidateQueries({ queryKey: checklistKeys.form(pk) });
    setNotice(true);
    setSession((value) => value + 1);
  };

  return <ChecklistEditor key={session} form={form} pk={pk} notice={notice} onSaved={reload} />;
}

function ChecklistEditor({
  form,
  pk,
  notice,
  onSaved,
}: {
  form: TemplateFormOut;
  pk: number | null;
  notice: boolean;
  onSaved: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const save = useSaveChecklist();
  const remove = useDeleteChecklist();
  // What the server stored (the baseline) and what the user has now.
  const [initial] = useState<ChecklistDraft>(() => draftOf(form));
  const [draft, setDraft] = useState<ChecklistDraft>(initial);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(notice);
  const [pending, setPending] = useState(false);
  // True while the delete confirm dialog is open: Save is disabled then, so it is never silently ignored.
  const [confirming, setConfirming] = useState(false);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);

  const locked = !form.can_change;
  // Dirty compares the raw typed state: valuesOf turns an invalid offset into 0, which would hide a typed change.
  const dirty = rawOf(draft) !== rawOf(initial);

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("checklist-form", dirty);
  useUnsavedGuard();

  const headingName = pk === null ? NEW_HEADING : initial.name || NEW_HEADING;
  useEffect(() => {
    const previous = document.title;
    document.title = headingName + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [headingName]);

  // Typing in a box drops that box's error and the saved note; the next save decides afresh.
  const changeHeader = (patch: Partial<ChecklistDraft>, names: string[]) => {
    setDraft((prev) => ({ ...prev, ...patch }));
    setSavedNote(false);
    setFieldErrors((prev) => withoutKeys(prev, (name) => names.includes(name)));
  };

  // Changing the kind keeps only the reasons the new kind offers; the other kind's ticks are dropped.
  const changeKind = (kind: string) => {
    setDraft((prev) => ({ ...prev, kind, reasons: dropForeignReasons(prev.reasons, kind, form) }));
    setSavedNote(false);
    setFieldErrors((prev) => withoutKeys(prev, (name) => name === "kind" || name === "reasons"));
  };

  // Any change to the rows drops the row errors: the next save checks the rows afresh.
  const changeRows = (tasks: ChecklistDraft["tasks"]) => {
    setDraft((prev) => ({ ...prev, tasks }));
    setSavedNote(false);
    setFieldErrors((prev) => withoutKeys(prev, isTaskKey));
  };

  // A refused save: its field errors under their boxes and rows, its form errors at the top (unknown field names go
  // there too), and the page scrolls to the first error. A refusal with no message gets the general save line.
  const refuse = (errors: Errors, messages: string[]) => {
    setSavedNote(false);
    setFieldErrors(errors);
    const stray = Object.entries(errors)
      .filter(([name]) => !HEADER_FIELDS.includes(name) && !isTaskKey(name))
      .flatMap(([, text]) => text);
    const all = [...messages, ...stray];
    setFormErrors(all.length > 0 ? all : Object.keys(errors).length > 0 ? [] : [SAVE_FAILED_TEXT]);
    const target = firstErrorTarget(errors);
    if (target) scrollToField(target);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || locked) return;
    // The task rows are checked here first: a wrong row is shown and nothing is sent.
    const local = clientErrors(draft.tasks);
    if (Object.keys(local).length > 0) {
      setSavedNote(false);
      setFormErrors([]);
      setFieldErrors(local);
      const target = firstErrorTarget(local);
      if (target) scrollToField(target);
      return;
    }
    inFlight.current = true;
    setPending(true);
    try {
      const result = await save.mutateAsync({ pk, values: valuesOf(draft) });
      if (result.ok) {
        if (pk === null && result.id !== null) {
          navigate(`${LIST_PATH}${result.id}/`);
          return;
        }
        await onSaved();
        return;
      }
      refuse(result.field_errors, result.form_errors);
    } catch (error) {
      const failure = error as Partial<ApiFailure>;
      refuse(failure.fieldErrors ?? {}, failure.formErrors ?? []);
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  };

  // «Устгах» asks first; the template and its rows go, the started checklists keep their copy.
  const removeTemplate = async () => {
    if (inFlight.current || pk === null) return;
    inFlight.current = true;
    setConfirming(true);
    try {
      const approved = await confirm(DELETE_TEXT);
      setConfirming(false);
      if (!approved) return;
      setPending(true);
      const result = await remove.mutateAsync(pk);
      if (result.ok) {
        navigate(LIST_PATH);
        return;
      }
      setFormErrors([SAVE_FAILED_TEXT]);
    } catch (error) {
      const messages = (error as Partial<ApiFailure>).formErrors ?? [];
      setFormErrors(messages.length > 0 ? messages : [SAVE_FAILED_TEXT]);
    } finally {
      setConfirming(false);
      inFlight.current = false;
      setPending(false);
    }
  };

  // A read-only template offers no delete, whatever can_delete says: the page disables everything it shows.
  const showDelete = pk !== null && form.can_delete && form.id !== null && !locked;
  const kindOptions = form.kinds.map((kind) => ({ value: kind.value, label: kind.label }));
  const ownerChoices = form.owner_choices;
  const messagesOf = (name: string) => fieldErrors[name] ?? [];

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className="text-violet-700 hover:underline">
          Админ хэсэг
        </AppLink>
        <span className="text-slate-400">/</span>
        <AppLink to={LIST_PATH} className="text-violet-700 hover:underline">
          Жагсаалт
        </AppLink>
      </nav>

      <h1 className="mt-3 text-xl font-semibold">{headingName}</h1>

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

        <div id="kind" className="space-y-1">
          <label htmlFor="kind-input" className="block text-sm font-medium text-slate-700">
            Төрөл *
          </label>
          <Select
            id="kind-input"
            name="kind"
            value={draft.kind}
            onChange={changeKind}
            options={kindOptions}
            required
            disabled={locked}
            ariaLabel="Төрөл"
            invalid={messagesOf("kind").length > 0 || undefined}
            className={SELECT_BOX}
          />
          {messagesOf("kind").map((message, index) => (
            <p key={index} className="text-sm text-red-600">
              {message}
            </p>
          ))}
        </div>

        <div id="name" className="space-y-1">
          <label htmlFor="name-input" className="block text-sm font-medium text-slate-700">
            Нэр *
          </label>
          <input
            id="name-input"
            name="name"
            type="text"
            value={draft.name}
            disabled={locked}
            required
            aria-invalid={messagesOf("name").length > 0 || undefined}
            onChange={(event) => changeHeader({ name: event.target.value }, ["name"])}
            className={FIELD_BOX}
          />
          {messagesOf("name").map((message, index) => (
            <p key={index} className="text-sm text-red-600">
              {message}
            </p>
          ))}
        </div>

        <div id="is_default" className="space-y-1">
          <Checkbox
            id="is-default-input"
            checked={draft.is_default}
            disabled={locked}
            label="Үндсэн загвар"
            onChange={(is_default) => changeHeader({ is_default }, ["is_default"])}
          />
          {messagesOf("is_default").map((message, index) => (
            <p key={index} className="text-sm text-red-600">
              {message}
            </p>
          ))}
        </div>

        <div id="active" className="space-y-1">
          <Checkbox
            id="active-input"
            checked={draft.active}
            disabled={locked}
            label="Идэвхтэй"
            onChange={(active) => changeHeader({ active }, ["active"])}
          />
          {messagesOf("active").map((message, index) => (
            <p key={index} className="text-sm text-red-600">
              {message}
            </p>
          ))}
        </div>

        <div id="reasons" className="space-y-1">
          <p className="text-sm font-medium text-slate-700">{REASONS_LABEL}</p>
          <ReasonChips
            choices={visibleReasons(form, draft.kind)}
            value={draft.reasons}
            disabled={locked}
            onChange={(reasons) => changeHeader({ reasons }, ["reasons"])}
          />
          {messagesOf("reasons").map((message, index) => (
            <p key={index} className="text-sm text-red-600">
              {message}
            </p>
          ))}
        </div>

        <section className="space-y-2 pt-2" aria-labelledby="task-rows-heading">
          <h2 id="task-rows-heading" className="text-base font-semibold">
            Даалгавар
          </h2>
          <TaskRowsEditor
            rows={draft.tasks}
            ownerChoices={ownerChoices}
            errors={fieldErrors}
            disabled={locked}
            onChange={changeRows}
          />
        </section>

        <div className="flex flex-wrap items-center gap-2 pt-2">
          {showDelete ? (
            <button
              type="button"
              disabled={pending}
              onClick={() => void removeTemplate()}
              className={`${DELETE_BUTTON_CLASS} mr-auto`}
            >
              {DELETE_BUTTON}
            </button>
          ) : null}
          {locked ? <p className="mr-auto text-sm text-slate-500">{READ_ONLY_NOTE}</p> : null}
          {locked ? null : (
            <button type="submit" disabled={pending || confirming} className={SAVE_BUTTON_CLASS}>
              {SAVE_BUTTON}
            </button>
          )}
        </div>
      </form>
    </>
  );
}
