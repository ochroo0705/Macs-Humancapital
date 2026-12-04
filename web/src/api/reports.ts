import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type InfiniteData,
  type QueryClient,
} from "@tanstack/react-query";
import { api } from "./client";
import { fileName } from "./download";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";

export type ReportCatalogueOut = components["schemas"]["ReportCatalogueOut"];
export type ReportPageOut = components["schemas"]["ReportPageOut"];
export type ReportTableOut = components["schemas"]["ReportTableOut"];
export type ReportRowsOut = components["schemas"]["ReportRowsOut"];
export type ReportGroupOut = components["schemas"]["ReportGroupOut"];
export type ReportCellOut = components["schemas"]["ReportCellOut"];
export type ReportHeadCellOut = components["schemas"]["ReportHeadCellOut"];
export type ReportColumnsModelOut = components["schemas"]["ReportColumnsModelOut"];
export type ReportRulesModelOut = components["schemas"]["ReportRulesModelOut"];
export type ReportFormatModelOut = components["schemas"]["ReportFormatModelOut"];
export type ReportViewFormOut = components["schemas"]["ReportViewFormOut"];
export type ReportViewIn = components["schemas"]["ReportViewIn"];
export type ReportViewResultOut = components["schemas"]["ReportViewResultOut"];
export type ReportLayoutPageOut = components["schemas"]["ReportLayoutPageOut"];
export type ReportLayoutBarOut = components["schemas"]["ReportLayoutBarOut"];
export type ReportBarSelectOut = components["schemas"]["ReportBarSelectOut"];
export type ReportOptionOut = components["schemas"]["ReportOptionOut"];
export type ReportCardsOut = components["schemas"]["ReportCardsOut"];
export type ReportLayoutCardOut = components["schemas"]["ReportLayoutCardOut"];
export type ReportPrintOut = components["schemas"]["ReportPrintOut"];
export type ReportSelectionIn = components["schemas"]["ReportSelectionIn"];
export type ReportSelectionCopyOut = components["schemas"]["ReportSelectionCopyOut"];
export type ReportChecklistFormOut = components["schemas"]["ReportChecklistFormOut"];
export type ReportChecklistStartIn = components["schemas"]["ReportChecklistStartIn"];
export type ReportChecklistResultOut = components["schemas"]["ReportChecklistResultOut"];

// Where a saved-view form comes from: the «Хадгалах» pop-up of a report (the address goes with it, the server reads it),
// or the «Засах» pop-up of a view by its id.
export type ViewFormTarget = { key: string; query: string } | { pk: number };

export const reportKeys = {
  catalogue: ["reports", "catalogue"] as const,
  page: (key: string, query: string) => ["reports", key, query] as const,
  // `seed` is the page's dataUpdatedAt the first batch came from: a new page answer is a new query, seeded afresh.
  rows: (key: string, query: string, seed: number) => ["reports", key, "rows", query, seed] as const,
  // The cards layout's «Цааш харуулах» batches: seeded the same way as the rows.
  cards: (key: string, query: string, seed: number) => ["reports", key, "cards", query, seed] as const,
};

// The pop-up models take the address without an offset: the query is sent verbatim, a leading "?" dropped.
function addressQuery(query: string): string {
  return query.startsWith("?") ? query.slice(1) : query;
}

// The address query is the filters, sent exactly as the address carries them. A leading "?" is dropped, nothing else is
// touched: the percent-encoding, repeated keys and their order are the API's input. `offset` is the one value this
// module adds, last, so the batch position is the only thing that differs between requests for the same address.
function addressSearch(query: string, offset: number): string {
  const raw = query.startsWith("?") ? query.slice(1) : query;
  const tail = `offset=${offset}`;
  return raw ? `${raw}&${tail}` : tail;
}

// The catalogue of reports the user may open, as the API draws it.
export async function fetchCatalogue(): Promise<ReportCatalogueOut> {
  const result = await api.GET("/api/v1/reports/catalogue");
  return unwrapQuery<ReportCatalogueOut>(result, "report request failed");
}

// The head, filter bar and table of one report for the address. A 403 (the user may not open it) and a 404 (no such
// report) are thrown as ApiFailure with their `status`. A redirect answer (`redirect` set) is returned as data; the
// caller decides whether to follow it, this module never does.
export async function fetchReportPage(key: string, query: string): Promise<ReportPageOut> {
  const result = await api.GET("/api/v1/reports/{key}", {
    params: { path: { key } },
    querySerializer: () => addressSearch(query, 0),
  });
  return unwrapQuery<ReportPageOut>(result, "report request failed");
}

