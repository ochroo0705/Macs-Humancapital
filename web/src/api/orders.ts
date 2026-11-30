import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, getCsrf, redirectToLogin } from "./client";
import { invalidateEventWrites, type HrPopupOut, type HrPopupResultOut } from "./events";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";

export type OrderHistoryOut = components["schemas"]["OrderHistoryOut"];
export type OrderAttachmentDeleteOut = components["schemas"]["OrderAttachmentDeleteOut"];

// Which pop-up of an order: the edit (number, date, summary, issued by), the file upload (the file boxes) or the cancel
// (the reason).
export type OrderPopupKind = "edit" | "upload" | "cancel";

// The edit, upload or cancel pop-up of one order. Kept only while open (gcTime 0), like useCorrectionForm.
export function useOrderPopup(pk: number, orderId: number, kind: OrderPopupKind, enabled: boolean) {
  return useQuery({
    queryKey: ["employee", pk, "order-popup", orderId, kind],
    enabled,
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    // A reconnect refetch would replace the form under what the user has typed.
    refetchOnReconnect: false,
    queryFn: async () => {
      if (kind === "edit") {
        const result = await api.GET("/api/v1/employees/{pk}/orders/{order_id}/edit", {
          params: { path: { pk, order_id: orderId } },
        });
        return unwrapQuery<HrPopupOut>(result, "order request failed");
      }
      if (kind === "cancel") {
        const result = await api.GET("/api/v1/employees/{pk}/orders/{order_id}/cancel", {
          params: { path: { pk, order_id: orderId } },
        });
        return unwrapQuery<HrPopupOut>(result, "order request failed");
      }
      const result = await api.GET("/api/v1/employees/{pk}/orders/{order_id}/upload", {
        params: { path: { pk, order_id: orderId } },
      });
      return unwrapQuery<HrPopupOut>(result, "order request failed");
    },
  });
}

// Cancels a registered order with the posted reason (field name `reason`). A refusal answers 200 with ok false and
// writes nothing; nothing is invalidated then.
export function useSubmitOrderCancel(pk: number, orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ values }: { values: Record<string, string> }) =>
      postWithCsrfRetry<HrPopupResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/orders/{order_id}/cancel", {
          params: { path: { pk, order_id: orderId } },
          body: { values },
        }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return invalidateOrderWrites(queryClient, pk);
      }
    },
  });
}

// Saves the edit of an order. Field names are unprefixed (number, date, summary, issued_by). A refusal answers 200 with
// ok false and writes nothing; nothing is invalidated then.
export function useSubmitOrderEdit(pk: number, orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ values }: { values: Record<string, string> }) =>
      postWithCsrfRetry<HrPopupResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/orders/{order_id}/edit", {
          params: { path: { pk, order_id: orderId } },
          body: { values },
        }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return invalidateOrderWrites(queryClient, pk);
      }
    },
  });
}

// Attaches files to an order. The typed body cannot carry files, so the serializer builds the multipart body with each
// file as its own part named `files` (several parts of the same name; the old single part `file` is no longer read).
// With no files the multipart body has no `files` part, so the server answers its own «required» message. A refused
// file (wrong type, too big, missing) answers 200 with ok false.
export function useSubmitOrderUpload(pk: number, orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ files }: { files: File[] }) =>
      postWithCsrfRetry<HrPopupResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/orders/{order_id}/upload", {
          params: { path: { pk, order_id: orderId } },
          body: {},
          bodySerializer: () => {
            const form = new FormData();
            for (const file of files) form.append("files", file);
            return form;
          },
        }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: ["employee", pk, "order-detail", orderId] }),
          invalidateOrderWrites(queryClient, pk),
        ]);
      }
    },
  });
}

// Removes one extra file (an attachment) of an order. `deleteUrl` is the attachment's delete_url from the order detail
// (`/api/v1/employees/{pk}/orders/{order_id}/attachments/{attachment_id}/delete`), posted verbatim: the path is never
// rebuilt from pk or orderId. A refusal answers 200 with ok false and the messages; nothing is invalidated then. The open
// order detail refetches its list, and the employee's work and the event keys refresh as after any order write.
export function useDeleteOrderAttachment(pk: number, orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ deleteUrl }: { deleteUrl: string }) =>
      postWithCsrfRetry<OrderAttachmentDeleteOut>(queryClient, () => postUrl<OrderAttachmentDeleteOut>(deleteUrl)),
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: ["employee", pk, "order-detail", orderId] }),
          invalidateOrderWrites(queryClient, pk),
        ]);
      }
    },
  });
}

// POSTs a server-given URL as it is. The typed client only takes a literal route, so this sends a Request with the same
// CSRF header the typed client sends (client.ts), and answers the same shape as the typed client (response, data, error).
async function postUrl<T>(url: string): Promise<Settled<T>> {
  const response = await fetch(new Request(url, { method: "POST", headers: { "X-CSRFToken": getCsrf() } }));
  if (response.status === 401) redirectToLogin();
  const body: unknown = await response.json().catch(() => undefined);
  return response.ok ? { response, data: body as T } : { response, error: body };
}

// The order's history (newest first). Read-only: a write never refreshes it, and nothing here invalidates.
export function useOrderHistory(pk: number, orderId: number, enabled: boolean) {
  return useQuery({
    queryKey: ["employee", pk, "order-history", orderId],
    enabled,
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/employees/{pk}/orders/{order_id}/history", {
        params: { path: { pk, order_id: orderId } },
      });
      return unwrapQuery<OrderHistoryOut>(result, "order request failed");
    },
  });
}

// An order edit or upload changes what an event changes (work, salary, activity, and the Today and attention lists), so
// it invalidates the same keys as an event write. Nothing is invalidated on a refusal (ok false).
function invalidateOrderWrites(queryClient: QueryClient, pk: number) {
  return invalidateEventWrites(queryClient, pk);
}
