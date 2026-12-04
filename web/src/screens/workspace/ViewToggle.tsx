import type { MouseEvent } from "react";
import { useLocation } from "react-router";
import { withView, type PaneView } from "./address";

// The Table / Chart toggle of the table pane: port of _ws_table.html lines 11-17 (UI_RULES 4d). Two real links to the
// same page with the view set in the address (withView keeps every other parameter); a plain click is taken here, so
// the page changes in the app and not by a full load. Only a tab with a chart draws it.
export function ViewToggle({ view, onView }: { view: PaneView; onView(view: PaneView): void }) {
  const { pathname, search } = useLocation();

  function hrefOf(next: PaneView): string {
    const query = withView(search, next);
    return query ? `${pathname}?${query}` : pathname;
  }

  function choose(event: MouseEvent<HTMLAnchorElement>, next: PaneView) {
    event.preventDefault();
    onView(next);
  }

  return (
    <div className="max-w-full overflow-x-auto">
      <div
        role="group"
        aria-label="Харагдац"
        className="inline-flex shrink-0 divide-x divide-slate-300 overflow-hidden rounded-lg border border-slate-300 bg-surface text-sm [&>*]:px-4 [&>*]:py-2 [&>*:hover]:bg-slate-50"
      >
        <a
          href={hrefOf("table")}
          onClick={(event) => choose(event, "table")}
          className={`whitespace-nowrap${view === "table" ? " is-picked font-semibold" : ""}`}
          aria-current={view === "table" ? "page" : undefined}
        >
          Хүснэгт
        </a>
        <a
          href={hrefOf("chart")}
          onClick={(event) => choose(event, "chart")}
          className={`whitespace-nowrap${view === "chart" ? " is-picked font-semibold" : ""}`}
          aria-current={view === "chart" ? "page" : undefined}
        >
          График
        </a>
      </div>
    </div>
  );
}