// One batch of rows of the address, from `offset`. A grouped table answers every row at once with next_offset null.
export async function fetchReportRows(key: string, query: string, offset: number): Promise<ReportRowsOut> {
  const result = await api.GET("/api/v1/reports/{key}/rows", {
    params: { path: { key } },
    querySerializer: () => addressSearch(query, offset),
  });
  return unwrapQuery<ReportRowsOut>(result, "report request failed");
}

export function useCatalogue() {
  return useQuery({
    queryKey: reportKeys.catalogue,
    retry: retryMe,
    queryFn: fetchCatalogue,
  });
}

// The page of one report for the address. Its data is stale at once and it is not refetched on focus: a refetch under
// the user's hands would move the rows.
export function useReportPage(key: string, query: string) {
  return useQuery({
    queryKey: reportKeys.page(key, query),
    retry: retryMe,
    staleTime: 0,
    refetchOnWindowFocus: false,
    // A network reconnect would refetch the page and seed a new epoch, which closes an open cell editor: not refetched.
    refetchOnReconnect: false,
    queryFn: () => fetchReportPage(key, query),
  });
}

// The rows of the address, batch by batch. The first batch is the page's own `table` (seeded, so nothing is requested on
// mount); further batches come from /rows?offset=N. `next_offset` null stops the pill. The key is the address and the
// seed version (the page's dataUpdatedAt), so a changed address or a refetched page is a new query with its own seed.
// The seed is kept only while the report is open (gcTime 0), so a remount reseeds from a fresh page.
export function useReportRows(key: string, query: string, first: ReportTableOut, seed: number) {
  const initial: InfiniteData<ReportRowsOut, number> = {
    pages: [{ groups: first.groups, next_offset: first.next_offset }],
    pageParams: [0],
  };
  return useInfiniteQuery({
    queryKey: reportKeys.rows(key, query, seed),
    initialPageParam: 0,
    initialData: initial,
    // The seed is the page's own answer: it is never stale for this query, so a new seed (a new key) does not fetch
    // its first batch again when the observer starts.
    staleTime: Infinity,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    gcTime: 0,
    retry: retryMe,
    getNextPageParam: (last: ReportRowsOut) => last.next_offset ?? undefined,
    queryFn: ({ pageParam }) => fetchReportRows(key, query, pageParam),
  });
}

// One batch of the cards layout of the address, from `offset` (the same cards the page draws). A non-cards address answers
// 404 «not_found»; that is thrown as ApiFailure with its `status`.
export async function fetchReportCards(key: string, query: string, offset: number): Promise<ReportCardsOut> {
  const result = await api.GET("/api/v1/reports/{key}/cards", {
    params: { path: { key } },
    querySerializer: () => addressSearch(query, offset),
  });
  return unwrapQuery<ReportCardsOut>(result, "report request failed");
}

// The cards of the address, batch by batch, the same way as useReportRows: the first batch is the page's own `cards`
// (seeded, nothing requested on mount); further batches come from /cards?offset=N, until `next_offset` is null.
export function useReportCards(key: string, query: string, first: ReportCardsOut, seed: number) {
  const initial: InfiniteData<ReportCardsOut, number> = {
    pages: [first],
    pageParams: [0],
  };
  return useInfiniteQuery({
    queryKey: reportKeys.cards(key, query, seed),
    initialPageParam: 0,
    initialData: initial,
    staleTime: Infinity,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    gcTime: 0,
    retry: retryMe,
    getNextPageParam: (last: ReportCardsOut) => last.next_offset ?? undefined,
    queryFn: ({ pageParam }) => fetchReportCards(key, query, pageParam),
  });
}

// The «Багана сонгох» pop-up's model for the address.
export async function fetchColumnsModel(key: string, query: string): Promise<ReportColumnsModelOut> {
  const result = await api.GET("/api/v1/reports/{key}/columns", {
    params: { path: { key } },
    querySerializer: () => addressQuery(query),
  });
  return unwrapQuery<ReportColumnsModelOut>(result, "report request failed");
}

// The «Шүүлтүүр» pop-up's model for the address.
export async function fetchRulesModel(key: string, query: string): Promise<ReportRulesModelOut> {
  const result = await api.GET("/api/v1/reports/{key}/rules", {
    params: { path: { key } },
    querySerializer: () => addressQuery(query),
  });
  return unwrapQuery<ReportRulesModelOut>(result, "report request failed");
}

