import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import { invalidateEmployee } from "./employeeWrites";
import type { components } from "./schema";

export type ProfileRequestOut = components["schemas"]["ProfileRequestOut"];
export type ProfileRequestItemOut = components["schemas"]["ProfileRequestItemOut"];
export type ProfileRequestResultOut = components["schemas"]["ProfileRequestResultOut"];

// The employee's open profile change request (the old and new values of the owner's pending edit). HR with the manage
// right or the owner may read it; anyone else gets 403 and no retry (retryMe).
export function useProfileRequest(pk: number) {
  return useQuery({
    queryKey: ["employee", pk, "profile-request"],
    retry: retryMe,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/employees/{pk}/profile-request", { params: { path: { pk } } });
      return unwrapQuery<ProfileRequestOut>(result, "employee request failed");
    },
  });
}

// After a decision (approve, reject, withdraw) the request, the head, and every part of the page that an applied
// change can touch are refetched, so the page shows the new values at once.
function refreshAfterDecision(queryClient: QueryClient, pk: number) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["employee", pk, "profile-request"], exact: true }),
    invalidateEmployee(queryClient, pk, ["work", "salary", "personal", "activity", "page-form"]),
  ]);
}

// HR's decisions on the open request. A business refusal answers 200 with ok false, which the caller shows; the page
// refreshes only after ok true.
export function useDecideProfileRequest(pk: number) {
  const queryClient = useQueryClient();
  const approve = useMutation({
    mutationFn: () =>
      postWithCsrfRetry<ProfileRequestResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/profile-request/approve", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return refreshAfterDecision(queryClient, pk);
    },
  });
  const reject = useMutation({
    mutationFn: (note: string) =>
      postWithCsrfRetry<ProfileRequestResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/profile-request/reject", { params: { path: { pk } }, body: { note } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return refreshAfterDecision(queryClient, pk);
    },
  });
  return { approve, reject };
}

// The owner takes back their own open request.
export function useWithdrawProfileRequest(pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postWithCsrfRetry<ProfileRequestResultOut>(queryClient, () =>
        api.POST("/api/v1/employees/{pk}/profile-request/withdraw", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return refreshAfterDecision(queryClient, pk);
    },
  });
}
