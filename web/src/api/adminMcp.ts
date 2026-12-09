import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type McpTokenForm = components["schemas"]["McpTokenFormOut"];
export type McpUserChoice = components["schemas"]["McpUserChoiceOut"];
export type McpIssued = components["schemas"]["McpIssuedOut"];
export type McpPlan = components["schemas"]["McpPlanOut"];

// The error code of an issue refused because the customer's plan does not include AI холболт (the server enforces it;
// the client only shows a calmer page). The refusal is a 403 whose body carries this code.
export const NOT_IN_PLAN_CODE = "not_in_plan";

// The issue form is one form with no pk; its key is fixed.
export const mcpKeys = {
  tokenForm: () => ["admin-mcp", "tokens", "form"] as const,
  plan: () => ["admin-mcp", "plan"] as const,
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

// Whether the customer's plan includes AI холболт. Only a friendly display: the server refuses an issue anyway.
export function useAdminMcpPlan() {
  return useQuery({
    queryKey: mcpKeys.plan(),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-mcp/plan");
      return unwrapQuery<McpPlan>(result, "admin request failed");
    },
  });
}

// True when an issue failure is the plan refusal (the ApiFailure of postWithCsrfRetry carries the body's code).
export function isNotInPlan(error: unknown): boolean {
  return (error as { code?: string } | null)?.code === NOT_IN_PLAN_CODE;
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
