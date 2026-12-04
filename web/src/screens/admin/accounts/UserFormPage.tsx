import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import {
  useDeleteUser,
  useResetPassword,
  useSaveUser,
  useUserForm,
  type UserFormOut,
  type UserIn,
} from "../../../api/adminAccounts";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { formatDateTime } from "../../../lib/formatDate";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";
import { confirm } from "../../../widgets/confirm";
import { Checkbox, Toggle } from "../../../widgets/Checkbox";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { PermissionPicker } from "./PermissionPicker";
import { ScopeBlock } from "./ScopeBlock";
import { UserPasswordPanel } from "./UserPasswordPanel";
import { directToSave, effectivePermissions, type EffectivePerm } from "./permLogic";
import { ErrorLines, HELP, SWITCHES, TextField } from "./UserFormFields";
import {
  EMPTY_VALUES,
  INFO_KEYS,
  RIGHTS_KEYS,
  sameValues,
  sortedIds,
  toggleId,
  valuesOf,
  withoutKeys,
  type Errors,
  type TabKey,
  type UserValues,
} from "./UserFormValues";
import { UserTabs } from "./UserTabs";
import { usePasswordShown } from "./usePasswordShown";

// One user of MACS Human Capital: the add form (/admin-app/users/new/) or the edit form of user :pk
// (/admin-app/users/:pk/). Two tabs: «Хувийн мэдээлэл» (names, e-mail, scope) and «Эрхүүд» (the three switches, the
// roles and the direct permissions). The rules are the server's (flags_locked, can_delete, ...); this page sends the
// values and shows what comes back. A refused save keeps the typed values. A saved edit stays here with a note.
// A saved add shows the one-time temporary password panel first; «Болсон» clears the password and only then goes to
// the new user's page. «Түр нууц үг үүсгэх» on an edit resets the password the same way and stays on the page.
// The password lives in this page's state while the panel is open, and nowhere else (docs/UI_RULES.md §6a).

const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const SAVED_TEXT = "Хадгалагдлаа";
const DELETE_TEXT = "Энэ хэрэглэгчийг устгах уу?";
const RESET_BUTTON = "Түр нууц үг үүсгэх";
const SCOPE_TITLE = "Үзэх хүрээ";
const ALL_RIGHTS_TEXT = "Бүх эрхтэй";
const ROLES_LEGEND = "Бүлэг";
const ROLES_HELP = "Бүлгийн эрх доорх жагсаалтад түгжигдэж харагдана. Бүлгээс хасвал тэр эрх хасагдана.";
const NO_ROLES_TEXT = "Бүлэг бүртгэгдээгүй.";
const EMPTY_DATE = "—";
const SAVE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";
const RESET_BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-4 py-2 text-sm text-slate-800 hover:bg-slate-50 disabled:opacity-60";
const DELETE_BUTTON_CLASS = "min-h-11 rounded px-3 py-2 text-red-600 hover:bg-red-50 disabled:opacity-60";

// The route /admin-app/users/new/ and /admin-app/users/:pk/ render the same element, so React keeps one mounted instance
// across a saved add's move to the new user's page. The body is therefore keyed by the route's pk: after the move it
// mounts fresh, so no pending flag, in-flight ref, password panel state or edit left from the add form carries over.
export function UserFormPage() {
  const { pk } = useParams();
  return <UserFormBody key={pk ?? "new"} />;
}

