import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, getCsrf, redirectToLogin } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { apiFailure, postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";
import type { EditorDoc, FieldInfo } from "../screens/admin/ordertemplates/editorDoc";

export type OrderTemplateListOut = components["schemas"]["OrderTemplateListOut"];
export type OrderTemplateRowOut = components["schemas"]["OrderTemplateRowOut"];
export type OrderTemplateSaveOut = components["schemas"]["OrderTemplateSaveOut"];

// A group of the side panel: the fields that fill for this order type, grouped as on the order pages.
export type OrderTemplatePanelGroup = { group: string; items: FieldInfo[] };

// One person the preview can be drawn for (pk, and the label shown in the picker).
export type OrderTemplateEmployeeChoice = { pk: number; label: string };

// The editor page of one template. The schema types these as open dicts; the server's shapes are written here.
// `doc` is null when the editor cannot show the stored file (the page is read-only then).
export type OrderTemplatePageOut = Omit<
  components["schemas"]["OrderTemplateEditorPageOut"],
  "doc" | "fields" | "panel_groups" | "other_fields" | "employee_choices" | "letterhead"
> & {
  doc: EditorDoc | null;
  fields: FieldInfo[];
  panel_groups: OrderTemplatePanelGroup[];
  other_fields: FieldInfo[];
  employee_choices: OrderTemplateEmployeeChoice[];
  letterhead: Record<string, unknown>;
};

// The body of a preview: the unsaved document (null on a read-only page: the stored file is drawn), the person, and
// the letterhead switch.
export type OrderTemplatePreviewIn = {
  doc: EditorDoc | null;
  employee_id: number | null;
  show_letterhead: boolean;
};

// Query keys. Every order template key starts with "admin", "order-templates". A page's key carries its pk.
export const orderTemplateKeys = {
  list: () => ["admin", "order-templates", "list"] as const,
  page: (pk: number) => ["admin", "order-templates", "page", pk] as const,
};

// A preview the server refused (400): the server's own messages, in Mongolian, for the page to show.
export class PreviewError extends Error {
  readonly status: number;
  readonly messages: string[];

  constructor(status: number, messages: string[]) {
    super(messages[0] ?? "preview failed");
    this.name = "PreviewError";
    this.status = status;
    this.messages = messages;
  }
}

// Refreshes what a template write can change: the template list, this template's page and the admin home (its
// counts and recent actions).
function invalidateOrderTemplate(queryClient: QueryClient, pk: number) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: orderTemplateKeys.list() }),
    queryClient.invalidateQueries({ queryKey: orderTemplateKeys.page(pk) }),
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
  ]);
}

// The six order types with their source, and whether the user may change them. Not kept between visits (the list
// is read fresh each time the page opens).
export function useOrderTemplateList() {
  return useQuery({
    queryKey: orderTemplateKeys.list(),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-order-templates");
      return unwrapQuery<OrderTemplateListOut>(result, "admin request failed");
    },
  });
}

// The editor page of template `pk`. Always fetched fresh (staleTime 0) and kept only while shown (gcTime 0). A 403 or
// 404 is rethrown with its status for the house pages.
export function useOrderTemplatePage(pk: number) {
  return useQuery({
    queryKey: orderTemplateKeys.page(pk),
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-order-templates/{pk}", { params: { path: { pk } } });
      // Not a no-op: the schema spells the page's doc, fields and choices as open dicts; OrderTemplatePageOut narrows them.
      return unwrapQuery<OrderTemplatePageOut>(result as Settled<OrderTemplatePageOut>, "admin request failed");
    },
  });
}

// A JSON POST. The typed client cannot take a body for these routes (the schema declares none), so this sends a
// Request with the same CSRF header and 401 handling as client.ts, and answers the same shape as the typed client.
async function sendJson<T>(url: string, body: unknown): Promise<Settled<T>> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getCsrf();
  if (token) headers["X-CSRFToken"] = token;
  const response = await fetch(new Request(url, { method: "POST", headers, body: JSON.stringify(body) }));
  if (response.status === 401) redirectToLogin();
  const data: unknown = await response.json().catch(() => undefined);
  return response.ok ? { response, data: data as T } : { response, error: data };
}

