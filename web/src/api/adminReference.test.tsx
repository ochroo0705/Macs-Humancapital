// The harness is imported first: it stubs fetch before ./client (and so ./adminReference) load.
import {
  fetchMock,
  invalidatedKeys,
  jsonResponse,
  newClient,
  resetFetch,
  resetObservers,
  urlOf,
  wrapperFor,
} from "./testSupport";
import type { QueryClient } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import { adminKeys } from "./adminPanel";
import {
  referenceKeys,
  useDeleteReference,
  useReferenceList,
  useSaveReference,
  type RefListOut,
  type RefSaveOut,
} from "./adminReference";

const LIST: RefListOut = {
  can_add: true,
  can_change: true,
  can_delete: true,
  rows: [{ id: 5, active: true, name: "Санхүү", used: false }],
};

const OK: RefSaveOut = { ok: true, id: 5, form_errors: [], field_errors: {} };

describe("admin reference API", () => {
  let client: QueryClient;

  beforeEach(() => {
    resetFetch();
    setCsrf("");
    client = newClient();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    resetObservers();
  });

  it("referenceKeys prefix every key with admin and reference, and carry the kind, search and active", () => {
    expect(referenceKeys.list("departments", "са", "1")).toEqual([
      "admin",
      "reference",
      "list",
      "departments",
      "са",
      "1",
    ]);
  });

  it("useReferenceList gets /api/v1/admin-reference/{kind} with q and active as query text", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, LIST));
    const { result } = renderHook(() => useReferenceList("departments", "са", "0"), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-reference/departments");
    expect(urlOf(0).searchParams.get("q")).toBe("са");
    expect(urlOf(0).searchParams.get("active")).toBe("0");
  });

  it("useReferenceList keeps the previous list on screen while a new search loads", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, LIST));
    const { result, rerender } = renderHook(({ q }) => useReferenceList("departments", q, ""), {
      wrapper: wrapperFor(client),
      initialProps: { q: "" },
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    fetchMock.mockReturnValueOnce(new Promise(() => {}));
    rerender({ q: "са" });
    await waitFor(() => expect(urlOf(1).searchParams.get("q")).toBe("са"));
    expect(result.current.data).toEqual(LIST);
    expect(result.current.isPlaceholderData).toBe(true);
  });

  it("useReferenceList rethrows a 403 with its status", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    const { result } = renderHook(() => useReferenceList("positions", "", ""), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status: number }).status).toBe(403);
  });

  it("useSaveReference adds with one JSON POST to /api/v1/admin-reference/{kind} and refreshes the list and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveReference(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ kind: "departments", pk: null, values: { name: "Санхүү", active: true } });
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(urlOf(0).pathname).toBe("/api/v1/admin-reference/departments");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(JSON.parse(await (fetchMock.mock.calls[0][0] as Request).text())).toEqual({ name: "Санхүү", active: true });
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "reference", "list"] });
  });

  it("useSaveReference edits with a POST to /api/v1/admin-reference/{kind}/{pk}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const { result } = renderHook(() => useSaveReference(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ kind: "positions", pk: 5, values: { name: "Нярав", active: false } });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-reference/positions/5");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
  });

  it("useSaveReference returns a refusal (ok false) and refreshes nothing", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, id: null, form_errors: [], field_errors: { name: ["Нэр хоосон"] } }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveReference(), { wrapper: wrapperFor(client) });
    let saved: RefSaveOut | undefined;
    await act(async () => {
      saved = await result.current.mutateAsync({ kind: "departments", pk: null, values: { name: "", active: true } });
    });
    expect(saved?.ok).toBe(false);
    expect(spy).not.toHaveBeenCalled();
  });

  it("useDeleteReference posts to /api/v1/admin-reference/{kind}/{pk}/delete and refreshes when ok", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, form_errors: [] }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteReference(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ kind: "departments", pk: 5 });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-reference/departments/5/delete");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "reference", "list"] });
  });

  it("a delete refused as in use answers ok false, is returned not thrown, and refreshes nothing", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: false, form_errors: ["Энэ утга ашиглагдаж байна."] }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteReference(), { wrapper: wrapperFor(client) });
    let outcome: { ok: boolean; form_errors: string[] } | undefined;
    await act(async () => {
      outcome = await result.current.mutateAsync({ kind: "departments", pk: 5 });
    });
    expect(outcome?.ok).toBe(false);
    expect(outcome?.form_errors).toEqual(["Энэ утга ашиглагдаж байна."]);
    expect(spy).not.toHaveBeenCalled();
  });
});
