import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type TemplateListOut = components["schemas"]["TemplateListOut"];
export type TemplateRowOut = components["schemas"]["TemplateRowOut"];
export type TemplateFormOut = components["schemas"]["TemplateFormOut"];
export type TemplateChoiceOut = components["schemas"]["TemplateChoiceOut"];
export type TemplateValuesIn = components["schemas"]["TemplateValuesIn"];
export type TaskRowIn = components["schemas"]["TaskRowIn"];
export type TaskRowOut = components["schemas"]["TaskRowOut"];
export type TemplateSaveOut = components["schemas"]["TemplateSaveOut"];
export type TemplateOkOut = components["schemas"]["TemplateOkOut"];

// Query keys. Every checklist key starts with "admin", "checklists". A list's key carries the kind and active filter
// as typed ("" for all); a form's key carries its pk ("add" for the add form).
export const checklistKeys = {
  list: (kind: string, active: string) => ["admin", "checklists", "list", kind, active] as const,
  form: (pk: number | null) => ["admin", "checklists", "form", pk === null ? "add" : pk] as const,
};

// Refreshes what a template write or delete can change: the template lists and the admin home (its counts and
// recent actions).
export function invalidateChecklists(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["admin", "checklists", "list"] }),
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
  ]);
}

// The template list, filtered by kind and active ("1" or "0"; "" for all), as the Django list filters.
export function useChecklistList(kind: string, active: string) {
  return useQuery({
    queryKey: checklistKeys.list(kind, active),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-checklists", { params: { query: { kind, active } } });
      return unwrapQuery<TemplateListOut>(result, "admin request failed");
    },
  });
}

// The template form: the add form with pk null, the edit form of template `pk`. Always fetched fresh (staleTime 0)
// and kept only while it is shown (gcTime 0), so a reopened form never shows stale values. A 403 or 404 is rethrown
// with its status for the house pages.
export function useChecklistForm(pk: number | null) {
  return useQuery({
    queryKey: checklistKeys.form(pk),
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-checklists/form", {
        params: { query: pk === null ? {} : { pk } },
      });
      return unwrapQuery<TemplateFormOut>(result, "admin request failed");
    },
  });
}

// Saves a template: `pk` null adds, a number changes that template. The row and all its tasks are one save on the
// server. A refusal answers 200 with ok false and writes nothing, so nothing is refreshed then.
export function useSaveChecklist() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ pk, values }: { pk: number | null; values: TemplateValuesIn }) =>
      postWithCsrfRetry<TemplateSaveOut>(queryClient, () =>
        pk === null
          ? api.POST("/api/v1/admin-checklists", { body: values })
          : api.POST("/api/v1/admin-checklists/{pk}", { params: { path: { pk } }, body: values }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateChecklists(queryClient);
    },
  });
}

// Deletes template `pk` with its tasks. Answers ok true when the template is gone.
export function useDeleteChecklist() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (pk: number) =>
      postWithCsrfRetry<TemplateOkOut>(queryClient, () =>
        api.POST("/api/v1/admin-checklists/{pk}/delete", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateChecklists(queryClient);
    },
  });
}