export type SaveOrderTemplateVars = {
  pk: number;
  updatedAt: string;
  doc: EditorDoc;
  showLetterhead: boolean;
};

// Saves the document in one JSON request. A refusal (stale, not editable, invalid) answers 200 with ok false and
// writes nothing, so nothing is refreshed then.
export function useSaveOrderTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ pk, updatedAt, doc, showLetterhead }: SaveOrderTemplateVars) =>
      postWithCsrfRetry<OrderTemplateSaveOut>(queryClient, () =>
        sendJson<OrderTemplateSaveOut>(`/api/v1/admin-order-templates/${pk}/save`, {
          updated_at: updatedAt,
          doc,
          show_letterhead: showLetterhead,
        }),
      ),
    onSuccess: (result, vars) => {
      if (result.ok) return invalidateOrderTemplate(queryClient, vars.pk);
    },
  });
}

// Puts template `pk` back to the starter file (the bundled .docx). The letterhead switch goes back on.
export function useResetOrderTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (pk: number) =>
      postWithCsrfRetry<OrderTemplateSaveOut>(queryClient, () =>
        api.POST("/api/v1/admin-order-templates/{pk}/reset", { params: { path: { pk } } }),
      ),
    onSuccess: (result, pk) => {
      if (result.ok) return invalidateOrderTemplate(queryClient, pk);
    },
  });
}

// The multipart body of an upload: the file (when one is chosen) and the letterhead switch as "true" or "false".
function uploadFormData(body: { show_letterhead?: string }, file: File | null): FormData {
  const form = new FormData();
  if (file) form.append("file", file);
  form.append("show_letterhead", body.show_letterhead ?? "false");
  return form;
}

export type UploadOrderTemplateVars = {
  pk: number;
  file: File | null;
  showLetterhead: boolean;
};

// Replaces template `pk` with an uploaded .docx. The server applies the file rules; a refused file answers 200 with
// ok false and writes nothing.
export function useUploadOrderTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ pk, file, showLetterhead }: UploadOrderTemplateVars) =>
      postWithCsrfRetry<OrderTemplateSaveOut>(queryClient, () =>
        api.POST("/api/v1/admin-order-templates/{pk}/upload", {
          params: { path: { pk } },
          body: { show_letterhead: showLetterhead ? "true" : "false" },
          bodySerializer: (formBody) => uploadFormData(formBody, file),
        }),
      ),
    onSuccess: (result, vars) => {
      if (result.ok) return invalidateOrderTemplate(queryClient, vars.pk);
    },
  });
}

// The PDF of the unsaved document for one person (or the stored file when doc is null). Creates nothing. Resolves a
// Blob of type application/pdf. A refusal of the document (400) rejects with a PreviewError carrying the server's
// messages; any other failure rejects with the usual failure (status set).
export async function previewOrderTemplate(pk: number, body: OrderTemplatePreviewIn): Promise<Blob> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getCsrf();
  if (token) headers["X-CSRFToken"] = token;
  const response = await fetch(
    new Request(`/api/v1/admin-order-templates/${pk}/preview`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    }),
  );
  if (response.status === 401) redirectToLogin();
  if (response.ok) {
    const pdf = await response.blob();
    return new Blob([pdf], { type: "application/pdf" });
  }
  const data = (await response.json().catch(() => undefined)) as { errors?: unknown } | undefined;
  if (response.status === 400) {
    throw new PreviewError(400, Array.isArray(data?.errors) ? (data.errors as string[]) : []);
  }
  throw apiFailure(response, data, "request failed");
}

// The address of the .docx download: the current file, or the starter file the template falls back to.
export function downloadUrl(pk: number, which: "current" | "starter"): string {
  return `/api/v1/admin-order-templates/${pk}/download?which=${which}`;
}
