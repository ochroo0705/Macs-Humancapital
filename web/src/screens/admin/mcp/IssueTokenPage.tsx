import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { isNotInPlan, useAdminMcpPlan, useIssueToken, useTokenForm } from "../../../api/adminMcp";
import type { AdminFieldOut } from "../../../api/adminPanel";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { useUnsavedFlag, useUnsavedGuard } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { AdminField } from "../AdminField";
import { TokenShownPanel } from "./TokenShownPanel";
import { NotInPlanPanel } from "./NotInPlanPanel";
import { AdminBack } from "../AdminBack";

// The issue page of an MCP access token (/admin-app/mcp-tokens/new/). The user and the name are sent; the raw token comes
// back once and is shown by TokenShownPanel. Leaving the page (or «Болсон») drops it: it is kept only in this page's state.
// Tokens are revoked from the list, never deleted (docs/UI_RULES.md §6a).

const LIST_PATH = "/admin-app/mcp-tokens/";
const TITLE = "AI холболтын токен үүсгэх";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const NO_ADD = "Токен үүсгэх эрх танд алга.";
const PICK_USER = "Хэрэглэгч сонгоно уу.";
const PICK_PLACEHOLDER = "Сонгоно уу";
const CANCEL = "Болих";
const NAV_LINK = "inline-flex min-h-11 items-center text-violet-700 hover:underline";
const ISSUE_BUTTON_CLASS =
  "min-h-11 rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700 disabled:opacity-60";

type Errors = Record<string, string[]>;

// The name and the user as AdminField boxes (the same look as the admin forms).
const NAME_FIELD: AdminFieldOut = {
  name: "name",
  label: "Нэр",
  kind: "text",
  required: true,
  help: "Токен хаана ашиглагдахыг танихуйц нэр (жишээ: Claude Desktop).",
  choices: [],
  value: "",
  readonly: false,
};

export function IssueTokenPage(): ReactNode {
  const navigate = useNavigate();
  const query = useTokenForm();
  const plan = useAdminMcpPlan();
  const issue = useIssueToken();
  const data = query.data;

  const [userId, setUserId] = useState("");
  const [name, setName] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Errors>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  // The raw token of a successful issue. Held only here; gone when the page is left.
  const [issued, setIssued] = useState<string | null>(null);
  // Set when an issue answers not_in_plan: the page then shows the plan notice instead of the form.
  const [refusedByPlan, setRefusedByPlan] = useState(false);

  // A plan read that FAILS does not hide the form: the server still refuses an issue outside the plan.
  const notInPlan = refusedByPlan || plan.data?.in_plan === false;

  // Typed text that is not saved yet asks before the page is left (unsaved.ts).
  useUnsavedFlag("mcp-token-form", issued === null && !notInPlan && (userId !== "" || name !== ""));
  useUnsavedGuard();

  if (query.isError && data === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (issue.isPending || data === undefined) return;
    if (userId === "") {
      setFieldErrors({ user: [PICK_USER] });
      setFormErrors([]);
      return;
    }
    try {
      const result = await issue.mutateAsync({ userId: Number(userId), name });
      if (result.ok && result.token) {
        setIssued(result.token);
        setFieldErrors({});
        setFormErrors([]);
        return;
      }
      setFieldErrors(result.field_errors);
      setFormErrors(
        result.form_errors.length > 0
          ? result.form_errors
          : Object.keys(result.field_errors).length > 0
            ? []
            : [SAVE_FAILED_TEXT],
      );
    } catch (error) {
      if (isNotInPlan(error)) {
        setRefusedByPlan(true);
        setFieldErrors({});
        setFormErrors([]);
        return;
      }
      const failure = error as Partial<ApiFailure>;
      setFieldErrors(failure.fieldErrors ?? {});
      setFormErrors(failure.formErrors && failure.formErrors.length > 0 ? failure.formErrors : [SAVE_FAILED_TEXT]);
    }
  };

  const userField: AdminFieldOut = {
    name: "user",
    label: "Хэрэглэгч",
    kind: "choice",
    required: true,
    help: "Токен энэ хэрэглэгчийн эрхээр ажиллана.",
    value: userId,
    readonly: false,
    choices: [
      { value: "", label: PICK_PLACEHOLDER },
      ...(data?.users ?? []).map((user) => ({ value: user.value, label: user.label })),
    ],
  };

  return (
    <>
      <AdminBack to={LIST_PATH} />

      {data === undefined ? (
        query.isError ? (
          <p role="alert" className="mt-4 text-sm text-red-600">
            {LOAD_FAILED}
          </p>
        ) : (
          <p className="mt-4 text-sm text-slate-500">{LOADING}</p>
        )
      ) : plan.isPending && !refusedByPlan ? (
        // The form is not drawn until the plan is known, so it never flashes before the notice.
        <p className="mt-4 text-sm text-slate-500">{LOADING}</p>
      ) : (
        <>
          <h1 className="mt-3 text-xl font-semibold">{TITLE}</h1>

          {issued !== null ? (
            <TokenShownPanel token={issued} onDone={() => navigate(LIST_PATH)} />
          ) : notInPlan ? (
            <NotInPlanPanel backTo={LIST_PATH} />
          ) : data.can_add ? (
            <form noValidate className="mt-4 max-w-2xl space-y-4" onSubmit={submit}>
              {formErrors.length > 0 ? (
                <div role="alert" className="rounded bg-red-50 p-2 text-sm text-red-700">
                  {formErrors.map((message, index) => (
                    <p key={index}>{message}</p>
                  ))}
                </div>
              ) : null}

              <AdminField
                field={userField}
                value={userId}
                error={fieldErrors.user}
                onChange={(value) => {
                  setUserId(value);
                  setFieldErrors((prev) => ({ ...prev, user: [] }));
                }}
              />
              <AdminField
                field={NAME_FIELD}
                value={name}
                error={fieldErrors.name}
                onChange={(value) => {
                  setName(value);
                  setFieldErrors((prev) => ({ ...prev, name: [] }));
                }}
              />

              <div className="flex items-center gap-3 pt-2">
                <AppLink to={LIST_PATH} className={NAV_LINK}>
                  {CANCEL}
                </AppLink>
                <button type="submit" disabled={issue.isPending} className={ISSUE_BUTTON_CLASS}>
                  Токен үүсгэх
                </button>
              </div>
            </form>
          ) : (
            <p role="status" className="mt-4 text-sm text-slate-600">
              {NO_ADD}
            </p>
          )}
        </>
      )}
    </>
  );
}
