import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { useDeleteRole, useRoleForm, useSaveRole, type RoleSaveIn } from "../../../api/adminAccounts";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";
import { confirm } from "../../../widgets/confirm";
import { BOXED } from "../../../widgets/FormFields";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { PermissionPicker } from "./PermissionPicker";

// One permission group (role) of the admin panel: the add form (/admin-app/roles/new/) or the edit form of role :pk
// (/admin-app/roles/:pk/). The name and the ticked permissions are the role's own; the cards come from the API. A
// built-in role keeps its name (shown as text). A refused save keeps the typed values and shows the messages under
// their boxes. A saved edit stays here with a note; a saved add goes to the new role's page.

const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const DELETE_TEXT = "Энэ бүлгийг устгах уу?";
const BUILTIN_HELP = "Үндсэн эрхийн бүлгийн нэрийг өөрчилж болохгүй.";
const IN_USE_TEXT = "Энэ бүлэгт хэрэглэгч байгаа тул устгах боломжгүй.";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const DELETE_BUTTON_CLASS = "min-h-11 rounded px-3 py-2 text-red-600 hover:bg-red-50 disabled:opacity-60";
const NAME_INPUT_CLASS = `${BOXED} min-h-11`;

type Errors = Record<string, string[]>;

// The values a role form holds: its name and its ticked permission ids (sorted).
interface RoleValues {
  name: string;
  ticks: number[];
}

function sortedIds(ids: number[]): number[] {
  return [...ids].sort((a, b) => a - b);
}

function sameIds(a: number[], b: number[]): boolean {
  const left = sortedIds(a);
  const right = sortedIds(b);
  return left.length === right.length && left.every((id, index) => id === right[index]);
}

// The route's page. The form state belongs to one role, so a change of pk (a saved add opens the new role's page on the
// same component instance) remounts the form with fresh state: nothing typed, pending or in flight carries over.
export function RoleFormPage() {
  const { pk } = useParams();
  return <RoleForm key={pk ?? "new"} />;
}

