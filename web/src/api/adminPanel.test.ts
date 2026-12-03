// The harness is imported first: it stubs fetch before ./client (and so ./adminPanel) load.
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
import {
  adminKeys,
  useAdminForm,
  useAdminHome,
  useAdminList,
  useDeleteAdmin,
  useSaveAdmin,
  type AdminFormOut,
  type AdminHomeOut,
  type AdminListOut,
  type AdminSaveOut,
} from "./adminPanel";

const HOME: AdminHomeOut = { groups: [], recent: [] };

const LIST: AdminListOut = {
  slug: "recruitment-settings",
  label: "Тохиргоо",
  columns: [{ name: "name", label: "Нэр", kind: "text" }],
  rows: [{ id: 1, cells: ["Хаан"] }],
  q: "",
  page: 1,
  pages: 1,
  total: 1,
  searchable: false,
  can_add: false,
  can_change: true,
};

const FORM: AdminFormOut = {
  id: null,
  is_new: true,
  title: "Тохиргоо: нэмэх",
  fields: [
    {
      name: "name",
      label: "Нэр",
      kind: "text",
      help: "",
      required: true,
      readonly: false,
      value: "",
      choices: [],
    },
  ],
  can_change: true,
  can_delete: false,
};

const OK: AdminSaveOut = { ok: true, id: 1, form_errors: [], field_errors: {} };

// The JSON body of the request sent at call `index` of fetchMock.
async function bodyOf(index: number): Promise<unknown> {
  return JSON.parse(await (fetchMock.mock.calls[index][0] as Request).text());
}

describe("admin panel API", () => {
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

  it("adminKeys prefix every key with admin, and the list and form keys with their slug", () => {
    expect(adminKeys.home()).toEqual(["admin", "home"]);
    expect(adminKeys.list("recruitment-settings", "", 1)).toEqual([
      "admin",
      "list",
      "recruitment-settings",
      "",
      1,
    ]);
    expect(adminKeys.form("recruitment-settings", undefined)).toEqual([
      "admin",
      "form",
      "recruitment-settings",
      "add",
    ]);
    expect(adminKeys.form("recruitment-settings", 7)[3]).toBe(7);
  });

  it("useAdminHome gets /api/v1/admin-panel", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, HOME));
    const { result } = renderHook(() => useAdminHome(), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel");
  });

  it("useAdminList sends the search text and the page as q and page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, LIST));
    const { result } = renderHook(() => useAdminList("recruitment-settings", "", 1), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel/recruitment-settings");
    expect(urlOf(0).searchParams.get("q")).toBe("");
    expect(urlOf(0).searchParams.get("page")).toBe("1");
  });

  it("useAdminForm gets the add form with no pk, and the edit form with the pk", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(200, FORM));
    const add = renderHook(() => useAdminForm("recruitment-settings", undefined), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(add.result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel/recruitment-settings/form");
    expect(urlOf(0).searchParams.has("pk")).toBe(false);

    const edit = renderHook(() => useAdminForm("recruitment-settings", 3), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(edit.result.current.isSuccess).toBe(true));
    expect(urlOf(1).pathname).toBe("/api/v1/admin-panel/recruitment-settings/form");
    expect(urlOf(1).searchParams.get("pk")).toBe("3");
  });

  it("useSaveAdmin adds with a POST to /api/v1/admin-panel/{slug} and refreshes home and the list keys", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveAdmin("recruitment-settings", undefined), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current.mutateAsync({ name: "Хаан" });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel/recruitment-settings");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual({ values: { name: "Хаан" } });
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "list", "recruitment-settings"] });
  });

  it("useSaveAdmin edits with a POST to /api/v1/admin-panel/{slug}/{pk}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK));
    const { result } = renderHook(() => useSaveAdmin("recruitment-settings", 4), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current.mutateAsync({ name: "Бат" });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel/recruitment-settings/4");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
  });

  it("useSaveAdmin refreshes nothing when the write is refused (ok false)", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, id: null, form_errors: ["Бүртгэлтэй"], field_errors: { name: ["Хоосон"] } }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveAdmin("recruitment-settings", undefined), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current.mutateAsync({ name: "" });
    });
    expect(spy).not.toHaveBeenCalled();
  });

  it("useDeleteAdmin posts to /api/v1/admin-panel/{slug}/{pk}/delete and refreshes home and the list keys", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteAdmin("recruitment-settings", 4), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-panel/recruitment-settings/4/delete");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    expect(keys).toContainEqual({ queryKey: ["admin", "list", "recruitment-settings"] });
  });
});
