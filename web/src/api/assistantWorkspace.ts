// The assistant's workspace and saved tables: the reads (GET) the tab list, a tab, its table pane, the saved list, a
// saved table and its pane, and the writes (POST, mutation hooks at the end of this file). The pane's address is sent
// verbatim (the query string the screen built with searchOf), so the server reads exactly what the address says. Every
// route answers 404 code "workspace_off" when the workspace is switched off for the viewer; that surfaces as
// WorkspaceOffError. A pane is per-viewer data (it carries the remembered settings), so its query is kept only while
// it is open (gcTime 0).
import {
  keepPreviousData,
  notifyManager,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useRef } from "react";
import { api, type ErrorBody } from "./client";
import { fileName, saveBlob } from "./download";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";

export type WorkspaceListOut = components["schemas"]["WorkspaceListOut"];
export type WorkspaceTabOut = components["schemas"]["WorkspaceTabOut"];
export type WorkspaceTabRowOut = components["schemas"]["WorkspaceTabRowOut"];
export type WorkspaceChatOut = components["schemas"]["WorkspaceChatOut"];
export type WorkspacePaneOut = components["schemas"]["WorkspacePaneOut"];
export type WorkspaceCellOut = components["schemas"]["WorkspaceCellOut"];
export type WorkspaceHeaderOut = components["schemas"]["WorkspaceHeaderOut"];
export type SavedTableListOut = components["schemas"]["SavedTableListOut"];
export type SavedTableOut = components["schemas"]["SavedTableOut"];
export type SavedTableRowOut = components["schemas"]["SavedTableRowOut"];
export type WorkspaceAskOut = components["schemas"]["WorkspaceAskOut"];
export type WorkspaceUndoOut = components["schemas"]["WorkspaceUndoOut"];
export type WorkspaceCloseOut = components["schemas"]["WorkspaceCloseOut"];
export type WorkspaceSaveIn = components["schemas"]["WorkspaceSaveIn"];
export type SavedDeleteOut = components["schemas"]["SavedDeleteOut"];
export type WorkspacePrintOut = components["schemas"]["WorkspacePrintOut"];
export type WorkspaceCopyOut = components["schemas"]["WorkspaceCopyOut"];
export type WorkspaceChartOut = components["schemas"]["WorkspaceChartOut"];

// The workspace is switched off for this viewer (404, code "workspace_off"). The same fields as ApiFailure (client
// api/mutate.ts): status, formErrors, fieldErrors and code, read from the body.
export class WorkspaceOffError extends Error {
  readonly status = 404;
  readonly code = "workspace_off";
  readonly formErrors: string[];
  readonly fieldErrors: Record<string, string[]>;

  constructor(formErrors: string[] = [], fieldErrors: Record<string, string[]> = {}) {
    super("workspace is off");
    this.name = "WorkspaceOffError";
    this.formErrors = formErrors;
    this.fieldErrors = fieldErrors;
  }
}

export const workspaceKeys = {
  list: ["assistant", "workspace", "list"] as const,
  tab: (id: number) => ["assistant", "workspace", "tab", id] as const,
  pane: (id: number, search: string) => ["assistant", "workspace", "pane", id, search] as const,
  // Every pane of one tab, whatever its address (a prefix for invalidation and removal).
  panes: (id: number) => ["assistant", "workspace", "pane", id] as const,
  // The chart of a tab's table: under the pane prefix, so an ask or an undo (which invalidates the panes) refetches it.
  chart: (id: number) => ["assistant", "workspace", "pane", id, "chart"] as const,
  print: (id: number, search: string) => ["assistant", "workspace", "print", id, search] as const,
};