// The «Хэлбэр» pop-up's model for the address.
export async function fetchFormatModel(key: string, query: string): Promise<ReportFormatModelOut> {
  const result = await api.GET("/api/v1/reports/{key}/format", {
    params: { path: { key } },
    querySerializer: () => addressQuery(query),
  });
  return unwrapQuery<ReportFormatModelOut>(result, "report request failed");
}

// The «Хадгалах» pop-up (a report and the address) or the «Засах» pop-up (a view id) as the API draws it.
export async function fetchViewForm(target: ViewFormTarget): Promise<ReportViewFormOut> {
  const result =
    "pk" in target
      ? await api.GET("/api/v1/reports/views/{pk}", { params: { path: { pk: target.pk } } })
      : await api.GET("/api/v1/reports/{key}/views/new", {
          params: { path: { key: target.key } },
          querySerializer: () => addressQuery(target.query),
        });
  return unwrapQuery<ReportViewFormOut>(result, "report request failed");
}

// The pop-up models are read fresh on every open: stale at once and never kept after the pop-up closes (gcTime 0).
// `enabled` is the pop-up being open, so a closed pop-up sends nothing.
export function useColumnsModel(key: string, query: string, enabled: boolean) {
  return useQuery({
    queryKey: ["reports", key, "columns", query],
    enabled,
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: () => fetchColumnsModel(key, query),
  });
}

export function useRulesModel(key: string, query: string, enabled: boolean) {
  return useQuery({
    queryKey: ["reports", key, "rules", query],
    enabled,
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: () => fetchRulesModel(key, query),
  });
}

export function useFormatModel(key: string, query: string, enabled: boolean) {
  return useQuery({
    queryKey: ["reports", key, "format", query],
    enabled,
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: () => fetchFormatModel(key, query),
  });
}

// The saved-view form (name, visibility, default, query), read fresh on every open.
export function useViewForm(target: ViewFormTarget, enabled: boolean) {
  const targetKey = "pk" in target ? ["pk", target.pk] : ["key", target.key, target.query];
  return useQuery({
    queryKey: ["reports", "view-form", ...targetKey],
    enabled,
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: () => fetchViewForm(target),
  });
}

// After a saved-view write that saved (ok true), the report's pages are stale: a view changes the address and the
// list of views. A refused write (ok false) changed nothing, so nothing is refreshed.
async function refreshAfterViewWrite(queryClient: QueryClient, key: string | null, result: ReportViewResultOut) {
  if (!result.ok) return;
  await queryClient.invalidateQueries({ queryKey: key === null ? ["reports"] : ["reports", key] });
}

// Stores the address under a new view name for report `key`. A refusal answers ok false with the messages.
export function useSaveView() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ key, body }: { key: string; body: ReportViewIn }) =>
      postWithCsrfRetry<ReportViewResultOut>(queryClient, () =>
        api.POST("/api/v1/reports/{key}/views", { params: { path: { key } }, body }),
      ),
    onSuccess: (result, variables) => refreshAfterViewWrite(queryClient, variables.key, result),
  });
}

// Renames view `pk` and changes who sees it and whether it opens first. The key of the report is not known here, so
// every report query is refreshed on a saved write.
export function useUpdateView(pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReportViewIn) =>
      postWithCsrfRetry<ReportViewResultOut>(queryClient, () =>
        api.POST("/api/v1/reports/views/{pk}", { params: { path: { pk } }, body }),
      ),
    onSuccess: (result) => refreshAfterViewWrite(queryClient, null, result),
  });
}

// The print page of the report for the address (`search` is the address query, `sel` included when it carries a print
// ticket). Each open is read fresh: stale at once, never refetched on focus or reconnect, and not kept after the page
// closes (gcTime 0), so a print always shows the rows as they are now.
export async function fetchReportPrint(key: string, search: string): Promise<ReportPrintOut> {
  const result = await api.GET("/api/v1/reports/{key}/print", {
    params: { path: { key } },
    querySerializer: () => addressQuery(search),
  });
  return unwrapQuery<ReportPrintOut>(result, "report request failed");
}

export function useReportPrint(key: string, search: string) {
  return useQuery({
    queryKey: ["report-print", key, search],
    retry: false,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: () => fetchReportPrint(key, search),
  });
}

