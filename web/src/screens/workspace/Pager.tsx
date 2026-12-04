import type { WorkspacePaneOut } from "../../api/assistantWorkspace";

// The pager under the table: port of the paging nav of app/assistant/templates/assistant/_ws_table.html. Shown only when
// there is a page before or after this one. «first–last / total»: 0 when the page is empty (first is 0), «—» when the
// total is not known (null). `onPage` gets the number of the page to read.

export type PagerProps = {
  pane: WorkspacePaneOut;
  onPage: (page: number) => void;
};

const BUTTON_CLASS = "rounded-lg border border-slate-300 px-3 py-1.5 hover:bg-slate-50";

export function Pager({ pane, onPage }: PagerProps) {
  if (!pane.has_prev && !pane.has_next) return null;

  const range = pane.first ? `${pane.first}–${pane.last}` : "0";
  const total = pane.total === null ? "—" : String(pane.total);

  return (
    <nav aria-label="Хуудас" className="flex items-center justify-between gap-2">
      {pane.has_prev ? (
        <button type="button" onClick={() => onPage(pane.page - 1)} className={BUTTON_CLASS}>
          ‹ Өмнөх
        </button>
      ) : (
        <span />
      )}
      <p className="tabular-nums text-slate-600">{`${range} / ${total}`}</p>
      {pane.has_next ? (
        <button type="button" onClick={() => onPage(pane.page + 1)} className={BUTTON_CLASS}>
          Дараах ›
        </button>
      ) : (
        <span />
      )}
    </nav>
  );
}