export const savedKeys = {
  list: (q: string, visibility: string) => ["assistant", "saved", "list", q, visibility] as const,
  table: (id: number) => ["assistant", "saved", "table", id] as const,
  pane: (id: number, search: string) => ["assistant", "saved", "pane", id, search] as const,
  // Every saved list, whatever its search (a prefix for invalidation).
  lists: ["assistant", "saved", "list"] as const,
  // Every pane of one saved table, whatever its address (a prefix for removal).
  panes: (id: number) => ["assistant", "saved", "pane", id] as const,
  print: (id: number, search: string) => ["assistant", "saved", "print", id, search] as const,
};

// The address as the server reads it: a leading "?" is dropped, nothing else is touched.
function addressSearch(search: string): string {
  return search.startsWith("?") ? search.slice(1) : search;
}

// A GET answer's data; the workspace-off refusal becomes WorkspaceOffError, every other failure an ApiFailure.
function unwrapWorkspace<T>(result: Settled<T>, message: string): T {
  const body = (result.error !== null && typeof result.error === "object" ? result.error : {}) as Partial<ErrorBody>;
  if (!result.response.ok && result.response.status === 404 && body.code === "workspace_off") {
    throw new WorkspaceOffError(
      Array.isArray(body.form_errors) ? body.form_errors : [],
      body.field_errors ?? {},
    );
  }
  return unwrapQuery<T>(result, message);
}

// The viewer's tabs of the workspace.
export async function fetchWorkspaceList(): Promise<WorkspaceListOut> {
  const result = await api.GET("/api/v1/assistant/workspace");
  return unwrapWorkspace<WorkspaceListOut>(result, "workspace request failed");
}

// One tab of the viewer's workspace (its chat).
export async function fetchWorkspaceTab(id: number): Promise<WorkspaceTabOut> {
  const result = await api.GET("/api/v1/assistant/workspace/tabs/{pk}", { params: { path: { pk: id } } });
  return unwrapWorkspace<WorkspaceTabOut>(result, "workspace request failed");
}

// The table pane of a tab for the address `search`.
export async function fetchWorkspacePane(id: number, search: string): Promise<WorkspacePaneOut> {
  const raw = addressSearch(search);
  const result = await api.GET("/api/v1/assistant/workspace/tabs/{pk}/table", {
    params: { path: { pk: id } },
    querySerializer: () => raw,
  });
  return unwrapWorkspace<WorkspacePaneOut>(result, "workspace request failed");
}

// The saved tables the viewer may see, filtered by the search text and the visibility ("" leaves a filter out).
export async function fetchSavedList(q: string, visibility: string): Promise<SavedTableListOut> {
  const query: { q?: string; visibility?: string } = {};
  if (q) query.q = q;
  if (visibility) query.visibility = visibility;
  const result = await api.GET("/api/v1/assistant/saved", { params: { query } });
  return unwrapWorkspace<SavedTableListOut>(result, "saved request failed");
}

// One saved table the viewer may see.
export async function fetchSavedTable(id: number): Promise<SavedTableOut> {
  const result = await api.GET("/api/v1/assistant/saved/{pk}", { params: { path: { pk: id } } });
  return unwrapWorkspace<SavedTableOut>(result, "saved request failed");
}

// The table pane of a saved table for the address `search`.
export async function fetchSavedPane(id: number, search: string): Promise<WorkspacePaneOut> {
  const raw = addressSearch(search);
  const result = await api.GET("/api/v1/assistant/saved/{pk}/table", {
    params: { path: { pk: id } },
    querySerializer: () => raw,
  });
  return unwrapWorkspace<WorkspacePaneOut>(result, "saved request failed");
}

// The viewer's tab list (and the newest tab's id, which the bare workspace address opens).
export function useWorkspaceList() {
  return useQuery({
    queryKey: workspaceKeys.list,
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: () => fetchWorkspaceList(),
  });
}

// One tab of the viewer's workspace. Off while `id` is null. Kept only while open (gcTime 0): it holds the chat.
export function useWorkspaceTab(id: number | null) {
  return useQuery({
    queryKey: workspaceKeys.tab(id ?? 0),
    enabled: id !== null,
    retry: retryMe,
    refetchOnWindowFocus: false,
    gcTime: 0,
    queryFn: () => fetchWorkspaceTab(id ?? 0),
  });
}

