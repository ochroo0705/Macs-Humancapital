import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useUserList, type UserListOut, type UserRowOut } from "../../../api/adminAccounts";
import { AppLink } from "../../../lib/AppLink";
import { formatDateTime } from "../../../lib/formatDate";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";
import { useDebouncedField } from "../../logs/useDebouncedField";
import { pageParams } from "../adminLogic";

// The user list at /admin-app/users/: one page of users, with search, a pager and the add link. A row opens the user's
// page (/admin-app/users/:id/). The search and the page live in the address (`?q=`, `?page=`). The layout follows
// AdminListPage.tsx (UI_RULES.md section 4e).
const PAGE_TITLE = "Хэрэглэгчид · MACS Human Capital";
const SEARCH_DELAY_MS = 250;
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const EMPTY = "Бичлэг олдсонгүй.";
const NO_VALUE = "—";
const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const PAGER_BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm hover:bg-violet-50 disabled:opacity-40 disabled:hover:bg-transparent";
const ROW_OPEN_CLASS =
  "cursor-pointer select-none border-t border-slate-100 hover:bg-violet-50 focus-visible:bg-violet-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-violet-500";
const INACTIVE_CLASS = "text-slate-400";
const ROLE_CHIP_CLASS = "inline-flex rounded-full bg-violet-100 px-2 py-0.5 text-xs text-violet-800";

export function UsersListPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useSearchParams();
  const { q, page } = pageParams(search);
  const query = useUserList(q, page);

  // The answer of the last settled list stays on screen while a new search or page loads, so the table does not
  // flash away (as AdminListPage). A failed new request drops it: only the alert shows.
  const [good, setGood] = useState<UserListOut | null>(null);
  if (query.data && good !== query.data) setGood(query.data);
  const view = query.data ?? (query.isError ? undefined : (good ?? undefined));

  // The search box shows what was typed and sends it SEARCH_DELAY_MS after the last keystroke, or at once on Enter.
  // A new search goes back to page 1, so the page never stays past the last page of the answer.
  const [typed, setTyped, flush] = useDebouncedField(
    q,
    (next) =>
      setSearch(
        (prev) => {
          const params = new URLSearchParams(prev);
          if (next === "") params.delete("q");
          else params.set("q", next);
          params.delete("page");
          return params;
        },
        { replace: true },
      ),
    SEARCH_DELAY_MS,
  );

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

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    flush();
  }

  function goToPage(next: number) {
    setSearch(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (next <= 1) params.delete("page");
        else params.set("page", String(next));
        return params;
      },
      { replace: false },
    );
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <AppLink to="/admin-app/" className="text-sm text-violet-700 hover:underline">
          ← Админ хэсэг
        </AppLink>
        <h1 className="mr-auto text-xl font-semibold">Хэрэглэгчид</h1>
        {view?.can_add ? (
          <AppLink to="/admin-app/users/new/" className={BUTTON_CLASS}>
            Нэмэх
          </AppLink>
        ) : null}
      </div>

      <form method="get" className="mt-4" role="search" onSubmit={onSubmit}>
        <input
          type="search"
          name="q"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder="Хайх"
          aria-label="Хайх"
          autoComplete="off"
          className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm md:max-w-md"
        />
      </form>

      {query.isError ? (
        <p role="alert" className="mt-4 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}

      {view !== undefined && (
        <>
          {/* The table scrolls inside its own box; the page itself never scrolls sideways (phone width 375 px). */}
          <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-surface">
            <table className="w-full text-sm">
              <thead className="text-left text-slate-500">
                <tr>
                  <th className="px-4 py-2 font-normal">Нэвтрэх нэр</th>
                  <th className="px-4 py-2 font-normal">Нэр</th>
                  <th className="px-4 py-2 font-normal">Эрх</th>
                  <th className="px-4 py-2 font-normal">Идэвхтэй</th>
                  <th className="px-4 py-2 font-normal">Сүүлд нэвтэрсэн</th>
                </tr>
              </thead>
              <tbody>
                {view.rows.map((row) => (
                  <UserRow key={row.id} row={row} onOpen={() => navigate(`/admin-app/users/${row.id}/`)} />
                ))}
                {view.rows.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-slate-500">
                      {EMPTY}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          {view.pages > 1 ? (
            <nav className="mt-4 flex flex-wrap items-center gap-3" aria-label="Хуудаслалт">
              <button
                type="button"
                className={PAGER_BUTTON_CLASS}
                disabled={view.page <= 1}
                onClick={() => goToPage(view.page - 1)}
              >
                Өмнөх
              </button>
              <span className="text-sm text-slate-500">
                {view.page} / {view.pages}
              </span>
              <button
                type="button"
                className={PAGER_BUTTON_CLASS}
                disabled={view.page >= view.pages}
                onClick={() => goToPage(view.page + 1)}
              >
                Дараах
              </button>
            </nav>
          ) : null}
        </>
      )}
    </>
  );
}

// One user row. The whole row is the click target and the tab stop; Enter or Space opens it, and keys from an inner
// control are not the row's (the same rule as AdminListPage). An inactive user's row is greyed.
function UserRow({ row, onOpen }: { row: UserRowOut; onOpen: () => void }) {
  const className = row.is_active ? ROW_OPEN_CLASS : `${ROW_OPEN_CLASS} ${INACTIVE_CLASS}`;
  return (
    <tr
      tabIndex={0}
      className={className}
      onClick={onOpen}
      onKeyDown={(event: KeyboardEvent<HTMLTableRowElement>) => {
        if (event.target !== event.currentTarget) return;
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        onOpen();
      }}
    >
      <td className="px-4 py-2">{row.username}</td>
      <td className="px-4 py-2">{row.name.trim() ? row.name : NO_VALUE}</td>
      <td className="px-4 py-2">
        <div className="flex flex-wrap gap-1">
          {row.roles.map((role) => (
            <span key={role} className={ROLE_CHIP_CLASS}>
              {role}
            </span>
          ))}
        </div>
      </td>
      <td className="px-4 py-2">{row.is_active ? "Тийм" : "Үгүй"}</td>
      <td className="px-4 py-2">{row.last_login ? formatDateTime(row.last_login) : NO_VALUE}</td>
    </tr>
  );
}
