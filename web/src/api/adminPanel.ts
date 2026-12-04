import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type AdminHomeOut = components["schemas"]["AdminHomeOut"];
export type AdminListOut = components["schemas"]["AdminListOut"];
export type AdminFormOut = components["schemas"]["AdminFormOut"];
export type AdminFieldOut = components["schemas"]["AdminFieldOut"];
export type AdminSaveOut = components["schemas"]["AdminSaveOut"];

// The form values of a write: every box by its field name; an empty box is "".
export type AdminValues = Record<string, string>;

// Query keys. Every admin key starts with "admin". A list's key carries its slug, search text and page, so a write
// refreshes the lists of that slug (a prefix match); a form's key carries its slug and pk ("add" for the add form).
export const adminKeys = {
  home: () => ["admin", "home"] as const,
  list: (slug: string, q: string, page: number) => ["admin", "list", slug, q, page] as const,
  form: (slug: string, pk: number | undefined) => ["admin", "form", slug, pk === undefined ? "add" : pk] as const,
};

// The admin home: the groups of models the user may see and the recent actions.
export function useAdminHome() {
  return useQuery({
    queryKey: adminKeys.home(),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-panel");
      return unwrapQuery<AdminHomeOut>(result, "admin request failed");
    },
  });
}

// One model's rows: the search text is sent as typed, the server trims it; `page` starts at 1.
export function useAdminList(slug: string, q: string, page: number) {
  return useQuery({
    queryKey: adminKeys.list(slug, q, page),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-panel/{slug}", {
        params: { path: { slug }, query: { q, page } },
      });
      return unwrapQuery<AdminListOut>(result, "admin request failed");
    },
  });
}

// The form of a model: the add form with pk undefined, the edit form of row `pk`. Kept only while it is shown
// (gcTime 0), because it carries values the user may change, so a reopened form never shows stale values.
export function useAdminForm(slug: string, pk: number | undefined) {
  return useQuery({
    queryKey: adminKeys.form(slug, pk),
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-panel/{slug}/form", {
        params: { path: { slug }, query: pk === undefined ? {} : { pk } },
      });
      return unwrapQuery<AdminFormOut>(result, "admin request failed");
    },
  });
}

// Refreshes what a write of model `slug` can change: the home (its counts and recent actions) and the model's lists.
export function invalidateAdmin(queryClient: QueryClient, slug: string) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
    queryClient.invalidateQueries({ queryKey: ["admin", "list", slug] }),
  ]);
}

// Adds a row (pk undefined) or changes row `pk` of model `slug`. A refusal answers 200 with ok false and writes nothing,
// so nothing is invalidated then; the caller shows the errors and keeps the form open.
export function useSaveAdmin(slug: string, pk: number | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (values: AdminValues) =>
      postWithCsrfRetry<AdminSaveOut>(queryClient, () =>
        pk === undefined
          ? api.POST("/api/v1/admin-panel/{slug}", { params: { path: { slug } }, body: { values } })
          : api.POST("/api/v1/admin-panel/{slug}/{pk}", { params: { path: { slug, pk } }, body: { values } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAdmin(queryClient, slug);
    },
  });
}

// Deletes row `pk` of model `slug`. Answers ok true when the row is gone.
export function useDeleteAdmin(slug: string, pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postWithCsrfRetry<components["schemas"]["AdminOkOut"]>(queryClient, () =>
        api.POST("/api/v1/admin-panel/{slug}/{pk}/delete", { params: { path: { slug, pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAdmin(queryClient, slug);
    },
  });
}
