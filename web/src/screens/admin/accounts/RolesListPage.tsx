import { useEffect, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { useRoleList, type RoleRowOut } from "../../../api/adminAccounts";
import { AppLink } from "../../../lib/AppLink";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";

// The role list at /admin-app/roles/: every permission group, with its counts. A row opens the role's page
// (/admin-app/roles/:id/). The columns are fixed here, since the role list answer has no columns of its own. The
// layout follows AdminListPage.tsx (UI_RULES.md section 4e).
const PAGE_TITLE = "Эрхийн бүлгүүд · MACS Human Capital";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const EMPTY = "Бичлэг олдсонгүй.";
const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const ROW_OPEN_CLASS =
  "cursor-pointer select-none border-t border-slate-100 hover:bg-violet-50 focus-visible:bg-violet-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-violet-500";
const BUILTIN_TAG_CLASS = "ml-2 rounded-full bg-violet-100 px-2 py-0.5 text-xs text-violet-800";

export function RolesListPage() {
  const navigate = useNavigate();
  const query = useRoleList();
  const view = query.data;

  // The page's title, as the other pages set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE;
    return () => {
      document.title = previous;
    };
  }, []);

  // A user without the right is refused on the first request, and a missing list is not found (as AdminListPage).
  if (query.isError && view === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <AppLink to="/admin-app/" className="text-sm text-violet-700 hover:underline">
          ← Админ хэсэг
        </AppLink>
        <h1 className="mr-auto text-xl font-semibold">Эрхийн бүлгүүд</h1>
        {view?.can_add ? (
          <AppLink to="/admin-app/roles/new/" className={BUTTON_CLASS}>
            Нэмэх
          </AppLink>
        ) : null}
      </div>

      {query.isError ? (
        <p role="alert" className="mt-4 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}

      {view !== undefined && (
        // The table scrolls inside its own box; the page itself never scrolls sideways (phone width 375 px).
        <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-surface">
          <table className="w-full text-sm">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="px-4 py-2 font-normal">Нэр</th>
                <th className="px-4 py-2 font-normal">Эрх</th>
                <th className="px-4 py-2 font-normal">Хэрэглэгч</th>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((row) => (
                <RoleRow key={row.id} row={row} onOpen={() => navigate(`/admin-app/roles/${row.id}/`)} />
              ))}
              {view.rows.length === 0 ? (
                <tr>
                  <td colSpan={3} className="py-6 text-center text-slate-500">
                    {EMPTY}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// One role row. The whole row is the click target and the tab stop; Enter or Space opens it, and keys from an inner
// control are not the row's (the same rule as AdminListPage).
function RoleRow({ row, onOpen }: { row: RoleRowOut; onOpen: () => void }) {
  return (
    <tr
      tabIndex={0}
      className={ROW_OPEN_CLASS}
      onClick={onOpen}
      onKeyDown={(event: KeyboardEvent<HTMLTableRowElement>) => {
        if (event.target !== event.currentTarget) return;
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        onOpen();
      }}
    >
      <td className="px-4 py-2">
        <div>
          {row.label}
          {row.builtin ? <span className={BUILTIN_TAG_CLASS}>Үндсэн</span> : null}
        </div>
        <div className="text-xs text-slate-500">{row.name}</div>
      </td>
      <td className="px-4 py-2">{row.permission_count}</td>
      <td className="px-4 py-2">{row.user_count}</td>
    </tr>
  );
}
