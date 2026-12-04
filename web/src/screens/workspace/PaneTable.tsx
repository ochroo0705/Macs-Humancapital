import { useEffect, useRef, useState, type MouseEvent } from "react";
import { ScrollHost } from "../../widgets/Scrollbar";
import type { WorkspaceCellOut, WorkspaceHeaderOut, WorkspacePaneOut } from "../../api/assistantWorkspace";
import { paneSpecOf, searchOf } from "./address";
import { empty, headerState, rowKeys, type Selection } from "./selection";

// The table of the table pane: port of the table part of app/assistant/templates/assistant/_ws_table.html (UI_RULES 4).
// A grouped pane has one tbody per section, each with a heading row that folds its rows (local state; the heading stays).
// The tick column (step 6d): a box per data row, the header box that ticks every drawn row, and the phone label above
// the table. The ticks live in TablePane's useSelection and arrive here as `select`; folding never touches them.
// Every value is React text.

// The selection pieces from useSelection (TablePane passes them in).
export type PaneSelect = {
  selection: Selection;
  toggle: (key: string) => void;
  setHeader: (on: boolean) => void;
};

export type PaneTableProps = {
  pane: WorkspacePaneOut;
  // Called with the column's name when its heading is clicked; the page turns that into the new sort.
  onSort: (column: string) => void;
  // Given by TablePane (its useSelection) to the PaneTable it holds. Without it the table draws no tick column at all.
  select?: PaneSelect;
  // The scrolling frame (.ptable-fit) that holds the table; the page refits the space under the dock on it.
  frameRef?: { current: HTMLDivElement | null };
};

const SORT_MARK: Record<string, string> = { asc: "↑", desc: "↓" };
const SORT_ARIA: Record<string, "ascending" | "descending"> = { asc: "ascending", desc: "descending" };
const SORT_TITLE: Record<string, string> = { asc: "өсөхөөр", desc: "буурахаар" };

function headerClass(header: WorkspaceHeaderOut): string | undefined {
  if (header.numeric) return "text-right";
  if (header.after_number) return "pl-6";
  return undefined;
}

function cellClass(cell: WorkspaceCellOut): string | undefined {
  if (cell.numeric) return "text-right tabular-nums";
  if (cell.after_number) return "pl-6";
  return undefined;
}

// The server keys the sort list by the upper-cased column name (ws_views.py, ws_pane.py), so the click sends that key and
// the direction shown is looked up under the same key.
function sortKey(name: string): string {
  return name.toUpperCase();
}

function Header({
  header,
  dir,
  onSort,
}: {
  header: WorkspaceHeaderOut;
  dir: string;
  onSort: (column: string) => void;
}) {
  const mark = SORT_MARK[dir];
  return (
    <th
      scope="col"
      title={header.label !== header.name ? header.name : undefined}
      aria-sort={SORT_ARIA[dir]}
      className={headerClass(header)}
    >
      {header.sortable ? (
        <button type="button" onClick={() => onSort(sortKey(header.name))} className="hover:text-violet-700">
          {header.label}
          {mark ? (
            <>
              {" "}
              <span title={SORT_TITLE[dir]}>{mark}</span>
            </>
          ) : null}
        </button>
      ) : (
        header.label
      )}
    </th>
  );
}

// A select-all box. "Indeterminate" has no attribute, so it is set on the element.
function AllBox({
  state,
  onSet,
  label,
  className,
}: {
  state: "none" | "some" | "all";
  onSet: (on: boolean) => void;
  label?: string;
  className?: string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = state === "some";
  }, [state]);
  return (
    <input
      ref={ref}
      type="checkbox"
      data-ws-all=""
      aria-label={label}
      checked={state === "all"}
      onChange={() => onSet(state !== "all")}
      className={className}
    />
  );
}

// One data row. Without `select` there is no tick cell. With it, in selection mode (something ticked, or every matching
// row chosen) a click anywhere on the row toggles it, except on a control or a label, which act on their own.
function Row({
  cells,
  rowKey,
  select,
  selecting,
}: {
  cells: WorkspaceCellOut[];
  rowKey: string;
  select: PaneSelect | undefined;
  selecting: boolean;
}) {
  const picked = select ? select.selection.picked.has(rowKey) : false;
  const first = cells[0]?.text ?? "";

  function onClick(e: MouseEvent<HTMLTableRowElement>) {
    if (!select || !selecting) return;
    if (e.target instanceof Element && e.target.closest("input, label, button, a, select, textarea, summary")) return;
    select.toggle(rowKey);
  }

  return (
    <tr className={picked ? "is-picked" : undefined} onClick={onClick}>
      {select ? (
        <td className="ws-pick">
          <input
            type="checkbox"
            data-ws-row
            className="h-5 w-5 md:h-4 md:w-4"
            aria-label={first ? `Мөр сонгох: ${first}` : "Мөр сонгох"}
            checked={picked}
            onChange={() => select.toggle(rowKey)}
          />
        </td>
      ) : null}
      {cells.map((cell, i) => (
        <td key={i} data-label={cell.label || undefined} className={cellClass(cell)}>
          {cell.text}
        </td>
      ))}
    </tr>
  );
}

