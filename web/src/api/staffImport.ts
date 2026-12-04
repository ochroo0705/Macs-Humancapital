// The staff import's client: the upload, the column map step, the preview, the run and the result of a draft, and the
// template and rejected-rows downloads. Every answer carries staff data (the server sends Cache-Control no-store).
// A refusal the user acts on is data, not an error: save, reread and run answer 200 with ok false. A wrong step (409
// wrong_step), an unreadable file (409 unreadable), a draft that is not there or not yours (404) and a missing right (403)
// throw an ImportFailure. Query keys start with ["staff-import", id, step]. Save and run invalidate the draft's steps
// except the AI guesses; reread also marks the AI guesses stale, without fetching them until the map step mounts.
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { fileName, saveBlob } from "./download";
import { apiFailure, postWithCsrfRetry, type ApiFailure, type Settled } from "./mutate";
import type { components } from "./schema";

export type StaffImportRecentOut = components["schemas"]["StaffImportRecentOut"];
export type StaffImportUploadOut = components["schemas"]["StaffImportUploadOut"];
export type StaffImportMapOut = components["schemas"]["StaffImportMapOut"];
export type StaffImportMapIn = components["schemas"]["StaffImportMapIn"];
export type StaffImportAiOut = components["schemas"]["StaffImportAiOut"];
export type StaffImportRereadIn = components["schemas"]["StaffImportRereadIn"];
export type StaffImportRereadOut = components["schemas"]["StaffImportRereadOut"];
export type StaffImportSaveOut = components["schemas"]["StaffImportSaveOut"];
export type StaffImportPreviewOut = components["schemas"]["StaffImportPreviewOut"];
export type StaffImportRunIn = components["schemas"]["StaffImportRunIn"];
export type StaffImportRunOut = components["schemas"]["StaffImportRunOut"];
export type StaffImportResultOut = components["schemas"]["StaffImportResultOut"];

// The steps a draft can be at (the 409 wrong_step body names one of them).
export type ImportStep = "map" | "preview" | "result";

// A refused request: the ApiFailure fields, plus the 409 body's `step` (wrong_step) and `detail` (unreadable).
export type ImportFailure = ApiFailure & { step: string | null; detail: string | null };

const TEMPLATE_NAME = "ajiltan-zagvar.xlsx";
const REJECTED_NAME = "rejected-rows.xlsx";
const FAILED_MESSAGE = "staff import request failed";

// A refusal becomes an ImportFailure. A 400 on the file carries its line as the message.
function importFailure(response: Response, error: unknown, message: string): ImportFailure {
  const failure = apiFailure(response, error, message);
  const line = failure.fieldErrors.file?.[0];
  if (line) failure.message = line;
  const body = (error !== null && typeof error === "object" ? error : {}) as { step?: unknown; detail?: unknown };
  return Object.assign(failure, {
    step: typeof body.step === "string" ? body.step : null,
    detail: typeof body.detail === "string" ? body.detail : null,
  });
}

// A GET answer's data, or the thrown ImportFailure.
function unwrapImport<T>(result: Settled<T>, message: string): T {
  if (!result.response.ok || result.data === undefined) {
    throw importFailure(result.response, result.error, message);
  }
  return result.data;
}

// Sends an unsafe request. A CSRF retry is handled by postWithCsrfRetry; a refusal keeps its body (step, detail, the
// file line) instead of the bare ApiFailure it would throw.
async function writeImport<T>(queryClient: QueryClient, send: () => Promise<Settled<T>>): Promise<T> {
  let last = undefined as Settled<T> | undefined;
  try {
    return await postWithCsrfRetry<T>(queryClient, async () => {
      last = await send();
      return last;
    });
  } catch (error) {
    if (last !== undefined && !last.response.ok) throw importFailure(last.response, last.error, FAILED_MESSAGE);
    throw error;
  }
}

// A query is not retried when the answer is a refusal (401, 403, 404, 409): the same answer comes back. A network
// failure or a server error is retried up to three times.
function retryImport(count: number, error: unknown): boolean {
  const status = (error as { status?: number } | null)?.status ?? 0;
  return ![401, 403, 404, 409].includes(status) && count < 3;
}

// The step a 409 wrong_step names: "map", "preview" or "result"; null for every other error.
export function wrongStepOf(error: unknown): ImportStep | null {
  const failure = (error !== null && typeof error === "object" ? error : {}) as {
    status?: unknown;
    code?: unknown;
    step?: unknown;
  };
  if (failure.status !== 409 || failure.code !== "wrong_step") return null;
  return failure.step === "map" || failure.step === "preview" || failure.step === "result" ? failure.step : null;
}

function notAiGuesses(query: { queryKey: readonly unknown[] }): boolean {
  return query.queryKey[2] !== "ai";
}

// Every step of one draft except the AI guesses. The guesses are read once per visit: a save or a run must not refetch
// them (a provider call each time, and an active query would refetch on invalidate).
function invalidateDraft(queryClient: QueryClient, id: string) {
  return queryClient.invalidateQueries({ queryKey: ["staff-import", id], predicate: notAiGuesses });
}

