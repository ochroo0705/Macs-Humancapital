import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type RefListOut = components["schemas"]["RefListOut"];
export type RefRowOut = components["schemas"]["RefRowOut"];
export type RefSaveIn = components["schemas"]["RefSaveIn"];
export type RefSaveOut = components["schemas"]["RefSaveOut"];
export type RefDeleteOut = components["schemas"]["RefDeleteOut"];

// Query keys. Every reference key starts with "admin", "reference". A list's key carries its kind, search text and
// active filter ("" for all).
export const referenceKeys = {
  list: (kind: string, q: string, active: string) => ["admin", "reference", "list", kind, q, active] as const,
};

// Refreshes what a reference write or delete can change: the reference lists and the admin home.
export function invalidateReference(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["admin", "reference", "list"] }),
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
  ]);
}

// One reference kind's entries. The search text is sent as typed, the server trims it.
export function useReferenceList(kind: string, q: string, active: string) {
  return useQuery({
    queryKey: referenceKeys.list(kind, q, active),
    // While a new search or filter loads, the previous list stays on screen, so an open form keeps its typed text.
    placeholderData: keepPreviousData,
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-reference/{kind}", {
        params: { path: { kind }, query: { q, active } },
      });
      return unwrapQuery<RefListOut>(result, "admin request failed");
    },
  });
}

// Adds an entry (`pk` null) or changes entry `pk` of `kind`. A refusal answers 200 with ok false and writes nothing,
// so nothing is refreshed then.
export function useSaveReference() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ kind, pk, values }: { kind: string; pk: number | null; values: RefSaveIn }) =>
      postWithCsrfRetry<RefSaveOut>(queryClient, () =>
        pk === null
          ? api.POST("/api/v1/admin-reference/{kind}", { params: { path: { kind } }, body: values })
          : api.POST("/api/v1/admin-reference/{kind}/{pk}", { params: { path: { kind, pk } }, body: values }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateReference(queryClient);
    },
  });
}

// Deletes entry `pk` of `kind`. Answers ok true when it is gone; a refusal because it is still in use answers
// ok false with the message in form_errors, which is returned (not thrown) and refreshes nothing.
export function useDeleteReference() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ kind, pk }: { kind: string; pk: number }) =>
      postWithCsrfRetry<RefDeleteOut>(queryClient, () =>
        api.POST("/api/v1/admin-reference/{kind}/{pk}/delete", { params: { path: { kind, pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateReference(queryClient);
    },
  });
}