// The rows of the last address stay on screen while a new sort, filter or page loads, but only for the same tab or table:
// the id is element 3 of the key (see workspaceKeys.pane and savedKeys.pane). Another id shows nothing until its own
// answer comes, so one tab never shows another tab's rows.
const KEY_ID = 3;
function sameIdPlaceholder<T>(previous: T | undefined, previousQuery: { queryKey: readonly unknown[] } | undefined, id: number) {
  return previousQuery?.queryKey[KEY_ID] === id ? previous : undefined;
}

// The table pane of a tab for the address. Kept only while open (gcTime 0): it carries the viewer's settings.
// `enabled` is false while there is no tab to read (the pane is then not requested).
export function useWorkspacePane(id: number, search: string, enabled = true) {
  return useQuery({
    queryKey: workspaceKeys.pane(id, search),
    enabled,
    retry: retryMe,
    refetchOnWindowFocus: false,
    gcTime: 0,
    placeholderData: (previous, previousQuery) => sameIdPlaceholder(previous, previousQuery, id),
    queryFn: () => fetchWorkspacePane(id, search),
  });
}

// The chart of a tab's table (GET tabs/{pk}/chart): the chart payload and its plain numbers. It has no address: the chart is
// of the table as it stands. Kept only while open (gcTime 0), as the pane.
export async function fetchWorkspaceChart(id: number): Promise<WorkspaceChartOut> {
  const result = await api.GET("/api/v1/assistant/workspace/tabs/{pk}/chart", { params: { path: { pk: id } } });
  return unwrapWorkspace<WorkspaceChartOut>(result, "workspace request failed");
}

// The chart of tab `id`. Off while `enabled` is false (the view is the table, or there is nothing to chart).
export function useWorkspaceChart(id: number, enabled: boolean) {
  return useQuery({
    queryKey: workspaceKeys.chart(id),
    enabled,
    retry: retryMe,
    refetchOnWindowFocus: false,
    gcTime: 0,
    queryFn: () => fetchWorkspaceChart(id),
  });
}

// The table pane of a saved table for the address. Kept only while open (gcTime 0), as the workspace pane.
// `enabled` is false while there is no table to read (the pane is then not requested).
export function useSavedPane(id: number, search: string, enabled = true) {
  return useQuery({
    queryKey: savedKeys.pane(id, search),
    enabled,
    retry: retryMe,
    refetchOnWindowFocus: false,
    gcTime: 0,
    placeholderData: (previous, previousQuery) => sameIdPlaceholder(previous, previousQuery, id),
    queryFn: () => fetchSavedPane(id, search),
  });
}

// The saved tables the viewer may see, for the search text and the visibility ("" leaves a filter out).
export function useSavedList(q: string, visibility: string) {
  return useQuery({
    queryKey: savedKeys.list(q, visibility),
    retry: retryMe,
    refetchOnWindowFocus: false,
    // The rows of the last search stay on screen while a new one loads, so the table does not blank on each keystroke.
    placeholderData: keepPreviousData,
    queryFn: () => fetchSavedList(q, visibility),
  });
}

// One saved table the viewer may see. Off while `id` is null.
export function useSavedTable(id: number | null) {
  return useQuery({
    queryKey: savedKeys.table(id ?? 0),
    enabled: id !== null,
    retry: retryMe,
    refetchOnWindowFocus: false,
    gcTime: 0,
    queryFn: () => fetchSavedTable(id ?? 0),
  });
}

// A refused write. `status` is the HTTP status, `code` the server's code ("" when there is none) and `text` the line to
// show: the body's `detail` (the 400, 403 and 409 refusals) or else its first form error (the 404 read-route shape).
// `text` is shown as text, never as markup.
export class WorkspaceWriteError extends Error {
  readonly status: number;
  readonly code: string;
  readonly text: string;