// A reread drops the mapping, so new guesses are wanted. The AI key is marked stale but not refetched now: the map step
// that mounts next reads them.
function invalidateAfterReread(queryClient: QueryClient, id: string) {
  return Promise.all([
    invalidateDraft(queryClient, id),
    queryClient.invalidateQueries({ queryKey: ["staff-import", id, "ai"], refetchType: "none" }),
  ]);
}

// The finished imports of the signed-in user, newest first.
export function useRecentImports() {
  return useQuery({
    queryKey: ["staff-import", "recent"],
    retry: retryImport,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      unwrapImport<StaffImportRecentOut>(await api.GET("/api/v1/staff-import/recent"), FAILED_MESSAGE),
  });
}

// Stores a workbook as a new draft; the answer is its id. A 400 carries the file's line as the message (and as
// fieldErrors.file).
export function useUploadImport() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file }: { file: File }) =>
      writeImport<StaffImportUploadOut>(queryClient, () =>
        api.POST("/api/v1/staff-import/upload", {
          body: {},
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            return form;
          },
        }),
      ),
  });
}

// The column map of a draft: the guesses of a first visit, or the map as saved.
export function useImportMap(id: string) {
  return useQuery({
    queryKey: ["staff-import", id, "map"],
    retry: retryImport,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      unwrapImport<StaffImportMapOut>(
        await api.GET("/api/v1/staff-import/{pk}/map", { params: { path: { pk: id } } }),
        FAILED_MESSAGE,
      ),
  });
}

// The AI's guesses for the columns the plain match left empty. Read once (never stale, never retried). A failure is
// data: { failed: true } and no suggestions, so the page carries on with the hand-made map.
export function useAiGuesses(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["staff-import", id, "ai"],
    enabled,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async (): Promise<StaffImportAiOut> => {
      try {
        const result = await api.GET("/api/v1/staff-import/{pk}/map/ai", { params: { path: { pk: id } } });
        if (result.response.ok && result.data !== undefined) return result.data;
      } catch {
        // A network failure reads the same as a provider failure: no guesses.
      }
      return { failed: true, suggestions: {} };
    },
  });
}

// Another sheet or another number of heading rows. ok false is the line to show; nothing changes then.
export function useRereadMap(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: StaffImportRereadIn) =>
      writeImport<StaffImportRereadOut>(queryClient, () =>
        api.POST("/api/v1/staff-import/{pk}/map/reread", { params: { path: { pk: id } }, body }),
      ),
    onSuccess: async (result) => {
      if (result.ok) await invalidateAfterReread(queryClient, id);
    },
  });
}

// Saves the column map. ok false lists the errors and the missing fields; nothing is saved then.
export function useSaveMap(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: StaffImportMapIn) =>
      writeImport<StaffImportSaveOut>(queryClient, () =>
        api.POST("/api/v1/staff-import/{pk}/map", { params: { path: { pk: id } }, body }),
      ),
    onSuccess: async (result) => {
      if (result.ok) await invalidateDraft(queryClient, id);
    },
  });
}

// What the import would do, row by row (the first 100). A running draft answers the busy line with no counts.
export function useImportPreview(id: string) {
  return useQuery({
    queryKey: ["staff-import", id, "preview"],
    retry: retryImport,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      unwrapImport<StaffImportPreviewOut>(
        await api.GET("/api/v1/staff-import/{pk}/preview", { params: { path: { pk: id } } }),
        FAILED_MESSAGE,
      ),
  });
}

// Runs the import. A refusal (the typed count, busy, nothing to import) is ok false with the line, and nothing is
// written; a run that went through refreshes the draft and the recent list.
export function useRunImport(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: StaffImportRunIn) =>
      writeImport<StaffImportRunOut>(queryClient, () =>
        api.POST("/api/v1/staff-import/{pk}/run", { params: { path: { pk: id } }, body }),
      ),
    onSuccess: async (result) => {
      if (result.ok) {
        await Promise.all([
          invalidateDraft(queryClient, id),
          queryClient.invalidateQueries({ queryKey: ["staff-import", "recent"] }),
        ]);
      }
    },
  });
}

// What the finished import did: the counts, the list sheets, and whether the rejected rows can be downloaded.
export function useImportResult(id: string) {
  return useQuery({
    queryKey: ["staff-import", id, "result"],
    retry: retryImport,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      unwrapImport<StaffImportResultOut>(
        await api.GET("/api/v1/staff-import/{pk}/result", { params: { path: { pk: id } } }),
        FAILED_MESSAGE,
      ),
  });
}

// Saves the import template (.xlsx) under the name the server sent.
export async function downloadTemplate(): Promise<void> {
  const result = await api.GET("/api/v1/staff-import/template", { parseAs: "blob" });
  const blob = unwrapImport<Blob>(result as Settled<Blob>, FAILED_MESSAGE);
  saveBlob(blob, fileName(result.response.headers.get("Content-Disposition"), TEMPLATE_NAME));
}

// Saves the rejected rows of a finished import (.xlsx) under the name the server sent.
export async function downloadRejected(id: string): Promise<void> {
  const result = await api.GET("/api/v1/staff-import/{pk}/rejected", {
    params: { path: { pk: id } },
    parseAs: "blob",
  });
  const blob = unwrapImport<Blob>(result as Settled<Blob>, FAILED_MESSAGE);
  saveBlob(blob, fileName(result.response.headers.get("Content-Disposition"), REJECTED_NAME));
}
