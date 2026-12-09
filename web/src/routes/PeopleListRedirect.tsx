import { Navigate, useLocation } from "react-router";

// The people list (/employees/) is the staff-list report. The old address kept three filters, and this route keeps the
// same mapping as app/employees/views.py employee_list: a department id (digits only), a state of upcoming or left,
// and group=1 becoming group=department. Anything else in the query string is dropped.
export function peopleListTarget(search: string): string {
  const params = new URLSearchParams(search);
  const out = new URLSearchParams();
  const department = params.get("department") ?? "";
  if (/^\d+$/.test(department)) out.set("department", department);
  const state = params.get("state") ?? "";
  if (state === "upcoming" || state === "left") out.set("state", state);
  if (params.get("group") === "1") out.set("group", "department");
  const query = out.toString();
  return query ? `/reports/staff-list/?${query}` : "/reports/staff-list/";
}

export function PeopleListRedirect() {
  const { search } = useLocation();
  return <Navigate to={peopleListTarget(search)} replace />;
}
