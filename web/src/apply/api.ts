// The public self-form's calls to /api/v1/apply/<token>. Plain fetch: no cookies, no cache, no CSRF token (the link
// is the key). Every call resolves to a result union; a refusal or a failure is data, never a thrown error.
import type { components } from "../api/schema";
import type { Answers, ApplyPageOut } from "./formState";

export type { ApplyPageOut } from "./formState";
type ApplyOut = components["schemas"]["ApplyOut"];
type ApplySubmitOut = components["schemas"]["ApplySubmitOut"];

const API = "/api/v1/apply";
// The token is a 20-64 character secret of [A-Za-z0-9_-]; anything else is not a link and gets no request.
const TOKEN_PATH = /^\/apply\/([A-Za-z0-9_-]{20,64})\/$/;

export function tokenOf(pathname: string): string | null {
  return TOKEN_PATH.exec(pathname)?.[1] ?? null;
}

// `lines` is every message the server sent with a failure (empty when it sent none), so a caller can show it.
export type FailedResult = { kind: "failed"; lines: string[] };

export type LoadResult =
  | { kind: "open"; page: ApplyPageOut }
  | { kind: "closed" }
  | { kind: "notFound" }
  | { kind: "tooMany" }
  | FailedResult;

export type DraftResult =
  | { kind: "saved" }
  | { kind: "closed" }
  | { kind: "notFound" }
  | { kind: "tooMany" }
  | { kind: "tooLarge" }
  | { kind: "refused"; errors: Record<string, string[]> }
  | FailedResult;

export type SubmitInput = {
  answers: Answers;
  agreedCorrect: boolean;
  consent: boolean;
  noticeDigest: string;
  photo: File | null;
};

export type SubmitResult =
  | { kind: "done" }
  | { kind: "closed" }
  | { kind: "notFound" }
  | { kind: "tooMany" }
  // `detail` is the server's line for the size cap or the field count (two different messages).
  | { kind: "tooLarge"; detail: string }
  | { kind: "refused"; errors: Record<string, string[]>; whole: string[]; page: ApplyPageOut }
  | FailedResult;

const NO_STORE = { credentials: "omit", cache: "no-store" } as const;

// The answers every call gives for an unknown link and for too many unknown links.
function commonFailure(status: number): { kind: "notFound" } | { kind: "tooMany" } | null {
  if (status === 404) return { kind: "notFound" };
  if (status === 429) return { kind: "tooMany" };
  return null;
}

async function readJson<T>(response: Response): Promise<T | null> {
  try {
    return (await response.json()) as T;
  } catch {
    return null;
  }
}

// Every message in a server `errors` map, flattened in order.
function linesOf(errors: Record<string, string[]> | undefined): string[] {
  return Object.values(errors ?? {}).flat();
}

function failed(lines: string[] = []): FailedResult {
  return { kind: "failed", lines };
}

export async function loadForm(token: string): Promise<LoadResult> {
  try {
    const response = await fetch(`${API}/${token}`, { method: "GET", ...NO_STORE });
    const common = commonFailure(response.status);
    if (common) return common;
    if (!response.ok) return failed();
    const body = await readJson<ApplyOut>(response);
    if (body?.state === "closed") return { kind: "closed" };
    if (body?.state === "open" && body.page) return { kind: "open", page: body.page };
    return failed();
  } catch {
    return failed();
  }
}

export async function saveDraft(token: string, answers: Answers): Promise<DraftResult> {
  try {
    const response = await fetch(`${API}/${token}/draft`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
      ...NO_STORE,
    });
    if (response.ok) return { kind: "saved" };
    const common = commonFailure(response.status);
    if (common) return common;
    if (response.status === 409) return { kind: "closed" };
    if (response.status === 413) return { kind: "tooLarge" };
    if (response.status === 400) {
      // A refusal with per-input or whole-list errors is data; a bare bad_request code is a failure.
      const body = await readJson<{ errors?: Record<string, string[]> }>(response);
      if (body?.errors) return { kind: "refused", errors: body.errors };
      return failed();
    }
    return failed();
  } catch {
    return failed();
  }
}

export async function submitForm(token: string, input: SubmitInput): Promise<SubmitResult> {
  // The ticks are sent only when on; the server reads any non-empty text as on.
  const form = new FormData();
  form.append("answers", JSON.stringify(input.answers));
  if (input.agreedCorrect) form.append("agreed_correct", "1");
  if (input.consent) form.append("consent", "1");
  form.append("notice_digest", input.noticeDigest);
  if (input.photo) form.append("photo", input.photo);
  try {
    const response = await fetch(`${API}/${token}/submit`, { method: "POST", body: form, ...NO_STORE });
    const common = commonFailure(response.status);
    if (common) return common;
    if (response.status === 413) {
      const body = await readJson<{ detail?: string }>(response);
      return { kind: "tooLarge", detail: body?.detail ?? "" };
    }
    if (response.status === 400) {
      // The shape error (errors.answers) and any other line the server sent are kept on the failure.
      const body = await readJson<{ errors?: Record<string, string[]> }>(response);
      return failed(linesOf(body?.errors));
    }
    if (!response.ok) return failed();
    const body = await readJson<ApplySubmitOut>(response);
    if (body?.state === "done") return { kind: "done" };
    if (body?.state === "closed") return { kind: "closed" };
    if (body?.state === "open" && body.ok === false && body.page) {
      return { kind: "refused", errors: body.errors ?? {}, whole: body.whole ?? [], page: body.page };
    }
    return failed();
  } catch {
    return failed();
  }
}
