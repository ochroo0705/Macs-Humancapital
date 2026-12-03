import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useAdminList, type AdminListOut } from "../../api/adminPanel";
import { AppLink } from "../../lib/AppLink";
import { NotFound, Forbidden } from "../../routes/ErrorPage";
import { useDebouncedField } from "../logs/useDebouncedField";
import { cellText, pageParams } from "./adminLogic";

// One model of the admin panel at /admin-app/:slug/: its rows, with search, a pager and the add link. The slug comes
// from the route; the label, the columns, the rows and what the user may do (can_add, can_change, searchable) come from
// the API. The search and the page live in the address (`?q=`, `?page=`), replaced, not pushed. A row opens the edit page
// when the user may change the model (UI_RULES.md section 4e).
export const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
// Shared with the review list (screens/admin/review), so both screens read the same search delay, texts and buttons.
export const SEARCH_DELAY_MS = 250;
export const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
export const EMPTY = "Бичлэг олдсонгүй.";
export const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
export const PAGER_BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 px-4 py-2 text-sm hover:bg-violet-50 disabled:opacity-40 disabled:hover:bg-transparent";
export const ROW_CLASS = "border-t border-slate-100";
export const ROW_OPEN_CLASS =
  "cursor-pointer select-none border-t border-slate-100 hover:bg-violet-50 focus-visible:bg-violet-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-violet-500";

export function AdminListPage() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const [search, setSearch] = useSearchParams();
  const { q, page } = pageParams(search);
  const query = useAdminList(slug, q, page);
  const data = query.data;
  const label = data?.label;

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

  // The answer of the last settled list stays on screen while another page loads, so the table does not flash away.
  // It is kept with its slug: a different model never shows the old model's rows or columns. A failed new request drops
  // it: only the alert shows.
  const [good, setGood] = useState<{ slug: string; data: AdminListOut } | null>(null);
  if (data && good?.data !== data) setGood({ slug, data });
  const view = data ?? (query.isError || good?.slug !== slug ? undefined : good.data);

  // The page's title, as the other pages set it; the previous title comes back on leave.
  useEffect(() => {
    if (label === undefined) return;
    const previous = document.title;
    document.title = label + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [label]);

  // A user without the right is refused on the first request, and an unknown model is not found (as the other pages).
  if (query.isError && data === undefined) {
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
        <h1 className="mr-auto text-xl font-semibold">{view?.label ?? ""}</h1>
        {view?.can_add ? (
          <AppLink to={`/admin-app/${slug}/new/`} className={BUTTON_CLASS}>
            Нэмэх
          </AppLink>
        ) : null}
      </div>

      {view?.searchable ? (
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
      ) : null}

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
                  {view.columns.map((column) => (
                    <th key={column.name} className="px-4 py-2 font-normal">
                      {column.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {view.rows.map((row) => {
                  // A row opens its edit page only when the user may change the model: the same keyboard rule as
                  // ListTable (the row itself is the tab stop; keys from an inner control are not the row's).
                  const openRow = () => navigate(`/admin-app/${slug}/${row.id}/`);
                  return (
                    <tr
                      key={row.id}
                      tabIndex={view.can_change ? 0 : undefined}
                      className={view.can_change ? ROW_OPEN_CLASS : ROW_CLASS}
                      onClick={view.can_change ? openRow : undefined}
                      onKeyDown={
                        view.can_change
                          ? (event: KeyboardEvent<HTMLTableRowElement>) => {
                              if (event.target !== event.currentTarget) return;
                              if (event.key !== "Enter" && event.key !== " ") return;
                              event.preventDefault();
                              openRow();
                            }
                          : undefined
                      }
                    >
                      {row.cells.map((cell, index) => {
                        const column = view.columns[index];
                        const shown = column ? cellText(column, cell) : cell;
                        return (
                          <td key={index} className="px-4 py-2">
                            {shown}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
                {view.rows.length === 0 ? (
                  <tr>
                    <td colSpan={view.columns.length} className="py-6 text-center text-slate-500">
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
