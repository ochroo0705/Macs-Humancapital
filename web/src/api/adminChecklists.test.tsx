// The harness is imported first: it stubs fetch before ./client (and so ./adminChecklists) load.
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
import type { QueryClient } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import { adminKeys } from "./adminPanel";
import {
  checklistKeys,
  useChecklistForm,
  useChecklistList,
  useDeleteChecklist,
  useSaveChecklist,
  type TemplateFormOut,
  type TemplateListOut,
  type TemplateSaveOut,
  type TemplateValuesIn,
} from "./adminChecklists";

const LIST: TemplateListOut = {
  can_add: true,
  rows: [
    { id: 3, active: true, is_default: true, kind: "onboarding", kind_label: "Ажилд орох", name: "Үндсэн", task_count: 2 },
  ],
};

const FORM: TemplateFormOut = {
  active: true,
  can_change: true,
  can_delete: true,
  id: 3,
  is_default: true,
  kind: "onboarding",
  kinds: [{ value: "onboarding", label: "Ажилд орох" }],
  name: "Үндсэн",
  owner_choices: [{ value: "manager", label: "Удирдлага" }],
  reason_choices: { onboarding: [{ value: "1", label: "Шинэ ажилтан" }] },
  reasons: ["1"],
  tasks: [{ id: 9, due_offset_days: -2, owner: "manager", required: true, title: "Карт олгох" }],
};

const VALUES: TemplateValuesIn = {
  active: true,
  is_default: true,
  kind: "onboarding",
  name: "Үндсэн",
  reasons: ["1"],
  tasks: [{ id: 9, due_offset_days: -2, owner: "manager", required: true, title: "Карт олгох" }],
};

const OK: TemplateSaveOut = { ok: true, id: 3, form_errors: [], field_errors: {} };

// The JSON body of the request sent at call `index` of fetchMock.
async function bodyOf(index: number): Promise<unknown> {
  return JSON.parse(await (fetchMock.mock.calls[index][0] as Request).text());
}

describe("admin checklists API", () => {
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

  it("checklistKeys prefix every key with admin and checklists, and a form key carries its pk or add", () => {
    expect(checklistKeys.list("onboarding", "1")).toEqual(["admin", "checklists", "list", "onboarding", "1"]);
    expect(checklistKeys.form(null)).toEqual(["admin", "checklists", "form", "add"]);
    expect(checklistKeys.form(3)).toEqual(["admin", "checklists", "form", 3]);
  });

  it("useChecklistList gets /api/v1/admin-checklists with kind and active as query text", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, LIST));
    const { result } = renderHook(() => useChecklistList("onboarding", "1"), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-checklists");
    expect(urlOf(0).searchParams.get("kind")).toBe("onboarding");
    expect(urlOf(0).searchParams.get("active")).toBe("1");
  });

  it("useChecklistForm gets the add form with no pk, and the edit form with the pk", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(200, FORM));
    const add = renderHook(() => useChecklistForm(null), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(add.result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-checklists/form");
    expect(urlOf(0).searchParams.has("pk")).toBe(false);

    const edit = renderHook(() => useChecklistForm(3), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(edit.result.current.isSuccess).toBe(true));
    expect(urlOf(1).searchParams.get("pk")).toBe("3");
  });

  it("useChecklistForm rethrows a 403 with its status for the house forbidden page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: ["Хандах эрх байхгүй."] }));
    const { result } = renderHook(() => useChecklistForm(3), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status: number }).status).toBe(403);
  });

  it("useChecklistForm rethrows a 404 with its status for the house not-found page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(404, { code: "not_found", form_errors: ["Хуудас олдсонгүй"] }));
    const { result } = renderHook(() => useChecklistForm(99), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status: number }).status).toBe(404);
  });

  it("useSaveChecklist adds with one JSON POST to /api/v1/admin-checklists and refreshes the list and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveChecklist(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ pk: null, values: VALUES });
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(urlOf(0).pathname).toBe("/api/v1/admin-checklists");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual(VALUES);
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "checklists", "list"] });
  });

  it("useSaveChecklist edits with a POST to /api/v1/admin-checklists/{pk}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const { result } = renderHook(() => useSaveChecklist(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ pk: 3, values: VALUES });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-checklists/3");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
  });

  it("useSaveChecklist returns a refusal (ok false) and refreshes nothing", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, id: null, form_errors: [], field_errors: { "tasks.0.owner": ["Эзэн заавал"] } }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveChecklist(), { wrapper: wrapperFor(client) });
    let saved: TemplateSaveOut | undefined;
    await act(async () => {
      saved = await result.current.mutateAsync({ pk: null, values: VALUES });
    });
    expect(saved?.ok).toBe(false);
    expect(saved?.field_errors["tasks.0.owner"]).toEqual(["Эзэн заавал"]);
    expect(spy).not.toHaveBeenCalled();
  });

  it("useDeleteChecklist posts to /api/v1/admin-checklists/{pk}/delete and refreshes the list and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteChecklist(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync(3);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-checklists/3/delete");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "checklists", "list"] });
  });

  it("a save refused for lack of rights (403) rejects with the status and refreshes nothing", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveChecklist(), { wrapper: wrapperFor(client) });
    const caught = await rejectionOf(() => result.current.mutateAsync({ pk: 3, values: VALUES }));
    expect((caught as { status: number }).status).toBe(403);
    expect(spy).not.toHaveBeenCalled();
  });
});
