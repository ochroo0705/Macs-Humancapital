import { useEffect } from "react";
import { downloadUrl, useOrderTemplateList, type OrderTemplateRowOut } from "../../../api/adminOrderTemplates";
import { AppLink } from "../../../lib/AppLink";
import { formatDateTime } from "../../../lib/formatDate";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";

// The order template list at /admin-app/order-templates/ (docs/UI_RULES.md §4j). One row per order type: its source,
// whether the company needs that order, its letterhead switch and the last change. «Засах» opens the editor page; the
// two download links fetch the Word file the template uses now and the bundled starter file.
const PAGE_TITLE = "Тушаалын загварууд · MACS Human Capital";
const HEADING = "Тушаалын загварууд";
const LOADING = "Ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const EMPTY = "Бичлэг олдсонгүй.";
const YES = "Тийм";
const NO = "Үгүй";
const EDIT_TEXT = "Засах";
const CURRENT_TEXT = "Одоогийнхыг татах";
const STARTER_TEXT = "Анхдагчийг татах";
const NEEDED_LABEL = "Тушаал шаардах эсэх";
const LETTERHEAD_LABEL = "Бланк";
const UPDATED_LABEL = "Шинэчилсэн";
const LINK_CLASS =
  "inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm text-violet-700 hover:bg-violet-50";
const EDIT_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";

const yesNo = (value: boolean) => (value ? YES : NO);

function TemplateRow({ row }: { row: OrderTemplateRowOut }) {
  return (
    <li className="flex flex-col gap-3 border-t border-slate-100 p-3 md:flex-row md:items-center md:gap-4">
      <div className="min-w-0 flex-1">
        <p className="font-medium text-slate-900">{row.label}</p>
        <p className="text-sm text-slate-600">{row.source}</p>
      </div>
      <dl className="grid grid-cols-3 gap-x-4 text-sm md:w-[30rem]">
        <div>
          <dt className="text-xs text-slate-500">{NEEDED_LABEL}</dt>
          <dd>{yesNo(row.needed)}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">{LETTERHEAD_LABEL}</dt>
          <dd>{yesNo(row.letterhead)}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">{UPDATED_LABEL}</dt>
          <dd>{formatDateTime(row.updated_at)}</dd>
        </div>
      </dl>
      <div className="flex flex-wrap gap-2">
        <AppLink to={`/admin-app/order-templates/${row.id}/`} className={EDIT_CLASS}>
          {EDIT_TEXT}
        </AppLink>
        <a href={downloadUrl(row.id, "current")} className={LINK_CLASS}>
          {CURRENT_TEXT}
        </a>
        <a href={downloadUrl(row.id, "starter")} className={LINK_CLASS}>
          {STARTER_TEXT}
        </a>
      </div>
    </li>
  );
}

export function OrderTemplateListPage() {
  const query = useOrderTemplateList();
  const view = query.data;

  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE;
    return () => {
      document.title = previous;
    };
  }, []);

  // A user without the right is refused on the first request, and a missing list is not found (as the other lists).
  if (query.isError && view === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
    return (
      <p role="alert" className="mt-4 text-sm text-red-600">
        {LOAD_FAILED}
      </p>
    );
  }
  if (view === undefined) return <p className="mt-4 text-sm text-slate-500">{LOADING}</p>;

  return (
    <>
      <AppLink to="/admin-app/" className="inline-flex min-h-11 items-center text-sm text-violet-700 hover:underline">
        ← Админ хэсэг
      </AppLink>
      <h1 className="mt-3 text-xl font-semibold">{HEADING}</h1>
      {view.rows.length === 0 ? (
        <p className="mt-4 text-sm text-slate-500">{EMPTY}</p>
      ) : (
        <ul aria-label={HEADING} className="mt-4 overflow-hidden rounded-xl border border-slate-200 bg-surface">
          {view.rows.map((row) => (
            <TemplateRow key={row.id} row={row} />
          ))}
        </ul>
      )}
    </>
  );
}
