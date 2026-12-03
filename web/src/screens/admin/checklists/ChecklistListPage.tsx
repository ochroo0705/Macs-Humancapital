import { useEffect, type KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useChecklistList, type TemplateRowOut } from "../../../api/adminChecklists";
import { AppLink } from "../../../lib/AppLink";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";
import { Select } from "../../../widgets/Select";

// The checklist template list at /admin-app/checklist-templates/ (docs/UI_RULES.md §4e). The two filters (kind and
// active) live in the address, so a reload keeps them. A row opens the template's page; the whole row is the tab stop.
// Narrow screens scroll the table inside its own box, never the page.
const PAGE_TITLE = "Жагсаалтын загварууд · MACS Human Capital";
const HEADING = "Жагсаалтын загварууд";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const EMPTY = "Бичлэг олдсонгүй.";
const DEFAULT_BADGE = "Үндсэн загвар";
const ACTIVE_TEXT = "Идэвхтэй";
const INACTIVE_TEXT = "Идэвхгүй";
const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const FILTER_BOX = "min-h-11 min-w-[10rem] rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm";
const ROW_OPEN_CLASS =
  "cursor-pointer select-none border-t border-slate-100 hover:bg-violet-50 focus-visible:bg-violet-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-violet-500";
const BADGE_CLASS = "ml-2 rounded-full bg-violet-100 px-2 py-0.5 text-xs text-violet-800";
const LIST_PATH = "/admin-app/checklist-templates/";
const NEW_PATH = "/admin-app/checklist-templates/new/";

// The kinds are fixed (the two checklist kinds); the list answer carries no kind choices of its own.
const KIND_OPTIONS = [
  { value: "", label: "Бүгд" },
  { value: "onboarding", label: "Ажилд орох" },
  { value: "offboarding", label: "Ажлаас гарах" },
];
const ACTIVE_OPTIONS = [
  { value: "", label: "Бүгд" },
  { value: "1", label: ACTIVE_TEXT },
  { value: "0", label: INACTIVE_TEXT },
];

export function ChecklistListPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useSearchParams();
  const kind = search.get("kind") ?? "";
  const active = search.get("active") ?? "";
  const query = useChecklistList(kind, active);
  const view = query.data;

  // The page's title, as the other pages set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE;
    return () => {
      document.title = previous;
    };
  }, []);

  // A user without the right is refused on the first request, and a missing list is not found (as RolesListPage).
  if (query.isError && view === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  // A filter change goes into the address; an empty value removes the parameter.
  const setFilter = (name: "kind" | "active", value: string) => {
    setSearch(
      (previous) => {
        const next = new URLSearchParams(previous);
        if (value === "") next.delete(name);
        else next.set(name, value);
        return next;
      },
      { replace: true },
    );
  };

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <AppLink to="/admin-app/" className="text-sm text-violet-700 hover:underline">
          ← Админ хэсэг
        </AppLink>
        <h1 className="mr-auto text-xl font-semibold">{HEADING}</h1>
        {view?.can_add ? (
          <AppLink to={NEW_PATH} className={BUTTON_CLASS}>
            Нэмэх
          </AppLink>
        ) : null}
      </div>

      <div className="mt-4 flex flex-wrap gap-3">
        <div>
          <label htmlFor="filter-kind" className="block text-xs text-slate-500">
            Төрөл
          </label>
          <div className="mt-1">
            <Select
              id="filter-kind"
              name="kind"
              value={kind}
              onChange={(value) => setFilter("kind", value)}
              options={KIND_OPTIONS}
              ariaLabel="Төрөл"
              search={false}
              className={FILTER_BOX}
            />
          </div>
        </div>
        <div>
          <label htmlFor="filter-active" className="block text-xs text-slate-500">
            Идэвхтэй
          </label>
          <div className="mt-1">
            <Select
              id="filter-active"
              name="active"
              value={active}
              onChange={(value) => setFilter("active", value)}
              options={ACTIVE_OPTIONS}
              ariaLabel="Идэвхтэй"
              search={false}
              className={FILTER_BOX}
            />
          </div>
        </div>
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
                <th className="px-4 py-2 font-normal">Төрөл</th>
                <th className="px-4 py-2 font-normal">Даалгавар</th>
                <th className="px-4 py-2 font-normal">Төлөв</th>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((row) => (
                <TemplateRow key={row.id} row={row} onOpen={() => navigate(`${LIST_PATH}${row.id}/`)} />
              ))}
              {view.rows.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-slate-500">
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

// One template row. The whole row is the click target and the tab stop; Enter or Space opens it, and keys from an
// inner control are not the row's (the same rule as RolesListPage).
function TemplateRow({ row, onOpen }: { row: TemplateRowOut; onOpen: () => void }) {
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
          <span>{row.name}</span>
          {row.is_default ? <span className={BADGE_CLASS}>{DEFAULT_BADGE}</span> : null}
        </div>
      </td>
      <td className="px-4 py-2">{row.kind_label}</td>
      <td className="px-4 py-2">{row.task_count}</td>
      <td className="px-4 py-2">{row.active ? ACTIVE_TEXT : INACTIVE_TEXT}</td>
    </tr>
  );
}