function RoleForm() {
  const { pk: pkParam } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const nameId = useId();
  // The edit route's pk, as a number. The add route has no pk. A pk that is not a whole number is not a role.
  const pk = pkParam === undefined ? undefined : Number(pkParam);
  const badPk = pk !== undefined && !Number.isInteger(pk);
  const formPk = badPk ? undefined : pk;

  const query = useRoleForm(formPk);
  const data = query.data;
  const saveRole = useSaveRole(formPk);
  // Only the edit form of a role with an id shows «Устгах»; the id is 0 otherwise and the button is hidden.
  const deleteRole = useDeleteRole(data?.id ?? 0);

  // What the user typed or ticked since the last load; null means "as loaded".
  const [nameEdit, setNameEdit] = useState<string | null>(null);
  const [ticksEdit, setTicksEdit] = useState<number[] | null>(null);
  // The values of the last saved edit, until the form refetch brings the stored ones.
  const [saved, setSaved] = useState<RoleValues | null>(null);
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

  const baseline: RoleValues =
    data === undefined ? { name: "", ticks: [] } : (saved ?? { name: data.name, ticks: data.permission_ids });
  const valueName = nameEdit ?? baseline.name;
  const valueTicks = ticksEdit ?? baseline.ticks;
  const dirty = valueName !== baseline.name || !sameIds(valueTicks, baseline.ticks);

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("role-form", dirty);
  useUnsavedGuard();

  // The page's title, as the other pages set it; the previous title comes back on leave.
  const label = data?.label;
  useEffect(() => {
    if (label === undefined) return;
    const previous = document.title;
    document.title = label + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [label]);

  // Typing in the name box drops its error and the saved note; the next save decides afresh.
  const setName = (name: string) => {
    setNameEdit(name);
    setSavedNote(false);
    setFieldErrors((prev) => withoutKey(prev, "name"));
  };

  // A tick change drops the picker's error and the saved note, as typing does.
  const setTicks = (ticks: number[]) => {
    setTicksEdit(ticks);
    setSavedNote(false);
    setFieldErrors((prev) => withoutKey(prev, "permission_ids"));
  };

  // A refused save: its field errors under their boxes, its form errors at the top. A refusal with neither gets the
  // general save message.
  const refuse = (fe: Errors, messages: string[]) => {
    setFieldErrors(fe);
    setFormErrors(messages.length > 0 ? messages : Object.keys(fe).length > 0 ? [] : [SAVE_FAILED_TEXT]);
  };

  // A role id that is not a whole number, or an unknown role (the query fails), gets the not-found screen below.
  if (badPk) return <NotFound />;

  // A user without the right is refused on the first request, and an unknown role is not found (as the others).
  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined) return;
    // The in-flight mark is set before the request, so a second click in the same tick sends nothing.
    inFlight.current = true;
    setPending(true);
    try {
      const values: RoleSaveIn = { name: valueName, permission_ids: sortedIds(valueTicks) };
      const result = await saveRole.mutateAsync(values);
      if (result.ok) {
        if (formPk === undefined && result.id !== null) {
          setNameEdit(null);
          setTicksEdit(null);
          navigate(`/admin-app/roles/${result.id}/`);
          return;
        }
        setSaved({ name: values.name, ticks: values.permission_ids });
        setNameEdit(null);
        setTicksEdit(null);
        setFieldErrors({});
        setFormErrors([]);
        setSavedNote(true);
        // The form itself is refreshed, so the page shows the stored values and the next visit is current.
        void queryClient.invalidateQueries({ queryKey: ["accounts", "roles", "form"] });
        return;
      }
      setSavedNote(false);
      refuse(result.field_errors, result.form_errors);
    } catch (error) {
      setSavedNote(false);
      const failure = error as Partial<ApiFailure>;
      refuse(failure.fieldErrors ?? {}, failure.formErrors ?? []);
    } finally {
      // Every outcome (saved, refused, failed, or a route change) clears the in-flight mark and the pending state.
      inFlight.current = false;
      setPending(false);
    }
  };

  // «Устгах» asks first; a role in use is refused and the page stays with the message.
  const remove = async () => {
    if (inFlight.current || data === undefined || data.id === null) return;
    // The in-flight mark guards the question too; the buttons are disabled only once the user has confirmed.
    inFlight.current = true;
    try {
      if (!(await confirm(DELETE_TEXT))) return;
      setPending(true);
      const result = await deleteRole.mutateAsync();
      if (result.ok) {
        navigate("/admin-app/roles/");
        return;
      }
      setFormErrors([SAVE_FAILED_TEXT]);
    } catch (error) {
      const messages = (error as Partial<ApiFailure>).formErrors ?? [];
      setFormErrors(messages.length > 0 ? messages : [SAVE_FAILED_TEXT]);
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  };

  // A built-in role is never renamed or deleted; a role with users is not deleted either (the line says why).
  const showDelete =
    data !== undefined && formPk !== undefined && data.id !== null && data.can_delete && !data.builtin && data.user_count === 0;
  // The server sets can_delete false whenever users exist, so the line does not depend on can_delete.
  const showInUse = data !== undefined && formPk !== undefined && !data.builtin && data.user_count > 0;
  // The name is text for a built-in role and for a read-only form; only a changeable custom role has a box.
  const nameIsText = data !== undefined && (data.builtin || !data.can_change);

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className="text-violet-700 hover:underline">
          Админ хэсэг
        </AppLink>
        <span className="text-slate-400">/</span>
        <AppLink to="/admin-app/roles/" className="text-violet-700 hover:underline">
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
          <h1 className="mt-3 text-xl font-semibold">{data.label}</h1>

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

            {nameIsText ? (
              <div className="space-y-1">
                <p className="text-sm font-medium text-slate-700">Нэр</p>
                <p className="min-h-11 py-2 text-sm text-slate-800">{data.name}</p>
                {data.builtin ? <p className="text-sm text-slate-500">{BUILTIN_HELP}</p> : null}
              </div>
            ) : (
              <div>
                <label htmlFor={nameId} className="block text-sm font-medium text-slate-700">
                  Нэр *
                </label>
                <input
                  id={nameId}
                  type="text"
                  value={valueName}
                  onChange={(e) => setName(e.target.value)}
                  aria-invalid={fieldErrors.name ? true : undefined}
                  aria-describedby={fieldErrors.name ? `${nameId}-error` : undefined}
                  className={`${NAME_INPUT_CLASS} mt-1`}
                />
                {fieldErrors.name?.map((message, index) => (
                  <p key={index} id={`${nameId}-error`} className="mt-1 text-sm text-red-600">
                    {message}
                  </p>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <PermissionPicker
                cards={data.cards}
                ticked={valueTicks}
                onChange={setTicks}
                disabled={!data.can_change}
              />
              {fieldErrors.permission_ids?.map((message, index) => (
                <p key={index} className="text-sm text-red-600">
                  {message}
                </p>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-2">
              {showDelete ? (
                <button
                  type="button"
                  disabled={pending}
                  onClick={() => void remove()}
                  className={`${DELETE_BUTTON_CLASS} mr-auto`}
                >
                  Устгах
                </button>
              ) : null}
              {showInUse ? <p className="mr-auto text-sm text-slate-500">{IN_USE_TEXT}</p> : null}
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

// A copy of the errors without one key (the box the user just typed in).
function withoutKey(errors: Errors, key: string): Errors {
  if (!(key in errors)) return errors;
  return Object.fromEntries(Object.entries(errors).filter(([name]) => name !== key));
}
