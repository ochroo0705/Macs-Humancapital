// The values of the admin user form and the pure rules on them: how a server answer becomes the form's values, when two
// sets of values are the same (the unsaved question), and which boxes each tab holds. No React here.
import type { UserFormOut } from "../../../api/adminAccounts";
import type { ScopeData } from "./ScopeBlock";

export type Errors = Record<string, string[]>;
export type TabKey = "info" | "rights";

// The error keys of each tab, in the order of the form: the first error decides the tab the page jumps to.
export const INFO_KEYS = ["username", "first_name", "last_name", "email", "scope"];
export const RIGHTS_KEYS = ["is_active", "is_staff", "is_superuser", "group_ids", "permission_ids"];

// The values a user form holds. `direct` is the ticked direct permission ids (the picker's ticks).
export interface UserValues {
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  is_active: boolean;
  is_staff: boolean;
  is_superuser: boolean;
  group_ids: number[];
  direct: number[];
  scope: ScopeData;
}

export const EMPTY_VALUES: UserValues = {
  username: "",
  first_name: "",
  last_name: "",
  email: "",
  is_active: false,
  is_staff: false,
  is_superuser: false,
  group_ids: [],
  direct: [],
  scope: { limited: false, branch_ids: [], department_ids: [], include_sub_departments: false, own_team: false },
};

export function valuesOf(data: UserFormOut): UserValues {
  return {
    username: data.username,
    first_name: data.first_name,
    last_name: data.last_name,
    email: data.email,
    is_active: data.is_active,
    is_staff: data.is_staff,
    is_superuser: data.is_superuser,
    group_ids: data.group_ids,
    direct: data.permission_ids,
    scope: data.scope,
  };
}

export function sortedIds(ids: number[]): number[] {
  return [...ids].sort((a, b) => a - b);
}

export function sameIds(a: number[], b: number[]): boolean {
  const left = sortedIds(a);
  const right = sortedIds(b);
  return left.length === right.length && left.every((id, index) => id === right[index]);
}

function sameScope(a: ScopeData, b: ScopeData): boolean {
  return (
    a.limited === b.limited &&
    a.include_sub_departments === b.include_sub_departments &&
    a.own_team === b.own_team &&
    sameIds(a.branch_ids, b.branch_ids) &&
    sameIds(a.department_ids, b.department_ids)
  );
}

export function sameValues(a: UserValues, b: UserValues): boolean {
  return (
    a.username === b.username &&
    a.first_name === b.first_name &&
    a.last_name === b.last_name &&
    a.email === b.email &&
    a.is_active === b.is_active &&
    a.is_staff === b.is_staff &&
    a.is_superuser === b.is_superuser &&
    sameIds(a.group_ids, b.group_ids) &&
    sameIds(a.direct, b.direct) &&
    sameScope(a.scope, b.scope)
  );
}

// A copy of the errors without the given keys (the boxes the user just changed).
export function withoutKeys(errors: Errors, keys: string[]): Errors {
  if (!keys.some((key) => key in errors)) return errors;
  return Object.fromEntries(Object.entries(errors).filter(([name]) => !keys.includes(name)));
}

export function toggleId(ids: number[], id: number, on: boolean): number[] {
  const next = on ? [...ids, id] : ids.filter((x) => x !== id);
  return sortedIds([...new Set(next)]);
}
