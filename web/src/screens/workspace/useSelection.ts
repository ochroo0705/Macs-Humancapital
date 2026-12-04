import { useEffect, useMemo, useState } from "react";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import { chooseAllMatching, empty, rowKeys, setAll, toggle, type Selection } from "./selection";

// The row ticks of one workspace table pane, as a hook (the wiring of app/static/js/workspace.js).
//
// useSelection(pane) returns:
//   selection   the Selection (picked keys and the all-matching flag); paint the ticks and the bar from it.
//   keys        the keys of every drawn data row, in drawn order (see selection.ts rowKeys).
//   toggle(key) ticks or unticks one row; leaves all-matching mode.
//   setHeader   the header box: ticks or unticks every drawn row; leaves all-matching mode.
//   chooseAll   «Бүх N мөрийг сонгох»: every matching row (the ticks stay as they are).
//   cancel      «Болих»: clears the ticks and all-matching mode.
//
// A new pane object (a new address, a sort, a filter, a page, a refine, an undo or a refetch) clears the selection: the
// ticks are positions in the drawn pane, so they are not carried over. Escape cancels while something is selected, unless
// a menu is open in the table pane (an open <details> inside #ws-table-pane, or an open [data-ws-menu]) or the key press
// was already handled. While anything is selected, document.body.dataset.wsSelecting is "1" (the rows then toggle on a
// click, as the stylesheet expects); the flag is removed when the selection ends or the hook unmounts.

const MENU_SELECTOR = "#ws-table-pane details[open], details[data-ws-menu][open]";

// Whether anything is ticked, or every matching row is chosen (the mode the bar and the row clicks follow).
function isSelecting(sel: Selection): boolean {
  return sel.picked.size > 0 || sel.all;
}

export function useSelection(pane: WorkspacePaneOut | undefined) {
  const [selection, setSelection] = useState<Selection>(empty);
  // The pane the selection belongs to; a different pane object resets it during render, before anything is painted.
  const [seen, setSeen] = useState<WorkspacePaneOut | undefined>(pane);
  if (pane !== seen) {
    setSeen(pane);
    setSelection(empty);
  }
  const current = pane !== seen ? empty : selection;

  const keys = useMemo(() => (pane ? rowKeys(pane) : []), [pane]);
  const on = isSelecting(current);

  // The body flag for the row-click rule; removed on cleanup (the selection ends or the hook unmounts).
  useEffect(() => {
    if (!on) return;
    document.body.dataset.wsSelecting = "1";
    return () => {
      delete document.body.dataset.wsSelecting;
    };
  }, [on]);

  // Escape cancels a selection unless a menu is open or the key was already used.
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector(MENU_SELECTOR)) return;
      setSelection((s) => (isSelecting(s) ? empty : s));
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  function toggleKey(key: string): void {
    setSelection((s) => toggle(s, key));
  }

  function setHeader(on: boolean): void {
    setSelection((s) => setAll(s, keys, on));
  }

  function chooseAll(): void {
    setSelection((s) => chooseAllMatching(s));
  }

  function cancel(): void {
    setSelection(empty);
  }

  return { selection: current, keys, toggle: toggleKey, setHeader, chooseAll, cancel };
}
