import { Children, cloneElement, isValidElement, type ReactNode } from "react";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import { paneSpecOf, searchOf, withoutFilter, type PaneSpec } from "./address";
import { PaneTable, type PaneTableProps } from "./PaneTable";
import { SaveForm } from "./SaveForm";
import { SelectionBar } from "./SelectionBar";
import { ToolRow } from "./ToolRow";
import { useSelection } from "./useSelection";

// The table pane's frame: port of the top of app/assistant/templates/assistant/_ws_table.html. Order: the status line,
// the empty note, the unusable-columns note, the total, the conditions, the tool row, the filter chips, the selection bar
// (step 6d), then `children` (the table, Task 9). Every value from the pane is React text. The chart toggle and the
// paging are not drawn here.
//
// The row ticks belong to this frame (useSelection): a PaneTable child receives them as its `select` prop, and a new
// pane object (a sort, a filter, a page, a refine, a refetch) clears them.

// paneSpecOf lives in address.ts (PaneTable needs it without importing this file). Re-exported here because the pages
// import it from TablePane.
export { paneSpecOf };

export type TablePaneProps = {
  pane: WorkspacePaneOut;
  // The address the pane was read with. Not read here: the links and chips are built from the spec.
  search: string;
  // Called with the new spec; the page writes it to the address.
  onSearch: (spec: PaneSpec) => void;
  pk: number;
  // "ws" for a workspace tab, "saved" for a saved table (the export links' prefix).
  kind: "ws" | "saved";
  // The workspace tab on screen, when the pane is one: its «Тайланд хадгалах» form is drawn in the tool row. A saved
  // table has none, and an empty tab draws no tool row at all (pane.controls is false), so it has none either.
  tab?: { id: number; title: string };
  // The Table / Chart toggle (ViewToggle), drawn under the status line and the empty note, as _ws_table.html does. Only
  // a workspace tab with a chart has one; a saved table never does.
  toggle?: ReactNode;
  children?: ReactNode;
};

export function TablePane({ pane, onSearch, pk, kind, tab, toggle, children }: TablePaneProps) {
  const spec = paneSpecOf(pane.spec);
  const sel = useSelection(pane);
  const select = { selection: sel.selection, toggle: sel.toggle, setHeader: sel.setHeader };
  // The table gets the ticks; any other child (the pager) is passed on unchanged.
  const table = Children.map(children, (child) =>
    isValidElement<PaneTableProps>(child) && child.type === PaneTable ? cloneElement(child, { select }) : child,
  );

  return (
    <div className="space-y-3 text-sm">
      {pane.status_line ? (
        <p role="status" className="rounded-lg bg-amber-50 p-2 text-amber-800">
          {pane.status_line}
        </p>
      ) : null}
      {pane.empty_note ? <p className="py-6 text-center text-slate-500">{pane.empty_note}</p> : null}
      {toggle}
      {pane.unusable > 0 ? (
        <p className="text-xs text-slate-500">{`${pane.unusable} багана хүснэгтийн хэрэгслээр ашиглагдахгүй`}</p>
      ) : null}

      {pane.controls ? (
        <>
          <p data-ws-total className="text-slate-600">
            {pane.total === null ? "Нийт: —" : `Нийт ${pane.total} ${pane.unit}`}
          </p>
          {pane.conditions.length > 0 ? (
            <p data-ws-conditions className="text-xs text-slate-500">
              <span className="sr-only">Хүснэгтийн нөхцөл: </span>
              {pane.conditions.join(" · ")}
            </p>
          ) : null}

          <ToolRow
            spec={spec}
            columns={pane.column_options}
            kind={kind}
            pk={pk}
            onSearch={onSearch}
            save={
              tab && kind === "ws" ? (
                // Keyed on the tab's title: a rename starts the name box again from the new title.
                <SaveForm key={`${tab.id}:${tab.title}`} tab={tab} spec={spec} />
              ) : undefined
            }
          />

          {pane.filters.length > 0 ? (
            <ul className="flex flex-wrap items-center gap-1">
              {pane.filters.map((label, i) => (
                <li
                  key={i}
                  className="flex max-w-full items-center gap-1 break-words rounded-full border border-slate-300 bg-surface py-0.5 pl-2 pr-1 text-xs text-slate-700"
                >
                  <span>{label}</span>
                  <button
                    type="button"
                    onClick={() => onSearch(withoutFilter(spec, i))}
                    className="rounded-full px-1.5 hover:bg-slate-100"
                    aria-label={`Шүүлтүүрийг арилгах: ${label}`}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : null}

      {pane.headers.length > 0 && sel.keys.length > 0 ? (
        <SelectionBar
          pane={pane}
          selection={sel.selection}
          kind={kind}
          pk={pk}
          search={searchOf(spec, 0)}
          onCancel={sel.cancel}
          onChooseAll={sel.chooseAll}
        />
      ) : null}

      {table}
    </div>
  );
}