// The text of a selection request that never reached the server (the same words as the other screens use).
const SELECTION_NET_ERROR = "Холбогдож чадсангүй. Дахин оролдоно уу.";
// The message of a refused selection answer that has no form error to show.
export const SELECTION_FAIL_ERROR = "Татаж чадсангүй. Дахин оролдоно уу.";

// The body the selection routes take: the report's address query, the picked ids as strings and the "all" flag. Only
// these three fields are sent.
function selectionBody(body: ReportSelectionIn): ReportSelectionIn {
  return { query: body.query, ids: body.ids, all: body.all };
}

// Runs one selection POST through postWithCsrfRetry, so a stale CSRF token is refreshed and the request sent once more.
// A request that never reaches the server throws the network text. A refused answer keeps its status and form errors,
// and its message is the first form error, or the fallback text when the body has none.
async function selectionPost<T>(queryClient: QueryClient, send: () => Promise<Settled<T>>): Promise<T> {
  try {
    return await postWithCsrfRetry<T>(queryClient, async () => {
      try {
        return await send();
      } catch {
        throw new Error(SELECTION_NET_ERROR);
      }
    });
  } catch (error) {
    const failure = error as { status?: unknown; formErrors?: string[] };
    if (typeof failure.status !== "number") throw error;
    throw Object.assign(error as Error, { message: failure.formErrors?.[0] || SELECTION_FAIL_ERROR });
  }
}

// The picked people as an Excel or CSV file. The file's name comes from the Content-Disposition of the answer that was
// sent last (the one that succeeded, after a CSRF retry).
export async function postSelection(
  queryClient: QueryClient,
  key: string,
  kind: "excel" | "csv",
  body: ReportSelectionIn,
): Promise<{ blob: Blob; filename: string }> {
  const fallback = `${key}-selected.${kind === "excel" ? "xlsx" : "csv"}`;
  const seen: { response: Response | null } = { response: null };
  const blob = await selectionPost<Blob>(queryClient, async () => {
    const result =
      kind === "excel"
        ? await api.POST("/api/v1/reports/{key}/selected/excel", {
            params: { path: { key } },
            body: selectionBody(body),
            parseAs: "blob",
          })
        : await api.POST("/api/v1/reports/{key}/selected/csv", {
            params: { path: { key } },
            body: selectionBody(body),
            parseAs: "blob",
          });
    seen.response = result.response;
    return result;
  });
  return { blob, filename: fileName(seen.response?.headers.get("Content-Disposition") ?? null, fallback) };
}

// The picked people's names for the clipboard, with the count and the number left out (no name, see the API).
export async function copySelection(
  queryClient: QueryClient,
  key: string,
  body: ReportSelectionIn,
): Promise<ReportSelectionCopyOut> {
  return selectionPost<ReportSelectionCopyOut>(queryClient, () =>
    api.POST("/api/v1/reports/{key}/selected/copy", { params: { path: { key } }, body: selectionBody(body) }),
  );
}

// A print ticket for the picked people: the server checks the selection now and answers the ticket the print page reads
// (GET .../print?sel=<ticket>).
export async function printTicket(queryClient: QueryClient, key: string, body: ReportSelectionIn): Promise<string> {
  const data = await selectionPost<{ ticket: string }>(queryClient, () =>
    api.POST("/api/v1/reports/{key}/selected/print", { params: { path: { key } }, body: selectionBody(body) }),
  );
  return data.ticket;
}

// The offboarding checklist's form for the picked people (the count, the reasons, whether a template is missing). Nothing
// is started. A refusal is thrown as ApiFailure, its message the first form error.
export async function fetchChecklistForm(
  queryClient: QueryClient,
  key: string,
  body: ReportSelectionIn,
): Promise<ReportChecklistFormOut> {
  return selectionPost<ReportChecklistFormOut>(queryClient, () =>
    api.POST("/api/v1/reports/{key}/selected/checklist/form", {
      params: { path: { key } },
      body: selectionBody(body),
    }),
  );
}

// Starts an offboarding checklist for each picked person and answers the outcome per person. A refusal is thrown as
// ApiFailure: its message is the first form error, and `formErrors` keeps every one of them for the pop-up to list.
export async function startChecklists(
  queryClient: QueryClient,
  key: string,
  body: ReportChecklistStartIn,
): Promise<ReportChecklistResultOut> {
  return selectionPost<ReportChecklistResultOut>(queryClient, () =>
    api.POST("/api/v1/reports/{key}/selected/checklist", { params: { path: { key } }, body }),
  );
}