function UserFormBody() {
  const { pk: pkParam } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const baseId = useId();
  // The edit route's pk, as a number. The add route has no pk. A pk that is not a whole number is not a user.
  const pk = pkParam === undefined ? undefined : Number(pkParam);
  const badPk = pk !== undefined && !Number.isInteger(pk);
  const formPk = badPk ? undefined : pk;

  const query = useUserForm(formPk);
  const data = query.data;
  const saveUser = useSaveUser(formPk);
  // Only a saved user with an id shows «Устгах»; the id is 0 otherwise and the button is hidden.
  const deleteUser = useDeleteUser(data?.id ?? 0);
  // The reset is for the edit route only; the add route passes 0 and never shows the button.
  const resetUser = useResetPassword(formPk ?? 0);

  const [tab, setTab] = useState<TabKey>("info");
  // What the user typed or ticked since the last load: only the changed keys.
  const [edit, setEdit] = useState<Partial<UserValues>>({});
  // The values of the last saved edit, until the form refetch brings the stored ones.
  const [saved, setSaved] = useState<UserValues | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [savedNote, setSavedNote] = useState(false);
  const [pending, setPending] = useState(false);
  // A ref, not state: a second click in the same tick sends nothing.
  const inFlight = useRef(false);
  // The temporary password on screen (usePasswordShown.ts); null when no panel is open.
  const passwords = usePasswordShown({ formPk, reset: resetUser, setPending, setFormErrors });
  const shown = passwords.shown;
  // «Болсон» sets the target here; the navigation runs after the commit, so the password is out of the DOM by then.
  const [leaveTo, setLeaveTo] = useState<string | null>(null);
  useEffect(() => {
    if (leaveTo === null) return;
    setLeaveTo(null);
    navigate(leaveTo);
  }, [leaveTo, navigate]);

  // A new form from the server (after a save, or another visit) drops the remembered saved values.
  useEffect(() => {
    setSaved(null);
  }, [data]);

  const baseline: UserValues = data === undefined ? EMPTY_VALUES : (saved ?? valuesOf(data));
  const values: UserValues = { ...baseline, ...edit };
  const dirty = data !== undefined && !sameValues(values, baseline);

  // The unsaved registry (unsaved.ts): the app's leave question and the browser's close guard read it.
  useUnsavedFlag("user-form", dirty);
  useUnsavedGuard();

  // The page's title, as the other pages set it; the previous title comes back on leave.
  const formTitle = data?.title;
  useEffect(() => {
    if (formTitle === undefined) return;
    const previous = document.title;
    document.title = formTitle + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [formTitle]);

  // A change drops the saved note and the errors of the boxes it touches; the next save decides afresh.
  const change = (patch: Partial<UserValues>) => {
    setEdit((prev) => ({ ...prev, ...patch }));
    setSavedNote(false);
    setFieldErrors((prev) =>
      withoutKeys(
        prev,
        Object.keys(patch).map((key) => (key === "direct" ? "permission_ids" : key)),
      ),
    );
  };

  // A refused save: its field errors under their boxes, its other messages at the top, and the page jumps to the tab
  // of the first field error. A refusal with nothing to show gets the general save message.
  const refuse = (fe: Errors, messages: string[]) => {
    setFieldErrors(fe);
    const known = [...INFO_KEYS, ...RIGHTS_KEYS];
    const stray = Object.entries(fe)
      .filter(([key]) => !known.includes(key))
      .flatMap(([, lines]) => lines);
    const all = [...messages, ...stray];
    setFormErrors(all.length > 0 || Object.keys(fe).length > 0 ? all : [SAVE_FAILED_TEXT]);
    if (INFO_KEYS.some((key) => (fe[key]?.length ?? 0) > 0)) setTab("info");
    else if (RIGHTS_KEYS.some((key) => (fe[key]?.length ?? 0) > 0)) setTab("rights");
  };

  // A user id that is not a whole number, or an unknown user (the query fails), gets the not-found screen below.
  if (badPk) return <NotFound />;

  // A user without the right is refused on the first request, and an unknown user is not found (as the others).
  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  // The effective permissions of the values as they are now: the roles ticked here and the direct ticks.
  const effective = data === undefined ? new Map<number, EffectivePerm>() : effectivePermissions(data.roles, values.group_ids, values.direct);
  // The role-given permissions show ticked and greyed in the picker, with the role names in their title.
  const locked = new Map<number, string[]>();
  effective.forEach((entry, id) => {
    if (entry.fromRoles.length > 0) locked.set(id, entry.fromRoles);
  });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (inFlight.current || data === undefined || shown !== null || passwords.resetBusy()) return;
    // The in-flight mark is set before the request, so a second click in the same tick sends nothing.
    inFlight.current = true;
    setPending(true);
    let closing = false;
    try {
      const body: UserIn = {
        username: values.username,
        first_name: values.first_name,
        last_name: values.last_name,
        email: values.email,
        is_active: values.is_active,
        is_staff: values.is_staff,
        is_superuser: values.is_superuser,
        group_ids: sortedIds(values.group_ids),
        // The direct ids as ticked now; a role-only id is dropped (directToSave), a direct tick of a role-given id stays.
        permission_ids: directToSave(effective, new Set(values.direct)),
        scope: values.scope,
      };
      const result = await saveUser.mutateAsync(body);
      if (result.ok) {
        if (formPk === undefined && result.id !== null) {
          // The guard stays set: the page is leaving (or the password panel is open), and a second click must not send again.
          closing = true;
          setEdit({});
          const leaveTo = `/admin-app/users/${result.id}/`;
          if (result.temp_password) {
            // The panel comes first; «Болсон» clears the password and only then goes to leaveTo.
            passwords.show({ username: values.username, password: result.temp_password, leaveTo });
          } else {
            navigate(leaveTo);
          }
          return;
        }
        setSaved(values);
        setEdit({});
        setFieldErrors({});
        setFormErrors([]);
        setSavedNote(true);
        // The form itself is refreshed, so the page shows the stored values and the next visit is current.
        void queryClient.invalidateQueries({ queryKey: ["accounts", "users", "form"] });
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

  // «Болсон» on the password panel. Both mutation observers drop their results first (reset), so react-query keeps no
  // copy of the password; then the password leaves the page's state (passwords.close), and only after the commit does
  // the effect above open a saved add's new user. A reset has no target and the page stays.
  const closePassword = () => {
    saveUser.reset();
    resetUser.reset();
    const target = passwords.close();
    inFlight.current = false;
    setPending(false);
    if (target !== null) setLeaveTo(target);
  };

  // «Устгах» asks first; a refused delete keeps the page with the message.
  const remove = async () => {
    if (inFlight.current || data === undefined || data.id === null) return;
    // The in-flight mark guards the question too; the buttons are disabled only once the user has confirmed.
    inFlight.current = true;
    let closing = false;
    try {
      if (!(await confirm(DELETE_TEXT))) return;
      setPending(true);
      const result = await deleteUser.mutateAsync();
      if (result.ok) {
        closing = true;
        navigate("/admin-app/users/");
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

  const canChange = data?.can_change ?? false;
  const showDelete = data !== undefined && data.id !== null && data.can_delete;
  const showReset = formPk !== undefined && canChange;
  // A saved add's panel hides the form, so no second add can be offered while the password is on screen.
  const addPanelOpen = shown !== null && shown.leaveTo !== null;
  const flagsDisabled = !canChange || (data?.flags_locked ?? false);
  const superuserDisabled = flagsDisabled || !(data?.can_set_superuser ?? false);
  const fieldError = (key: string) => fieldErrors[key] ?? [];
  const errorTabs: Record<TabKey, boolean> = {
    info: INFO_KEYS.some((key) => fieldError(key).length > 0),
    rights: RIGHTS_KEYS.some((key) => fieldError(key).length > 0),
  };

  return (
    <>
      <nav className="flex flex-wrap items-center gap-2 text-sm" aria-label="Замын хэсэг">
        <AppLink to="/admin-app/" className="text-violet-700 hover:underline">
          Админ хэсэг
        </AppLink>
        <span className="text-slate-400">/</span>
        <AppLink to="/admin-app/users/" className="text-violet-700 hover:underline">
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

          {addPanelOpen ? null : (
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

              <UserTabs active={tab} errorTabs={errorTabs} onSelect={setTab} baseId={baseId} />

              <div id={`${baseId}-panel`} role="tabpanel" aria-labelledby={`${baseId}-tab-${tab}`} className="space-y-4">
                {tab === "info" ? (
                  <>
                    <TextField
                      id={`${baseId}-username`}
                      label="Нэвтрэх нэр *"
                      value={values.username}
                      onChange={(username) => change({ username })}
                      errors={fieldError("username")}
                      disabled={!canChange}
                    />
                    <TextField
                      id={`${baseId}-first-name`}
                      label="Нэр"
                      value={values.first_name}
                      onChange={(first_name) => change({ first_name })}
                      errors={fieldError("first_name")}
                      disabled={!canChange}
                    />
                    <TextField
                      id={`${baseId}-last-name`}
                      label="Овог"
                      value={values.last_name}
                      onChange={(last_name) => change({ last_name })}
                      errors={fieldError("last_name")}
                      disabled={!canChange}
                    />
                    <TextField
                      id={`${baseId}-email`}
                      label="И-мэйл"
                      type="email"
                      value={values.email}
                      onChange={(email) => change({ email })}
                      errors={fieldError("email")}
                      disabled={!canChange}
                    />

                    <div className="space-y-2">
                      <p className="text-sm font-medium text-slate-700">{SCOPE_TITLE}</p>
                      <ScopeBlock
                        value={values.scope}
                        branches={data.branches}
                        departments={data.departments}
                        onChange={(scope) => change({ scope })}
                        error={fieldError("scope")}
                        disabled={!canChange}
                      />
                    </div>

                    {data.is_new ? null : (
                      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                        <dt className="text-slate-500">Сүүлд нэвтэрсэн</dt>
                        <dd className="text-slate-800">
                          {data.last_login === "" ? EMPTY_DATE : formatDateTime(data.last_login)}
                        </dd>
                        <dt className="text-slate-500">Бүртгүүлсэн</dt>
                        <dd className="text-slate-800">
                          {data.date_joined === "" ? EMPTY_DATE : formatDateTime(data.date_joined)}
                        </dd>
                      </dl>
                    )}
                  </>
                ) : (
                  <>
                    <div className="space-y-3">
                      {SWITCHES.map(({ key, label, help }) => (
                        <div key={key}>
                          <Toggle
                            label={label}
                            checked={values[key]}
                            disabled={key === "is_superuser" ? superuserDisabled : flagsDisabled}
                            onChange={(next) => change({ [key]: next } as Partial<UserValues>)}
                          />
                          <p className={HELP}>{help}</p>
                          <ErrorLines messages={fieldError(key)} />
                        </div>
                      ))}
                      {data.flags_locked ? <p className={HELP}>{data.flags_note}</p> : null}
                    </div>

                    <fieldset disabled={!canChange} className="min-w-0 space-y-1">
                      <legend className="text-sm font-medium text-slate-800">{ROLES_LEGEND}</legend>
                      <p className={HELP}>{ROLES_HELP}</p>
                      <div className="mt-1 rounded-lg border border-slate-200 bg-surface px-2">
                        {data.roles.length === 0 ? (
                          <p className="py-2 text-sm text-slate-500">{NO_ROLES_TEXT}</p>
                        ) : (
                          data.roles.map((role) => (
                            <Checkbox
                              key={role.id}
                              label={role.label}
                              checked={values.group_ids.includes(role.id)}
                              disabled={!canChange}
                              onChange={(on) => change({ group_ids: toggleId(values.group_ids, role.id, on) })}
                            />
                          ))
                        )}
                      </div>
                    </fieldset>
                    <ErrorLines messages={fieldError("group_ids")} />

                    {values.is_superuser ? (
                      <p className="text-sm text-slate-700">{ALL_RIGHTS_TEXT}</p>
                    ) : (
                      <PermissionPicker
                        cards={data.cards}
                        ticked={values.direct}
                        locked={locked}
                        onChange={(direct) => change({ direct })}
                        disabled={!canChange}
                      />
                    )}
                    {/* Outside the picker branch: a refused permission_ids must show even while is_superuser is on. */}
                    <ErrorLines messages={fieldError("permission_ids")} />
                  </>
                )}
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
                {showReset ? (
                  <button
                    type="button"
                    disabled={pending}
                    onClick={() => void passwords.resetPassword()}
                    className={showDelete ? RESET_BUTTON_CLASS : `${RESET_BUTTON_CLASS} mr-auto`}
                  >
                    {RESET_BUTTON}
                  </button>
                ) : null}
                {canChange ? (
                  <button type="submit" disabled={pending} className={SAVE_BUTTON_CLASS}>
                    Хадгалах
                  </button>
                ) : null}
              </div>
            </form>
          )}

          {shown !== null ? (
            <UserPasswordPanel username={shown.username} password={shown.password} onDone={closePassword} />
          ) : null}
        </>
      )}
    </>
  );
}