  constructor(status: number, code: string, text: string) {
    super(text || "workspace write failed");
    this.name = "WorkspaceWriteError";
    this.status = status;
    this.code = code;
    this.text = text;
  }
}

// Reads a refused write's answer: workspace_off becomes WorkspaceOffError, any other refusal a WorkspaceWriteError.
function workspaceRefusal(response: Response, error: unknown): Error {
  const body = (error !== null && typeof error === "object" ? error : {}) as Partial<ErrorBody> & { detail?: unknown };
  if (response.status === 404 && body.code === "workspace_off") {
    return new WorkspaceOffError(
      Array.isArray(body.form_errors) ? body.form_errors : [],
      body.field_errors ?? {},
    );
  }
  const formErrors = Array.isArray(body.form_errors) ? body.form_errors : [];
  const text = typeof body.detail === "string" ? body.detail : (formErrors[0] ?? "");
  return new WorkspaceWriteError(response.status, body.code ?? "", text);
}

// Sends a workspace write through the CSRF rule (postWithCsrfRetry), then maps a refusal to the errors above. A failed
// CSRF meta refetch keeps the refused write's answer, so it reads as the refusal it is.
async function writeWorkspace<T>(queryClient: QueryClient, send: () => Promise<Settled<T>>): Promise<T> {
  let last = undefined as Settled<T> | undefined;
  try {
    return await postWithCsrfRetry<T>(queryClient, async () => {
      last = await send();
      return last;
    });
  } catch (error) {
    if (last !== undefined && !last.response.ok) throw workspaceRefusal(last.response, last.error);
    throw error;
  }
}

// The workspace's tab list is stale after a tab is added, renamed, closed or its title changed by a question.
async function refreshWorkspaceList(queryClient: QueryClient): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: workspaceKeys.list });
}

// Puts the chat a write returned into the tab's cache (the tab's title and id are kept). A tab that is not cached is
// left alone: the next read of it brings its chat.
function setTabChat(queryClient: QueryClient, id: number, chat: WorkspaceChatOut): void {
  queryClient.setQueryData<WorkspaceTabOut>(workspaceKeys.tab(id), (old) => (old ? { ...old, chat } : old));
}

// A new empty tab (POST tabs). Refused at the tab limit with 409 code "limit". Resolves to the new row.
export function useNewTab() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      writeWorkspace<WorkspaceTabRowOut>(queryClient, () => api.POST("/api/v1/assistant/workspace/tabs")),
    onSuccess: () => refreshWorkspaceList(queryClient),
  });
}

// The tab made from a saved SQL question (POST tabs/from-question/{question_id}). Reuses the tab made earlier.
export function useOpenFromQuestion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (questionId: number) =>
      writeWorkspace<WorkspaceTabRowOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/from-question/{question_id}", {
          params: { path: { question_id: questionId } },
        }),
      ),
    onSuccess: () => refreshWorkspaceList(queryClient),
  });
}

// A new title for tab `id` (POST tabs/{pk}/rename). The variable is the title as typed; a blank one is refused 400.
export function useRenameTab(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (title: string) =>
      writeWorkspace<WorkspaceTabRowOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/{pk}/rename", {
          params: { path: { pk: id } },
          body: { title },
        }),
      ),
    onSuccess: async () => {
      await refreshWorkspaceList(queryClient);
      await queryClient.invalidateQueries({ queryKey: workspaceKeys.tab(id) });
    },
  });
}

