import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type McpTokenForm = components["schemas"]["McpTokenFormOut"];
export type McpUserChoice = components["schemas"]["McpUserChoiceOut"];
export type McpIssued = components["schemas"]["McpIssuedOut"];

// The issue form is one form with no pk; its key is fixed.
export const mcpKeys = {
  tokenForm: () => ["admin-mcp", "tokens", "form"] as const,
};

// The issue form: the active users to choose from and whether the user may issue. Kept only while shown (gcTime 0).
export function useTokenForm() {
  return useQuery({
    queryKey: mcpKeys.tokenForm(),
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-mcp/tokens/form");
      return unwrapQuery<McpTokenForm>(result, "admin request failed");
    },
  });
}

// Issues a token. The raw token is the mutation's own answer, shown once by the page; it is never cached (gcTime 0).
// A refusal answers 200 with ok false and writes nothing. On ok the review list of tokens and the admin home are refreshed.
export function useIssueToken() {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: ({ userId, name }: { userId: number; name: string }) =>
      postWithCsrfRetry<McpIssued>(queryClient, () =>
        api.POST("/api/v1/admin-mcp/tokens", { body: { user_id: userId, name } }),
      ),
    onSuccess: (result) => {
      if (result.ok) {
        return Promise.all([
          queryClient.invalidateQueries({ queryKey: ["admin", "review", "mcp-tokens"] }),
          queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
        ]);
      }
    },
  });
}
