import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import { Pager } from "./Pager";

const BASE: WorkspacePaneOut = {
  column_options: [],
  conditions: [],
  controls: true,
  cut: false,
  empty_note: "",
  filters: [],
  first: 101,
  group_label: "",
  has_chart: false,
  has_next: true,
  has_prev: true,
  headers: [],
  last: 200,
  page: 1,
  paging: true,
  rows: [],
  sections: [],
  spec: { columns: [], filters: [], sort: [], group: "" },
  status_line: "",
  total: 450,
  unit: "мөр",
  unusable: 0,
};

function paneOf(patch: Partial<WorkspacePaneOut>): WorkspacePaneOut {
  return { ...BASE, ...patch };
}

describe("Pager", () => {
  afterEach(() => cleanup());

  it("shows the range, the total and both buttons on a middle page", () => {
    const onPage = vi.fn();
    render(<Pager pane={paneOf({})} onPage={onPage} />);
    expect(screen.getByText("101–200 / 450")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "‹ Өмнөх" }));
    expect(onPage).toHaveBeenLastCalledWith(0);
    fireEvent.click(screen.getByRole("button", { name: "Дараах ›" }));
    expect(onPage).toHaveBeenLastCalledWith(2);
  });

  it("shows 0 for the range when the page is empty (first is 0)", () => {
    render(<Pager pane={paneOf({ first: 0, last: 0, total: 3, has_prev: true, has_next: false })} onPage={vi.fn()} />);
    expect(screen.getByText("0 / 3")).toBeTruthy();
  });

  it("shows an unknown total as «—»", () => {
    render(<Pager pane={paneOf({ total: null })} onPage={vi.fn()} />);
    expect(screen.getByText("101–200 / —")).toBeTruthy();
  });

  it("hides the Өмнөх button on the first page and the Дараах button on the last", () => {
    const { rerender } = render(<Pager pane={paneOf({ has_prev: false, page: 0 })} onPage={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "‹ Өмнөх" })).toBeNull();
    expect(screen.getByRole("button", { name: "Дараах ›" })).toBeTruthy();

    rerender(<Pager pane={paneOf({ has_next: false })} onPage={vi.fn()} />);
    expect(screen.getByRole("button", { name: "‹ Өмнөх" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Дараах ›" })).toBeNull();
  });

  it("draws nothing when there is no page before or after", () => {
    const { container } = render(<Pager pane={paneOf({ has_prev: false, has_next: false })} onPage={vi.fn()} />);
    expect(container.innerHTML).toBe("");
  });
});
