// The harness is imported first: it stubs fetch before ./client (and so ./adminAccounts) load.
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
  accountKeys,
  useDeleteRole,
  useDeleteUser,
  useResetPassword,
  useRoleForm,
  useRoleList,
  useSaveRole,
  useSaveUser,
  useUserForm,
  useUserList,
  type RoleFormOut,
  type RoleListOut,
  type UserFormOut,
  type UserListOut,
  type UserSaveOut,
} from "./adminAccounts";
import { adminKeys } from "./adminPanel";

const USERS: UserListOut = {
  rows: [{ id: 7, is_active: true, last_login: "", name: "Бат", roles: ["HR"], username: "bat" }],
  q: "",
  page: 1,
  pages: 1,
  total: 1,
  can_add: true,
};

const ROLES: RoleListOut = {
  rows: [
    { id: 3, builtin: true, label: "HR", name: "HR", permission_count: 4, user_count: 2 },
  ],
  can_add: true,
};

const USER_FORM: UserFormOut = {
  branches: [],
  can_change: true,
  can_delete: true,
  can_set_superuser: false,
  cards: [{ label: "Ажилтан", items: [{ id: 1, label: "Харах", help: "" }] }],
  date_joined: "",
  departments: [],
  email: "",
  first_name: "Бат",
  flags_locked: false,
  flags_note: "",
  group_ids: [],
  id: 7,
  is_active: true,
  is_new: false,
  is_staff: true,
  is_superuser: false,
  last_login: "",
  last_name: "",
  permission_ids: [1],
  roles: [{ id: 3, label: "HR", name: "HR", permission_ids: [1, 2] }],
  scope: { branch_ids: [], department_ids: [], include_sub_departments: false, limited: false, own_team: false },
  title: "",
  username: "bat",
};

const ROLE_FORM: RoleFormOut = {
  builtin: true,
  can_change: true,
  can_delete: false,
  cards: [],
  id: 3,
  is_new: false,
  label: "HR",
  name: "HR",
  permission_ids: [1, 2],
  user_count: 2,
};

const SAVE_OK: UserSaveOut = {
  ok: true,
  id: 9,
  form_errors: [],
  field_errors: {},
  temp_password: "Tp-9X2kQ7",
};

// The JSON body of the request sent at call `index` of fetchMock.
async function bodyOf(index: number): Promise<unknown> {
  return JSON.parse(await (fetchMock.mock.calls[index][0] as Request).text());
}

