import { act, cleanup, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import { useSelection } from "./useSelection";

// A flat pane of `n` rows; each call is a new object, as a refetch or a new address gives.
function pane(n: number): WorkspacePaneOut {
  const rows = Array.from({ length: n }, (_, i) => [{ label: "", text: `r${i}`, numeric: false, after_number: false }]);
  return {
    column_options: [],
    conditions: [],
    controls: false,
    cut: false,
    empty_note: "",
    filters: [],
    first: 1,
    group_label: "",
    has_chart: false,
    has_next: false,
    has_prev: false,
    headers: [{ label: "Нэр", name: "name", sort_dir: "", sortable: false, numeric: false, after_number: false }],
    last: n,
    page: 0,
    paging: false,
    rows,
    sections: [],
    spec: { columns: [], filters: [], sort: [], group: "" } as unknown as WorkspacePaneOut["spec"],
    status_line: "",
    total: n,
    unit: "",
    unusable: 0,
  } as WorkspacePaneOut;
}

afterEach(() => {
  cleanup();
  delete document.body.dataset.wsSelecting;
  document.body.innerHTML = "";
});

describe("useSelection", () => {
  it("test_new_pane_object_resets_the_selection", () => {
    const first = pane(3);
    const { result, rerender } = renderHook(({ p }) => useSelection(p), { initialProps: { p: first } });
    act(() => result.current.toggle("r0"));
    expect(result.current.selection.picked.has("r0")).toBe(true);

    // The same object again (a re-render, no refetch): the ticks stay.
    rerender({ p: first });
    expect(result.current.selection.picked.has("r0")).toBe(true);

    // A new object with the same data (a refetch or a new address): the ticks are cleared.
    rerender({ p: pane(3) });
    expect(result.current.selection.picked.size).toBe(0);
    expect(result.current.selection.all).toBe(false);
  });

  it("test_escape_cancels_unless_a_details_is_open", () => {
    // One pane object for the whole test: the hook resets on a new object, as the query gives a stable one.
    const two = pane(2);
    const { result } = renderHook(() => useSelection(two));
    act(() => result.current.toggle("r1"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(result.current.selection.picked.size).toBe(0);

    // With a tool menu open inside the table pane, Escape closes the menu and keeps the ticks.
    act(() => result.current.toggle("r1"));
    const slot = document.createElement("section");
    slot.id = "ws-table-pane";
    slot.innerHTML = "<details open><summary>Багана сонгох</summary></details>";
    document.body.appendChild(slot);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(result.current.selection.picked.has("r1")).toBe(true);

    // An open tab menu (data-ws-menu) keeps them too.
    slot.remove();
    const menu = document.createElement("details");
    menu.setAttribute("data-ws-menu", "");
    menu.setAttribute("open", "");
    document.body.appendChild(menu);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(result.current.selection.picked.has("r1")).toBe(true);
    menu.remove();

    // A key press that was already handled (defaultPrevented on the way down) does not cancel.
    const handled = (e: KeyboardEvent) => e.preventDefault();
    window.addEventListener("keydown", handled, true);
    fireEvent.keyDown(document, { key: "Escape" });
    window.removeEventListener("keydown", handled, true);
    expect(result.current.selection.picked.has("r1")).toBe(true);

    // Other keys never cancel.
    fireEvent.keyDown(document, { key: "Enter" });
    expect(result.current.selection.picked.has("r1")).toBe(true);
  });

  it("test_body_flag_follows_the_selection_and_is_removed_on_unmount", () => {
    const two = pane(2);
    const { result, unmount } = renderHook(() => useSelection(two));
    expect(document.body.dataset.wsSelecting).toBeUndefined();

    act(() => result.current.toggle("r0"));
    expect(document.body.dataset.wsSelecting).toBe("1");

    act(() => result.current.cancel());
    expect(document.body.dataset.wsSelecting).toBeUndefined();

    act(() => result.current.toggle("r1"));
    expect(document.body.dataset.wsSelecting).toBe("1");

    unmount();
    expect(document.body.dataset.wsSelecting).toBeUndefined();
  });
});
