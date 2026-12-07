// The viewer's own saved things (GET /api/v1/me/saved): the saved tables and the saved report views in one list, and the
// delete of a report view (POST reports/views/{pk}/delete). A table is deleted through useDeleteSaved (assistantWorkspace.ts).
import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { retryMe } from "./me";
import { WorkspaceWriteError } from "./assistantWorkspace";
import { postWithCsrfRetry, unwrapQuery, type ApiFailure } from "./mutate";
import type { components } from "./schema";

export type MySavedListOut = components["schemas"]["MySavedListOut"];
export type MySavedRowOut = components["schemas"]["MySavedRowOut"];
export type ReportViewResultOut = components["schemas"]["ReportViewResultOut"];

export const mySavedKeys = {
  // Every list of the page, whatever its search, kind and visibility (a prefix for invalidation after a delete).
  lists: ["me", "saved", "list"] as const,
  list: (q: string, kind: string, visibility: string) => ["me", "saved", "list", q, kind, visibility] as const,
};

// The saved things the viewer may see. "" for a filter leaves it out (the server then means all).
export async function fetchMySaved(q: string, kind: string, visibility: string): Promise<MySavedListOut> {
  const query: { q?: string; kind?: string; visibility?: string } = {};
  if (q) query.q = q;
  if (kind) query.kind = kind;
  if (visibility) query.visibility = visibility;
  const result = await api.GET("/api/v1/me/saved", { params: { query } });
  return unwrapQuery<MySavedListOut>(result, "saved request failed");
}

// The viewer's saved things for the search text, kind ("table", "view" or "") and visibility ("shared", "private" or "").
// The last rows stay on screen while a new search loads, so the list does not blank on each keystroke.
export function useMySaved(q: string, kind: string, visibility: string) {
  return useQuery({
    queryKey: mySavedKeys.list(q, kind, visibility),
    retry: retryMe,
    refetchOnWindowFocus: false,
    placeholderData: keepPreviousData,
    queryFn: () => fetchMySaved(q, kind, visibility),
  });
}

// Deletes report view `id` (POST reports/views/{pk}/delete; its author or a manager). A refusal (403 "forbidden", or a
// 404) is thrown as a WorkspaceWriteError whose `text` is the server's first line, so errorText shows it. On success it
// calls onDeleted and refetches the page's lists.
export function useDeleteReportView(id: number, options: { onDeleted?: () => void } = {}) {
  const queryClient: QueryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        const out = await postWithCsrfRetry<ReportViewResultOut>(queryClient, () =>
          api.POST("/api/v1/reports/views/{pk}/delete", { params: { path: { pk: id } } }),
        );
        if (!out.ok) throw new WorkspaceWriteError(200, "", out.form_errors[0] || out.error || "");
        return out;
      } catch (error) {
        if (error instanceof WorkspaceWriteError) throw error;
        const failure = error as Partial<ApiFailure>;
        throw new WorkspaceWriteError(failure.status ?? 0, failure.code ?? "", failure.formErrors?.[0] ?? "");
      }
    },
    onSuccess: async () => {
      options.onDeleted?.();
      await queryClient.invalidateQueries({ queryKey: mySavedKeys.lists });
    },
  });
}
