// The harness is imported first: it stubs fetch before ./client (and so ./staffImport) load.
import {
  fetchMock,
  invalidatedKeys,
  jsonResponse,
  newClient,
  rejectionOf,
  resetFetch,
  resetObservers,
  urlOf,
  wrapperFor,
} from "./testSupport";
import { QueryClient } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import type { ApiFailure } from "./mutate";
import {
  downloadRejected,
  downloadTemplate,
  useAiGuesses,
  useImportMap,
  useImportResult,
  useRereadMap,
  useRunImport,
  useSaveMap,
  useUploadImport,
  wrongStepOf,
} from "./staffImport";

const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const FILE_LINE = "Зөвхөн .xlsx файл оруулна уу.";
const DRAFT = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";
const AI_OUT = { failed: false, suggestions: { "3": "position" } };
const WRITE_OK = { ok: true, errors: [], missing: [] };
const MAP_BODY = {
  columns: { "1": "name", "2": "position" },
  defaults: { branch: "Төв оффис" },
  date_format: "%d.%m.%Y",
  ai: { "2": "position" },
};

// The filter object invalidateQueries was called with.
type InvalidateFilter = {
  queryKey: unknown[];
  predicate?: (query: { queryKey: readonly unknown[] }) => boolean;
  refetchType?: string;
};

// Answers the AI guesses read with AI_OUT and every write with WRITE_OK.
function answerByPath() {
  fetchMock.mockImplementation((input: Request) =>
    Promise.resolve(
      new URL(input.url).pathname.endsWith("/map/ai") ? jsonResponse(200, AI_OUT) : jsonResponse(200, WRITE_OK),
    ),
  );
}

// How many times the AI guesses were fetched.
function aiFetches(): number {
  return fetchMock.mock.calls.filter(([input]) => new URL((input as Request).url).pathname.endsWith("/map/ai")).length;
}

