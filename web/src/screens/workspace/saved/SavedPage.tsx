import { useEffect } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { useSavedPane, useSavedTable } from "../../../api/assistantWorkspace";
import { AppLink } from "../../../lib/AppLink";
import { NotFound } from "../../../routes/ErrorPage";
import { searchOf, withSort } from "../address";
import { Pager } from "../Pager";
import { PaneTable } from "../PaneTable";
import { TablePane, paneSpecOf } from "../TablePane";
import { useMainWidth } from "../../../shell/mainWidth";

// Port of app/assistant/templates/assistant/saved_page.html: one saved table, at /assistant/saved/<pk>/. Its name, who may
// see it, and the table pane with the same tools as the workspace (there is no chat and no save pop-up). The pane's
// addresses (sort, filter, paging, Excel, print) are the saved table's own. Every value is React text.
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const DEFAULT_TITLE = "Хадгалсан хүснэгт";
const LOADING_TEXT = "Хүснэгт ачаалж байна…";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const MAIN_WIDTH = "max-w-none px-4 sm:px-6"; // the saved table is a full-width page (saved_page.html, UI_RULES §4)

// A 404 answer: the workspace is off for the viewer, or the table is not theirs or does not exist (the same answer).
function isMissing(error: unknown): boolean {
  return (error as { status?: number } | null)?.status === 404;
}

export function SavedPage() {
  useMainWidth(MAIN_WIDTH);
  const { pk } = useParams();
  const { search } = useLocation();
  const navigate = useNavigate();

  // A pk that is not a number is not a table: the not-found page, as the other screens do.
  const badPk = pk === undefined || !/^\d+$/.test(pk);
  const id: number | null = badPk ? null : Number(pk);

  const table = useSavedTable(id);
  // The pane is read with the address verbatim, so the server reads exactly what the viewer sees.
  const pane = useSavedPane(id ?? 0, search, id !== null);

  const title = table.data?.name ?? DEFAULT_TITLE;

  // The page's title, as the other screens set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = title + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [title]);

  if (badPk || isMissing(table.error) || isMissing(pane.error)) return <NotFound />;

  let paneText: string | null = null;
  if (table.isError || pane.isError) paneText = LOAD_FAILED;
  else if (table.isPending || pane.isPending) paneText = LOADING_TEXT;

  // The pane to draw: only once it is read and no status line stands in for it.
  const shown = paneText === null && id !== null && pane.data ? pane.data : null;

  return (
    <div className="flex flex-col gap-4" data-testid="saved-page">
      <p className="text-sm">
        <AppLink to="/assistant/saved/" className="text-violet-700 hover:underline">
          ‹ Хадгалсан хүснэгт
        </AppLink>
      </p>

      <div>
        <h1 className="min-w-0 break-words text-xl font-semibold">{table.data ? table.data.name : DEFAULT_TITLE}</h1>
        {table.data ? (
          <p className="text-sm text-slate-500">{`Хадгалсан хүснэгт · ${table.data.visibility_label}`}</p>
        ) : null}
      </div>

      <section
        id="ws-table-pane"
        aria-label="Хүснэгт"
        aria-busy={pane.isFetching}
        className={
          "min-w-0 rounded-lg border border-slate-200 bg-surface p-4 transition-opacity" +
          (pane.isFetching ? " opacity-60" : "")
        }
      >
        {paneText !== null ? <p className="py-6 text-center text-slate-500">{paneText}</p> : null}
        {shown !== null && id !== null ? (
          <TablePane
            pane={shown}
            search={search}
            pk={id}
            kind="saved"
            onSearch={(spec) => navigate({ search: "?" + searchOf(spec, 0) })}
          >
            <PaneTable
              pane={shown}
              onSort={(column) => navigate({ search: "?" + searchOf(withSort(paneSpecOf(shown.spec), column), 0) })}
            />
            <Pager
              pane={shown}
              onPage={(page) => navigate({ search: "?" + searchOf(paneSpecOf(shown.spec), page) })}
            />
          </TablePane>
        ) : null}
      </section>
    </div>
  );
}