// The fold state belongs to one sort, filter and group: when any of them changes, every group opens again. The page
// number is left out, so a fold survives paging. Keying the body remounts it with a fresh fold state.
export function PaneTable(props: PaneTableProps) {
  const foldKey = searchOf({ ...paneSpecOf(props.pane.spec), columns: [] }, 0);
  return <PaneTableBody key={foldKey} {...props} />;
}

function PaneTableBody({ pane, onSort, select, frameRef }: PaneTableProps) {
  // The titles of the groups that are folded. Kept by title within one sort, filter and group (see PaneTable).
  const [folded, setFolded] = useState<ReadonlySet<string>>(() => new Set());

  if (pane.headers.length === 0) return null;
  const width = pane.headers.length;
  const grouped = pane.sections.length > 0;
  // The keys of every drawn data row, folded or not. Without `select` there is no tick column; a pane without rows
  // draws no box.
  const keys = rowKeys(pane);
  const ticks = select !== undefined;
  const boxes = select !== undefined && keys.length > 0;
  const state = headerState(select?.selection ?? empty, keys);
  const selecting = select !== undefined && (select.selection.all || select.selection.picked.size > 0);
  // Columns in the table: the tick column (when there is one) and the headers.
  const span = width + (ticks ? 1 : 0);

  function toggle(title: string) {
    setFolded((previous) => {
      const next = new Set(previous);
      if (next.has(title)) next.delete(title);
      else next.add(title);
      return next;
    });
  }

  return (
    <>
      {pane.sections.length > 1 ? (
        <div className="flex items-center gap-3 text-xs">
          <span className="text-slate-500">{`${pane.group_label}-аар бүлэглэсэн`}</span>
          <button
            type="button"
            onClick={() => setFolded(new Set(pane.sections.map((s) => s.title)))}
            className="text-violet-700 hover:underline"
          >
            Бүгдийг хураах
          </button>
          <button type="button" onClick={() => setFolded(new Set())} className="text-violet-700 hover:underline">
            Бүгдийг дэлгэх
          </button>
        </div>
      ) : null}

      {select && boxes ? (
        <label className="flex items-center gap-2 px-1 py-2 md:hidden">
          <AllBox state={state} onSet={select.setHeader} className="h-5 w-5" />
          Бүгдийг сонгох
        </label>
      ) : null}

      <ScrollHost fit className="ptable ptable-fit ws-cards" boxRef={frameRef}>
        <table aria-label="Хүснэгт: сумаар шилжинэ" tabIndex={0}>
          <thead>
            <tr>
              {select ? (
                <th scope="col" className="w-10">
                  {boxes ? (
                    <AllBox state={state} onSet={select.setHeader} label="Харагдаж буй мөрийг бүгдийг сонгох" />
                  ) : null}
                </th>
              ) : null}
              {pane.headers.map((header, i) => (
                <Header
                  key={i}
                  header={header}
                  dir={pane.spec.sort.find((item) => item.column === sortKey(header.name))?.dir ?? ""}
                  onSort={onSort}
                />
              ))}
            </tr>
          </thead>
          {grouped
            ? pane.sections.map((section, s) => {
                const isFolded = folded.has(section.title);
                return (
                  <tbody
                    key={s}
                    data-ws-group={section.title}
                    className={section.empty ? "ws-group-empty" : undefined}
                    data-ws-group-empty={section.empty ? "" : undefined}
                  >
                    <tr className="ws-group-row">
                      <th scope="rowgroup" colSpan={span}>
                        <button
                          type="button"
                          aria-expanded={!isFolded}
                          onClick={() => toggle(section.title)}
                          className="inline-flex items-center gap-2 text-left"
                        >
                          <span aria-hidden="true" className="ws-group-caret">
                            ▾
                          </span>
                          <span>{section.title}</span>
                          {section.count !== null ? (
                            <span className="font-normal text-slate-500">{`${section.count} мөр`}</span>
                          ) : null}
                        </button>
                      </th>
                    </tr>
                    {isFolded
                      ? null
                      : section.rows.map((cells, r) => (
                          <Row key={r} cells={cells} rowKey={`s${s}-${r}`} select={select} selecting={selecting} />
                        ))}
                  </tbody>
                );
              })
            : null}
          {!grouped ? (
            <tbody>
              {pane.rows.length === 0 ? (
                <tr>
                  <td colSpan={span} className="py-6 text-center text-slate-500">
                    Олдсонгүй
                  </td>
                </tr>
              ) : (
                pane.rows.map((cells, r) => (
                  <Row key={r} cells={cells} rowKey={`r${r}`} select={select} selecting={selecting} />
                ))
              )}
            </tbody>
          ) : null}
        </table>
      </ScrollHost>

      {pane.cut ? <p className="text-xs text-slate-500">Эхний 100 мөр.</p> : null}
    </>
  );
}
