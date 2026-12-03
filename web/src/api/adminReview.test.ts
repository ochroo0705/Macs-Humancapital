// The harness is imported first: it stubs fetch before ./client (and so ./adminReview) load.
import { fetchMock, jsonResponse, newClient, resetFetch, resetObservers, wrapperFor } from "./testSupport";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import { exportReview, reviewList, runReviewAction, useReviewList, type ReviewListOut } from "./adminReview";

const h = vi.hoisted(() => ({ saveBlob: vi.fn() }));

vi.mock("./download", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./download")>()),
  saveBlob: (...args: unknown[]) => h.saveBlob(...args),
}));

const LIST: ReviewListOut = {
  slug: "verified-queries",
  label: "Шалгах дараалал",
  columns: [{ name: "question", label: "Асуулт", kind: "text" }],
  filters: [],
  rows: [{ id: 4, cells: ["Хүсэлт 4"], flags: [] }],
  page: 2,
  pages: 3,
  total: 101,
  q: "ban",
  filter_values: { status: "PROPOSED" },
  actions: [{ name: "approve", label: "Зөвшөөрөх", confirm: "" }],
  can_add: false,
};

beforeEach(() => {
  setCsrf("tok");
  h.saveBlob.mockReset();
});

afterEach(() => {
  cleanup();
  resetObservers();
  resetFetch();
});

describe("reviewList", () => {
  it("gets the list with q, page and the f.<name> filters in the query", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, LIST));
    const answer = await reviewList("verified-queries", {
      q: "ban",
      page: 2,
      filters: { status: "PROPOSED", empty: "" },
    });
    const url = new URL((fetchMock.mock.calls[0][0] as Request).url);
    expect(url.pathname).toBe("/api/v1/admin-review/verified-queries");
    expect(url.searchParams.get("q")).toBe("ban");
    expect(url.searchParams.get("page")).toBe("2");
    expect(url.searchParams.get("f.status")).toBe("PROPOSED");
    expect(url.searchParams.has("f.empty")).toBe(false);
    expect(answer.rows[0].id).toBe(4);
  });

  it("the hook answers the list and rejects a 403 with the status", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    const { result } = renderHook(() => useReviewList("verified-queries", { q: "", page: 1, filters: {} }), {
      wrapper: wrapperFor(newClient()),
    });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status?: number }).status).toBe(403);
  });
});

describe("runReviewAction", () => {
  it("posts {action, ids} to the slug's actions route and answers the result", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { done: 1, skipped: 1, refused: ["Өөрийн санал"] }));
    const result = await runReviewAction("verified-queries", "approve", [4, 9], newClient());
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(request.method).toBe("POST");
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-review/verified-queries/actions");
    expect(await request.json()).toEqual({ action: "approve", ids: [4, 9] });
    expect(result).toEqual({ done: 1, skipped: 1, refused: ["Өөрийн санал"] });
  });

  it("a 403 rejects and carries the status", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    await expect(runReviewAction("verified-queries", "approve", [4], newClient())).rejects.toMatchObject({
      status: 403,
    });
  });
});

describe("exportReview", () => {
  it("posts {ids} and saves the file under the server's name", async () => {
    fetchMock.mockResolvedValue(
      new Response("[]", {
        status: 200,
        headers: { "Content-Type": "application/json", "Content-Disposition": 'attachment; filename="examples.json"' },
      }),
    );
    await exportReview("help-examples", [4], newClient());
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-review/help-examples/export");
    expect(await request.json()).toEqual({ ids: [4] });
    expect(h.saveBlob).toHaveBeenCalledTimes(1);
    expect(h.saveBlob.mock.calls[0][1]).toBe("examples.json");
  });

  it("a refusal saves nothing and rejects with the status", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    await expect(exportReview("help-examples", [4], newClient())).rejects.toMatchObject({ status: 403 });
    expect(h.saveBlob).not.toHaveBeenCalled();
  });
});