// Closes tab `id` (POST tabs/{pk}/close). The variable is the tab on screen (`current`, or null), which the server uses
// to say where to go next. `onClosed` runs first, before the tab's cached data is dropped, so the caller can move the
// viewer to `next_id` before anything reads the closed tab again (a read would be a not-found on the page).
export function useCloseTab(id: number, options: { onClosed?: (out: WorkspaceCloseOut) => void } = {}) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (current: number | null) =>
      writeWorkspace<WorkspaceCloseOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/{pk}/close", {
          params: { path: { pk: id } },
          body: { current },
        }),
      ),
    onSuccess: async (out) => {
      // One batch: the caller's move, the list's new state and the drop of the closed tab's cache are announced together,
      // so the page renders once, at the new address, and never re-reads the closed tab while its address is still shown.
      // The list no longer has this tab, and its newest is the tab the viewer moves to (next_id, null when none is left),
      // so a bare address does not point at the closed id.
      notifyManager.batch(() => {
        options.onClosed?.(out);
        queryClient.setQueryData<WorkspaceListOut>(workspaceKeys.list, (old) =>
          old && Array.isArray(old.tabs)
            ? { ...old, tabs: old.tabs.filter((row) => row.id !== id), newest_id: out.next_id ?? null }
            : old,
        );
        queryClient.removeQueries({ queryKey: workspaceKeys.tab(id) });
        queryClient.removeQueries({ queryKey: workspaceKeys.panes(id) });
      });
      await refreshWorkspaceList(queryClient);
    },
  });
}

// Asks question `q` in tab `id` (POST tabs/{pk}/ask). The answer's chat goes into the tab's cache, but only for the newest
// ask of this tab: a late answer to an earlier question (the page gave that one up) must not overwrite the newer chat.
// The pane is refetched only when the table changed, and the list only when the title changed. A refusal the guard made
// (the answer is then the stored line) is a normal answer, not an error.
export function useAskTab(id: number) {
  const queryClient = useQueryClient();
  // The number of the newest ask sent from this hook.
  const latest = useRef(0);
  return useMutation({
    mutationFn: async (q: string) => {
      const mine = ++latest.current;
      const out = await writeWorkspace<WorkspaceAskOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/{pk}/ask", {
          params: { path: { pk: id } },
          body: { q },
        }),
      );
      if (mine === latest.current) setTabChat(queryClient, id, out.chat);
      return out;
    },
    onSuccess: async (out) => {
      if (out.table_changed) {
        await queryClient.invalidateQueries({ queryKey: workspaceKeys.panes(id) });
      }
      if (out.title_changed) {
        await refreshWorkspaceList(queryClient);
        await queryClient.invalidateQueries({ queryKey: workspaceKeys.tab(id) });
      }
    },
  });
}

// Undoes the last version of tab `id` (POST tabs/{pk}/undo). The chat goes into the tab's cache; the pane is refetched
// only when the table changed.
export function useUndoTab(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      writeWorkspace<WorkspaceUndoOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/{pk}/undo", { params: { path: { pk: id } } }),
      ),
    onSuccess: async (out) => {
      setTabChat(queryClient, id, out.chat);
      if (out.table_changed) {
        await queryClient.invalidateQueries({ queryKey: workspaceKeys.panes(id) });
      }
    },
  });
}

// Saves tab `id`'s table as a saved table (POST tabs/{pk}/save). The variable is the name, the visibility and the pane's
// address fields (page, sort, f, cols, group), sent as the body. Refetches the saved lists.
export function useSaveTable(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (fields: WorkspaceSaveIn) =>
      writeWorkspace<SavedTableOut>(queryClient, () =>
        api.POST("/api/v1/assistant/workspace/tabs/{pk}/save", {
          params: { path: { pk: id } },
          body: fields,
        }),
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: savedKeys.lists });
    },
  });
}

