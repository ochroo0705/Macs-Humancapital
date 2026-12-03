import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";

export type AssistantSettingsForm = components["schemas"]["AssistantSettingsFormOut"];
export type AssistantField = components["schemas"]["AssistantFieldOut"];
export type AssistantProvider = components["schemas"]["AssistantProviderOut"];
export type AssistantSaveOut = components["schemas"]["AssistantSaveOut"];
export type AssistantConnectionOut = components["schemas"]["AssistantConnectionOut"];
export type ExampleForm = components["schemas"]["ExampleFormOut"];
export type ExampleSaveOut = components["schemas"]["ExampleSaveOut"];
// The four settings fields as typed text: provider, api_key, model, timeout. The key box is empty unless a new key is typed.
export type AssistantValues = Record<string, string>;
// The correction form's values by field name (booleans for the tick box, text for the rest).
export type ExampleValues = Record<string, string | boolean>;

// Query keys. The settings page is one form; a correction form carries its pk ("add" for the add form) and its source.
export const assistantKeys = {
  settings: () => ["admin-assistant", "settings"] as const,
  example: (pk: number | undefined, source: string) =>
    ["admin-assistant", "example", pk === undefined ? "add" : pk, source] as const,
};

// The assistant settings page. Always refetched when shown (staleTime 0): the values are what the user edits.
export function useAssistantSettings() {
  return useQuery({
    queryKey: assistantKeys.settings(),
    retry: retryMe,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-assistant/settings");
      // Not a no-op: the GET's inline response type spells a choice string[][] (tsc fails without this cast), while the
      // AssistantFieldOut component says [string, string][]. The component is a subtype of the inline type, so this only narrows.
      return unwrapQuery<AssistantSettingsForm>(result as Settled<AssistantSettingsForm>, "admin request failed");
    },
  });
}

// Saves the settings. A refusal answers 200 with ok false and writes nothing, so nothing is refreshed then. On ok the
// settings and the admin home (its counts) are refreshed.
export function useSaveAssistantSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    // The typed key is this mutation's variable: it is not kept in the mutation cache after the answer.
    gcTime: 0,
    mutationFn: (values: AssistantValues) =>
      postWithCsrfRetry<AssistantSaveOut>(queryClient, () =>
        api.POST("/api/v1/admin-assistant/settings", { body: { values } }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: assistantKeys.settings() }),
          queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
        ]);
      }
    },
  });
}

// Tries the typed values against the provider. Never saves; an empty key box uses the saved key on the server.
export function useTestAssistantConnection() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (values: AssistantValues) =>
      postWithCsrfRetry<AssistantConnectionOut>(queryClient, () =>
        api.POST("/api/v1/admin-assistant/settings/test", { body: { values } }),
      ),
  });
}

// The correction form: the add form (pk undefined, optionally prefilled from ?source=<pk>) or the edit form of row pk.
// Kept only while it is shown (gcTime 0).
export function useExampleForm(pk: number | undefined, source: string) {
  return useQuery({
    queryKey: assistantKeys.example(pk, source),
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-assistant/examples/form", {
        params: { query: { pk, source: source === "" ? undefined : source } },
      });
      return unwrapQuery<ExampleForm>(result, "admin request failed");
    },
  });
}

// Saves a correction: pk undefined adds one, a pk edits that row. A refusal answers 200 with ok false and writes nothing.
export function useSaveExample(pk: number | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (values: ExampleValues) =>
      postWithCsrfRetry<ExampleSaveOut>(queryClient, () =>
        api.POST("/api/v1/admin-assistant/examples/save", { body: { pk: pk ?? null, values } }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: ["admin-assistant", "example"] }),
          queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
        ]);
      }
    },
  });
}