describe("staff import API", () => {
  let client: QueryClient;
  let savedUrlApi: { create: typeof URL.createObjectURL; revoke: typeof URL.revokeObjectURL };

  beforeEach(() => {
    resetFetch();
    setCsrf("");
    client = newClient();
    savedUrlApi = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    resetObservers();
    URL.createObjectURL = savedUrlApi.create;
    URL.revokeObjectURL = savedUrlApi.revoke;
  });

  it("uploads one multipart part named file", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { id: DRAFT }));
    const { result } = renderHook(() => useUploadImport(), { wrapper: wrapperFor(client) });
    const file = new File(["xlsx"], "staff.xlsx", { type: XLSX });
    // The files are checked where they are appended to the FormData (see orders.test.tsx for the reason).
    const append = vi.spyOn(FormData.prototype, "append");

    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync({ file });
    });

    expect(out).toEqual({ id: DRAFT });
    expect(append.mock.calls).toEqual([["file", file]]);
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(request.method).toBe("POST");
    expect(urlOf(0).pathname).toBe("/api/v1/staff-import/upload");
    expect(request.headers.get("content-type")).toMatch(/^multipart\/form-data/);
  });

  it("upload 400 surfaces the file line", async () => {
    fetchMock.mockResolvedValue(jsonResponse(400, { field_errors: { file: [FILE_LINE] }, form_errors: [] }));
    const { result } = renderHook(() => useUploadImport(), { wrapper: wrapperFor(client) });
    const file = new File(["text"], "staff.xlsx", { type: XLSX });

    const caught = (await rejectionOf(() => result.current.mutateAsync({ file }))) as ApiFailure;

    expect(caught.message).toBe(FILE_LINE);
    expect(caught.status).toBe(400);
    expect(caught.fieldErrors.file).toEqual([FILE_LINE]);
  });

  it("wrongStepOf reads the step of a 409 and null for anything else", async () => {
    expect(wrongStepOf({ status: 409, code: "wrong_step", step: "preview" })).toBe("preview");
    expect(wrongStepOf({ status: 409, code: "wrong_step", step: "map" })).toBe("map");
    expect(wrongStepOf({ status: 409, code: "unreadable", detail: "x" })).toBeNull();
    expect(wrongStepOf({ status: 409, code: "wrong_step", step: "upload" })).toBeNull();
    expect(wrongStepOf({ status: 404, code: "not_found" })).toBeNull();
    expect(wrongStepOf(new Error("network"))).toBeNull();
    expect(wrongStepOf(null)).toBeNull();

    // The real path: a 409 answered to a read of the result step.
    fetchMock.mockResolvedValue(jsonResponse(409, { code: "wrong_step", step: "preview" }));
    const { result } = renderHook(() => useImportResult(DRAFT), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(wrongStepOf(result.current.error)).toBe("preview");
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/result`);
  });

  it("save map posts columns, defaults, date_format and ai", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, errors: [], missing: [] }));
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveMap(DRAFT), { wrapper: wrapperFor(client) });
    const body = {
      columns: { "1": "name", "2": "position" },
      defaults: { branch: "Төв оффис" },
      date_format: "%d.%m.%Y",
      ai: { "2": "position" },
    };

    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync(body);
    });

    expect(out).toEqual({ ok: true, errors: [], missing: [] });
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(request.method).toBe("POST");
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/map`);
    expect(JSON.parse(await request.text())).toEqual(body);
    expect(invalidatedKeys(invalidate)).toContainEqual(expect.objectContaining({ queryKey: ["staff-import", DRAFT] }));
  });

  it("useAiGuesses reports failed true without throwing", async () => {
    fetchMock.mockResolvedValue(new Response("provider down", { status: 500 }));
    const { result } = renderHook(() => useAiGuesses(DRAFT, true), { wrapper: wrapperFor(client) });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.isError).toBe(false);
    expect(result.current.data).toEqual({ failed: true, suggestions: {} });
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/map/ai`);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("useAiGuesses is never stale and never retried (the query's own options)", async () => {
    // A client that retries by default: retry false on the query can then only come from the hook itself.
    const retrying = new QueryClient({ defaultOptions: { queries: { retry: 3, retryDelay: 0 } } });
    fetchMock.mockResolvedValue(jsonResponse(200, AI_OUT));
    const { result } = renderHook(() => useAiGuesses(DRAFT, true), { wrapper: wrapperFor(retrying) });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const options = retrying.getQueryCache().find({ queryKey: ["staff-import", DRAFT, "ai"] })?.options as
      | { retry?: unknown; staleTime?: unknown }
      | undefined;
    expect(options?.retry).toBe(false);
    expect(options?.staleTime).toBe(Infinity);
    // The client's staleTime is 0: only the hook's Infinity keeps this answer fresh.
    expect(result.current.isStale).toBe(false);
    retrying.clear();
  });

  it("a failed fetch is data: failed true, one fetch, nothing thrown", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const { result } = renderHook(() => useAiGuesses(DRAFT, true), { wrapper: wrapperFor(client) });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.isError).toBe(false);
    expect(result.current.data).toEqual({ failed: true, suggestions: {} });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("a successful save does not invalidate or fetch the AI guesses", async () => {
    answerByPath();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => ({ ai: useAiGuesses(DRAFT, true), save: useSaveMap(DRAFT) }), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(result.current.ai.isSuccess).toBe(true));

    await act(async () => {
      await result.current.save.mutateAsync(MAP_BODY);
    });

    expect(aiFetches()).toBe(1);
    const filters = invalidate.mock.calls.map((call) => call[0] as InvalidateFilter);
    expect(filters.length).toBeGreaterThan(0);
    for (const filter of filters) {
      expect(filter.predicate?.({ queryKey: ["staff-import", DRAFT, "ai"] })).toBe(false);
      expect(filter.predicate?.({ queryKey: ["staff-import", DRAFT, "map"] })).toBe(true);
    }
  });

  it("a reread marks the AI guesses stale without fetching them while mounted, and the next mount fetches them", async () => {
    answerByPath();
    const { result } = renderHook(() => ({ ai: useAiGuesses(DRAFT, true), reread: useRereadMap(DRAFT) }), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(result.current.ai.isSuccess).toBe(true));

    await act(async () => {
      await result.current.reread.mutateAsync({ sheet: "Лист1", header_rows: 1 });
    });

    expect(aiFetches()).toBe(1);
    expect(client.getQueryState(["staff-import", DRAFT, "ai"])?.isInvalidated).toBe(true);

    // The map step mounting again reads the guesses afresh.
    renderHook(() => useAiGuesses(DRAFT, true), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(aiFetches()).toBe(2));
  });

  it("download helpers use the Content-Disposition name", async () => {
    URL.createObjectURL = vi.fn(() => "blob:staff");
    URL.revokeObjectURL = vi.fn();
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    const rejectedName = "Алдаатай мөрүүд.xlsx";
    fetchMock
      .mockResolvedValueOnce(
        new Response("rejected", {
          status: 200,
          headers: {
            "Content-Disposition": `attachment; filename="rejected-rows.xlsx"; filename*=UTF-8''${encodeURIComponent(rejectedName)}`,
          },
        }),
      )
      .mockResolvedValueOnce(new Response("template", { status: 200, headers: {} }));

    await downloadRejected(DRAFT);
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/rejected`);
    expect(names).toEqual([rejectedName]);

    // No Content-Disposition: the template falls back to its own file name.
    await downloadTemplate();
    expect(urlOf(1).pathname).toBe("/api/v1/staff-import/template");
    expect(names).toEqual([rejectedName, "ajiltan-zagvar.xlsx"]);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(2);
  });

  it("a run refusal is data (ok false) not a thrown error", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: false, code: "confirm", detail: "Тоо буруу байна." }));
    const { result } = renderHook(() => useRunImport(DRAFT), { wrapper: wrapperFor(client) });

    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync({ confirm_count: "3" });
    });

    expect(out).toEqual({ ok: false, code: "confirm", detail: "Тоо буруу байна." });
    expect(result.current.isError).toBe(false);
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/run`);
    expect(JSON.parse(await request.text())).toEqual({ confirm_count: "3" });
  });

  it("useImportMap reads the map route of the draft", async () => {
    fetchMock.mockResolvedValue(jsonResponse(409, { code: "wrong_step", step: "result" }));
    const { result } = renderHook(() => useImportMap(DRAFT), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(urlOf(0).pathname).toBe(`/api/v1/staff-import/${DRAFT}/map`);
    expect(wrongStepOf(result.current.error)).toBe("result");
  });
});
