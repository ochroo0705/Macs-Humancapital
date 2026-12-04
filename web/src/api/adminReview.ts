import { useQuery, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { fileName, saveBlob } from "./download";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery, type Settled } from "./mutate";
import type { components } from "./schema";

export type ReviewListOut = components["schemas"]["ReviewListOut"];
export type ReviewRowOut = components["schemas"]["ReviewRowOut"];
export type ReviewActionOut = components["schemas"]["ReviewActionOut"];
export type ReviewFilterOut = components["schemas"]["ReviewFilterOut"];
export type ActionResult = components["schemas"]["ReviewActionResultOut"];

// What a list read asks for: the search text, the page from 1, and the filter values by name ("" = not applied).
export type ReviewParams = { q: string; page: number; filters: Record<string, string> };

// The filters as the API reads them: f.<name> query parameters, empty values left out.
function filterParams(filters: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const name of Object.keys(filters).sort()) {
    if (filters[name] !== "") out[`f.${name}`] = filters[name];
  }
  return out;
}

// Query key of a list. Every review key starts with "admin", "review" and the slug, so a write refreshes the slug's lists.
export const reviewKeys = {
  list: (slug: string, params: ReviewParams) =>
    ["admin", "review", slug, params.q, params.page, JSON.stringify(filterParams(params.filters))] as const,
};

// One page of a review list: the rows, the columns, the filters and the actions the user holds the right for.
export async function reviewList(slug: string, params: ReviewParams): Promise<ReviewListOut> {
  const result = await api.GET("/api/v1/admin-review/{slug}", {
    params: { path: { slug }, query: { q: params.q, page: params.page, ...filterParams(params.filters) } },
  });
  return unwrapQuery<ReviewListOut>(result, "admin request failed");
}

// Runs one row action on explicit ids (at most 200). Answers the counts and the refused reasons; a refusal of the right
// is thrown with status 403. The query client is required: postWithCsrfRetry needs it to refresh a stale CSRF token.
export async function runReviewAction(
  slug: string,
  action: string,
  ids: number[],
  queryClient: QueryClient,
): Promise<ActionResult> {
  return postWithCsrfRetry<ActionResult>(queryClient, () =>
    api.POST("/api/v1/admin-review/{slug}/actions", { params: { path: { slug } }, body: { action, ids } }),
  );
}

// Exports the ticked rows as a file and saves it under the name the server gives. A refusal saves nothing.
export async function exportReview(slug: string, ids: number[], queryClient: QueryClient): Promise<void> {
  const seen: { response: Response | null } = { response: null };
  const blob = await postWithCsrfRetry<Blob>(queryClient, async () => {
    const result = await api.POST("/api/v1/admin-review/{slug}/export", {
      params: { path: { slug } },
      body: { ids },
      parseAs: "blob",
    });
    seen.response = result.response;
    return result as Settled<Blob>;
  });
  saveBlob(blob, fileName(seen.response?.headers.get("Content-Disposition") ?? null, `${slug}.json`));
}

// Refreshes what a write of a review list can change: the list's own pages and the admin home (its counts).
export function invalidateReview(queryClient: QueryClient, slug: string) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["admin", "review", slug] }),
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
  ]);
}

// One page of a review list. The last answer stays on screen while another page of the same slug loads.
export function useReviewList(slug: string, params: ReviewParams) {
  return useQuery({
    queryKey: reviewKeys.list(slug, params),
    queryFn: () => reviewList(slug, params),
    retry: retryMe,
    refetchOnWindowFocus: false,
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[2] === slug ? previous : undefined),
  });
}