// Deletes saved table `id` (POST saved/{pk}/delete). Refused 403 "forbidden" for a viewer who may not delete it.
// Refetches the saved lists and drops the table's cached data.
export function useDeleteSaved(id: number, options: { onDeleted?: (out: SavedDeleteOut) => void } = {}) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      writeWorkspace<SavedDeleteOut>(queryClient, () =>
        api.POST("/api/v1/assistant/saved/{pk}/delete", { params: { path: { pk: id } } }),
      ),
    onSuccess: async (out) => {
      // As useCloseTab: the caller moves away before the deleted table's cache is dropped.
      options.onDeleted?.(out);
      queryClient.removeQueries({ queryKey: savedKeys.table(id) });
      queryClient.removeQueries({ queryKey: savedKeys.panes(id) });
      await queryClient.invalidateQueries({ queryKey: savedKeys.lists });
    },
  });
}

// The outputs of a table: a tab of the workspace ("ws") or a saved table ("saved"). The routes differ only in their path;
// the address is sent verbatim, as the pane reads take it (the server ignores its page).
export type OutputKind = "ws" | "saved";

// A GET output's data, or the refusal thrown the same way as the reads' (workspace_off, or a WorkspaceWriteError whose
// `text` is the 409 detail line).
function outputOf<T>(result: Settled<T>): T {
  if (!result.response.ok || result.data === undefined) {
    throw workspaceRefusal(result.response, result.error);
  }
  return result.data;
}

// The print page's data for a tab or a saved table, for the address. Read fresh on every open.
async function fetchOutputPrint(kind: OutputKind, id: number, search: string): Promise<WorkspacePrintOut> {
  const raw = addressSearch(search);
  const result =
    kind === "ws"
      ? await api.GET("/api/v1/assistant/workspace/tabs/{pk}/print", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
        })
      : await api.GET("/api/v1/assistant/saved/{pk}/print", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
        });
  return outputOf<WorkspacePrintOut>(result);
}

// One read of the print page, as useReportPrint: never stale (staleTime Infinity), so one read per page load; never
// refetched on focus or reconnect, and not kept after the page closes (gcTime 0). A refusal (409 with its line, 404) is the query's error.
function useOutputPrint(queryKey: readonly unknown[], kind: OutputKind, id: number, search: string) {
  return useQuery({
    queryKey,
    retry: false,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: () => fetchOutputPrint(kind, id, search),
  });
}

// The print page's data for tab `id` for the address.
export function useWorkspacePrint(id: number, search: string) {
  return useOutputPrint(workspaceKeys.print(id, search), "ws", id, search);
}

// The print page's data for saved table `id` for the address.
export function useSavedPrint(id: number, search: string) {
  return useOutputPrint(savedKeys.print(id, search), "saved", id, search);
}

// Downloads the Excel file of a tab or a saved table for the address. A refusal (409 with its line, 404, 401) throws and
// saves nothing. The file is saved under the name the server sent (the shared download helper).
export async function downloadExcel(kind: OutputKind, id: number, search: string): Promise<void> {
  const raw = addressSearch(search);
  const result =
    kind === "ws"
      ? await api.GET("/api/v1/assistant/workspace/tabs/{pk}/excel", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
          parseAs: "blob",
        })
      : await api.GET("/api/v1/assistant/saved/{pk}/excel", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
          parseAs: "blob",
        });
  const blob = outputOf<Blob>(result as Settled<Blob>);
  const fallback = `${kind === "ws" ? "workspace" : "saved"}-${id}.xlsx`;
  saveBlob(blob, fileName(result.response.headers.get("Content-Disposition"), fallback));
}

// The copy text of a tab or a saved table for the address: the tab-separated rows, their count and whether the result was
// cut at the ceiling. A 401 sends the viewer to /login (the shared client does it for every request).
export async function fetchCopy(kind: OutputKind, id: number, search: string): Promise<WorkspaceCopyOut> {
  const raw = addressSearch(search);
  const result =
    kind === "ws"
      ? await api.GET("/api/v1/assistant/workspace/tabs/{pk}/copy", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
        })
      : await api.GET("/api/v1/assistant/saved/{pk}/copy", {
          params: { path: { pk: id } },
          querySerializer: () => raw,
        });
  return outputOf<WorkspaceCopyOut>(result);
}