describe("admin accounts API", () => {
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

  it("accountKeys keep the user and role lists and forms apart, and the forms carry their pk", () => {
    expect(accountKeys.userList("", 1)).toEqual(["accounts", "users", "list", "", 1]);
    expect(accountKeys.roleList()).toEqual(["accounts", "roles", "list"]);
    expect(accountKeys.userForm(undefined)).toEqual(["accounts", "users", "form", "add"]);
    expect(accountKeys.userForm(7)).toEqual(["accounts", "users", "form", 7]);
    expect(accountKeys.roleForm(3)).toEqual(["accounts", "roles", "form", 3]);
  });

  it("useUserList sends the search text and page to /api/v1/admin-users", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, USERS));
    const { result } = renderHook(() => useUserList("", 1), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users");
    expect(urlOf(0).searchParams.get("q")).toBe("");
    expect(urlOf(0).searchParams.get("page")).toBe("1");
  });

  it("useUserForm gets the add form with no pk, and the edit form with pk 7", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(200, USER_FORM));
    const add = renderHook(() => useUserForm(undefined), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(add.result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users/form");
    expect(urlOf(0).searchParams.has("pk")).toBe(false);

    const edit = renderHook(() => useUserForm(7), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(edit.result.current.isSuccess).toBe(true));
    expect(urlOf(1).pathname).toBe("/api/v1/admin-users/form");
    expect(urlOf(1).searchParams.get("pk")).toBe("7");
  });

  it("useUserForm and useRoleForm are kept only while shown (gcTime 0 on their cached queries)", async () => {
    fetchMock.mockImplementation(async (input: Request) =>
      new URL(input.url).pathname === "/api/v1/admin-roles/form" ? jsonResponse(200, ROLE_FORM) : jsonResponse(200, USER_FORM),
    );
    const user = renderHook(() => useUserForm(7), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(user.result.current.isSuccess).toBe(true));
    expect(client.getQueryCache().find({ queryKey: accountKeys.userForm(7) })?.options.gcTime).toBe(0);

    const role = renderHook(() => useRoleForm(3), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(role.result.current.isSuccess).toBe(true));
    expect(client.getQueryCache().find({ queryKey: accountKeys.roleForm(3) })?.options.gcTime).toBe(0);
  });

  it("useRoleList gets /api/v1/admin-roles and useRoleForm gets /api/v1/admin-roles/form", async () => {
    fetchMock.mockImplementation(async (input: Request) =>
      new URL(input.url).pathname === "/api/v1/admin-roles" ? jsonResponse(200, ROLES) : jsonResponse(200, ROLE_FORM),
    );
    const list = renderHook(() => useRoleList(), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(list.result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-roles");

    const form = renderHook(() => useRoleForm(undefined), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(form.result.current.isSuccess).toBe(true));
    expect(urlOf(1).pathname).toBe("/api/v1/admin-roles/form");
    expect(urlOf(1).searchParams.has("pk")).toBe(false);
  });

  it("useSaveUser adds with a POST to /api/v1/admin-users, sends the body, and invalidates the lists and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, SAVE_OK));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveUser(undefined), { wrapper: wrapperFor(client) });
    const values = {
      username: "suren",
      email: "",
      first_name: "Сурэн",
      last_name: "",
      is_active: true,
      is_staff: false,
      is_superuser: false,
      group_ids: [],
      permission_ids: [],
      scope: { branch_ids: [], department_ids: [], include_sub_departments: false, limited: false, own_team: false },
    };
    let saved: UserSaveOut | undefined;
    await act(async () => {
      saved = await result.current.mutateAsync(values as never);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual(values);
    expect(saved?.temp_password).toBe("Tp-9X2kQ7");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: ["accounts", "users", "list"] });
    expect(keys).toContainEqual({ queryKey: ["accounts", "roles", "list"] });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });

  it("useSaveUser never writes the temporary password into the query cache", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, SAVE_OK));
    const { result } = renderHook(() => useSaveUser(undefined), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ username: "suren" } as never);
    });
    const cached = JSON.stringify(client.getQueryCache().getAll().map((query) => query.state.data));
    expect(cached).not.toContain("Tp-9X2kQ7");
  });

  it("useSaveUser edits with a POST to /api/v1/admin-users/{pk}", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ...SAVE_OK, temp_password: null }));
    const { result } = renderHook(() => useSaveUser(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ username: "bat" } as never);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users/7");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
  });

  it("useSaveUser refreshes nothing when the write is refused (ok false)", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, id: null, form_errors: [], field_errors: { username: ["Давхцсан"] }, temp_password: null }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveUser(undefined), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ username: "bat" } as never);
    });
    expect(spy).not.toHaveBeenCalled();
  });

  it("useResetPassword posts to /api/v1/admin-users/{pk}/password and returns the temporary password", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, temp_password: "Tp-1", username: "bat" }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useResetPassword(7), { wrapper: wrapperFor(client) });
    let reset: { temp_password: string } | undefined;
    await act(async () => {
      reset = await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users/7/password");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(reset?.temp_password).toBe("Tp-1");
    // The hook promises what invalidateAccounts does on ok true: both lists and the admin home.
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: ["accounts", "users", "list"] });
    expect(keys).toContainEqual({ queryKey: ["accounts", "roles", "list"] });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
    const cached = JSON.stringify(client.getQueryCache().getAll().map((query) => query.state.data));
    expect(cached).not.toContain("Tp-1");
  });

  it("useDeleteUser posts to /api/v1/admin-users/{pk}/delete and refreshes the lists and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteUser(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-users/7/delete");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: ["accounts", "users", "list"] });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });

  it("useSaveRole adds with a POST to /api/v1/admin-roles and edits with /api/v1/admin-roles/{pk}", async () => {
    fetchMock.mockImplementation(async () => jsonResponse(200, { ok: true, id: 4, form_errors: [], field_errors: {} }));
    const add = renderHook(() => useSaveRole(undefined), { wrapper: wrapperFor(client) });
    await act(async () => {
      await add.result.current.mutateAsync({ name: "Шинэ", permission_ids: [1] });
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-roles");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual({ name: "Шинэ", permission_ids: [1] });

    const edit = renderHook(() => useSaveRole(3), { wrapper: wrapperFor(client) });
    await act(async () => {
      await edit.result.current.mutateAsync({ name: "HR", permission_ids: [2] });
    });
    expect(urlOf(1).pathname).toBe("/api/v1/admin-roles/3");
  });

  it("useSaveRole refreshes the role and user lists and home only on ok true", async () => {
    fetchMock.mockImplementation(async () =>
      jsonResponse(200, { ok: false, id: null, form_errors: ["Бүртгэлтэй"], field_errors: {} }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveRole(undefined), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ name: "HR", permission_ids: [] });
    });
    expect(spy).not.toHaveBeenCalled();

    // The success path: ok true refreshes both lists and home.
    fetchMock.mockImplementation(async () => jsonResponse(200, { ok: true, id: 4, form_errors: [], field_errors: {} }));
    await act(async () => {
      await result.current.mutateAsync({ name: "Шинэ", permission_ids: [] });
    });
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: ["accounts", "roles", "list"] });
    expect(keys).toContainEqual({ queryKey: ["accounts", "users", "list"] });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });

  it("useDeleteRole posts to /api/v1/admin-roles/{pk}/delete and refreshes the role lists and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useDeleteRole(4), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-roles/4/delete");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: ["accounts", "roles", "list"] });
    expect(keys).toContainEqual({ queryKey: ["accounts", "users", "list"] });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });
});
