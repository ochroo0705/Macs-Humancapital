import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { adminKeys } from "./adminPanel";
import { retryMe } from "./me";
import { postWithCsrfRetry, unwrapQuery } from "./mutate";
import type { components } from "./schema";

export type UserFormOut = components["schemas"]["UserFormOut"];
export type UserListOut = components["schemas"]["UserListOut"];
export type UserRowOut = components["schemas"]["UserRowOut"];
export type UserIn = components["schemas"]["UserInIn"];
export type UserSaveOut = components["schemas"]["UserSaveOut"];
export type PasswordResetOut = components["schemas"]["PasswordResetOut"];
export type RoleFormOut = components["schemas"]["RoleFormOut"];
export type RoleListOut = components["schemas"]["RoleListOut"];
export type RoleRowOut = components["schemas"]["RoleRowOut"];
export type RoleSaveIn = components["schemas"]["RoleSaveIn"];
export type RoleSaveOut = components["schemas"]["RoleSaveOut"];
export type PermCardOut = components["schemas"]["PermCardOut"];
// A role as a choice on the user form (a group the user may be put in), with the permissions it gives.
export type RoleOption = components["schemas"]["UserRoleOptionOut"];

// Query keys. The lists and forms of users and roles share the "accounts" prefix. A form's key carries its pk
// ("add" for the add form). A write refreshes the two lists (see invalidateAccounts).
export const accountKeys = {
  userList: (q: string, page: number) => ["accounts", "users", "list", q, page] as const,
  userForm: (pk: number | undefined) => ["accounts", "users", "form", pk === undefined ? "add" : pk] as const,
  roleList: () => ["accounts", "roles", "list"] as const,
  roleForm: (pk: number | undefined) => ["accounts", "roles", "form", pk === undefined ? "add" : pk] as const,
};

// Refreshes what a user or role write can change: both lists (a role's user count and a user's role names show in
// both) and the admin home (its counts and recent actions).
export function invalidateAccounts(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ["accounts", "users", "list"] }),
    queryClient.invalidateQueries({ queryKey: ["accounts", "roles", "list"] }),
    queryClient.invalidateQueries({ queryKey: adminKeys.home() }),
  ]);
}

// One page of users. The search text is sent as typed, the server trims it; `page` starts at 1.
export function useUserList(q: string, page: number) {
  return useQuery({
    queryKey: accountKeys.userList(q, page),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-users", { params: { query: { q, page } } });
      return unwrapQuery<UserListOut>(result, "admin request failed");
    },
  });
}

// The user form: the add form with pk undefined, the edit form of user `pk`. Kept only while it is shown (gcTime 0).
export function useUserForm(pk: number | undefined) {
  return useQuery({
    queryKey: accountKeys.userForm(pk),
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-users/form", {
        params: { query: pk === undefined ? {} : { pk } },
      });
      return unwrapQuery<UserFormOut>(result, "admin request failed");
    },
  });
}

// All roles, for the role list.
export function useRoleList() {
  return useQuery({
    queryKey: accountKeys.roleList(),
    retry: retryMe,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-roles");
      return unwrapQuery<RoleListOut>(result, "admin request failed");
    },
  });
}

// The role form: the add form with pk undefined, the edit form of role `pk`. Kept only while it is shown (gcTime 0).
export function useRoleForm(pk: number | undefined) {
  return useQuery({
    queryKey: accountKeys.roleForm(pk),
    retry: retryMe,
    gcTime: 0,
    refetchOnWindowFocus: false,
    queryFn: async () => {
      const result = await api.GET("/api/v1/admin-roles/form", {
        params: { query: pk === undefined ? {} : { pk } },
      });
      return unwrapQuery<RoleFormOut>(result, "admin request failed");
    },
  });
}

// Adds a user (pk undefined) or changes user `pk`. The answer may carry a temporary password (add only): it is the
// mutation's own result, shown once, and is never written to the query cache (gcTime 0, no setQueryData).
// A refusal answers 200 with ok false and writes nothing, so nothing is refreshed then.
export function useSaveUser(pk: number | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (values: UserIn) =>
      postWithCsrfRetry<UserSaveOut>(queryClient, () =>
        pk === undefined
          ? api.POST("/api/v1/admin-users", { body: values })
          : api.POST("/api/v1/admin-users/{pk}", { params: { path: { pk } }, body: values }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAccounts(queryClient);
    },
  });
}

// Gives user `pk` a new temporary password. The password is the mutation's own result only (gcTime 0, never cached).
export function useResetPassword(pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: () =>
      postWithCsrfRetry<PasswordResetOut>(queryClient, () =>
        api.POST("/api/v1/admin-users/{pk}/password", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAccounts(queryClient);
    },
  });
}

// Deletes user `pk`. Answers ok true when the user is gone.
export function useDeleteUser(pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postWithCsrfRetry<components["schemas"]["UserOkOut"]>(queryClient, () =>
        api.POST("/api/v1/admin-users/{pk}/delete", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAccounts(queryClient);
    },
  });
}

// Adds a role (pk undefined) or changes role `pk`. A refusal answers 200 with ok false and writes nothing.
export function useSaveRole(pk: number | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (values: RoleSaveIn) =>
      postWithCsrfRetry<RoleSaveOut>(queryClient, () =>
        pk === undefined
          ? api.POST("/api/v1/admin-roles", { body: values })
          : api.POST("/api/v1/admin-roles/{pk}", { params: { path: { pk } }, body: values }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAccounts(queryClient);
    },
  });
}

// Deletes role `pk`. Answers ok true when the role is gone.
export function useDeleteRole(pk: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      postWithCsrfRetry<components["schemas"]["RoleOkOut"]>(queryClient, () =>
        api.POST("/api/v1/admin-roles/{pk}/delete", { params: { path: { pk } } }),
      ),
    onSuccess: (result) => {
      if (result.ok) return invalidateAccounts(queryClient);
    },
  });
}
