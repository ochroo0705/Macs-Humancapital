import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkspaceCellOut, WorkspaceHeaderOut, WorkspacePaneOut } from "../../api/assistantWorkspace";
import { withSort, type PaneSpec } from "./address";
import { PaneTable, type PaneSelect } from "./PaneTable";
import { empty } from "./selection";

const HOSTILE = "<script>alert(1)</script>";

function cell(text: string, extra: Partial<WorkspaceCellOut> = {}): WorkspaceCellOut {
  return { text, label: "", numeric: false, after_number: false, ...extra };
}

function header(name: string, extra: Partial<WorkspaceHeaderOut> = {}): WorkspaceHeaderOut {
  return { name, label: name, numeric: false, after_number: false, sortable: true, sort_dir: "", ...extra };
}

const BASE: WorkspacePaneOut = {
  column_options: [],
  conditions: [],
  controls: true,
  cut: false,
  empty_note: "",
  filters: [],
  first: 1,
  group_label: "",
  has_chart: false,
  has_next: false,
  has_prev: false,
  headers: [header("NAME"), header("AMOUNT", { numeric: true, label: "Дүн" })],
  last: 2,
  page: 0,
  paging: false,
  rows: [[cell("Бат"), cell("10", { numeric: true })], [cell("Дорж"), cell("20", { numeric: true })]],
  sections: [],
  spec: { columns: [], filters: [], sort: [], group: "" },
  status_line: "",
  total: 2,
  unit: "мөр",
  unusable: 0,
};

function paneOf(patch: Partial<WorkspacePaneOut>): WorkspacePaneOut {
  return { ...BASE, ...patch };
}

// The selection pieces PaneTable gets from TablePane's useSelection. NO_SELECT is the nothing-ticked case.
const NO_SELECT: PaneSelect = { selection: empty, toggle: () => {}, setHeader: () => {} };

function sel(picked: string[], patch: Partial<PaneSelect> & { all?: boolean } = {}): PaneSelect {
  const { all = false, ...rest } = patch;
  return {
    selection: { picked: new Set(picked), all },
    toggle: vi.fn(),
    setHeader: vi.fn(),
    ...rest,
  };
}

describe("PaneTable", () => {
  afterEach(() => cleanup());

  it("calls onSort with the column name when a sortable heading is clicked", () => {
    const onSort = vi.fn();
    render(<PaneTable pane={paneOf({})} onSort={onSort} select={NO_SELECT} />);
    fireEvent.click(screen.getByRole("button", { name: "NAME" }));
    expect(onSort).toHaveBeenCalledWith("NAME");
  });

  it("does not draw a button for a heading that cannot be sorted", () => {
    render(<PaneTable pane={paneOf({ headers: [header("NAME", { sortable: false })] })} onSort={vi.fn()} select={NO_SELECT} />);
    expect(screen.queryByRole("button", { name: "NAME" })).toBeNull();
    expect(screen.getByRole("columnheader", { name: "NAME" })).toBeTruthy();
  });

  it("sets aria-sort and the arrow mark from the spec's sort list", () => {
    const onSort = vi.fn();
    const withSpec = (dir: string | null) =>
      paneOf({ spec: { columns: [], filters: [], group: "", sort: dir ? [{ column: "NAME", dir }] : [] } });
    const { rerender } = render(<PaneTable pane={withSpec("asc")} onSort={onSort} select={NO_SELECT} />);
    let th = screen.getByRole("columnheader", { name: /NAME/ });
    expect(th.getAttribute("aria-sort")).toBe("ascending");
    expect(screen.getByTitle("өсөхөөр").textContent).toBe("↑");

    rerender(<PaneTable pane={withSpec("desc")} onSort={onSort} select={NO_SELECT} />);
    th = screen.getByRole("columnheader", { name: /NAME/ });
    expect(th.getAttribute("aria-sort")).toBe("descending");
    expect(screen.getByTitle("буурахаар").textContent).toBe("↓");

    rerender(<PaneTable pane={withSpec(null)} onSort={onSort} select={NO_SELECT} />);
    th = screen.getByRole("columnheader", { name: "NAME" });
    expect(th.hasAttribute("aria-sort")).toBe(false);
  });

  it("sends the upper-cased key for a lower-case column and reads its direction under that key", () => {
    const onSort = vi.fn();
    const headers = [header("last_name", { label: "Овог" })];
    const spec = { columns: [], filters: [], group: "", sort: [{ column: "LAST_NAME", dir: "desc" }] };
    render(<PaneTable pane={paneOf({ headers, spec })} onSort={onSort} select={NO_SELECT} />);
    fireEvent.click(screen.getByRole("button", { name: /Овог/ }));
    expect(onSort).toHaveBeenCalledWith("LAST_NAME");
    expect(screen.getByTitle("буурахаар").textContent).toBe("↓");
    expect(screen.getByRole("columnheader", { name: /Овог/ }).getAttribute("aria-sort")).toBe("descending");
  });

  it("clicking a sort header yields the column, then flips it to descending", () => {
    function Harness() {
      const [spec, setSpec] = useState<PaneSpec>({ columns: [], filters: [], sort: [], group: "" });
      const pane = paneOf({
        spec: { columns: [], filters: [], group: "", sort: spec.sort.map((item) => ({ ...item })) },
      });
      return <PaneTable pane={pane} onSort={(column) => setSpec((current) => withSort(current, column))} select={NO_SELECT} />;
    }
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "NAME" }));
    expect(screen.getByRole("columnheader", { name: /NAME/ }).getAttribute("aria-sort")).toBe("ascending");
    fireEvent.click(screen.getByRole("button", { name: /NAME/ }));
    expect(screen.getByRole("columnheader", { name: /NAME/ }).getAttribute("aria-sort")).toBe("descending");
    expect(screen.getByTitle("буурахаар").textContent).toBe("↓");
  });

  it("puts the column name as the heading's title when the label differs", () => {
    render(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={NO_SELECT} />);
    expect(screen.getByRole("columnheader", { name: /Дүн/ }).getAttribute("title")).toBe("AMOUNT");
    expect(screen.getByRole("columnheader", { name: /NAME/ }).hasAttribute("title")).toBe(false);
  });

  it("right-aligns numeric cells with tabular numbers and gives the data-label", () => {
    render(<PaneTable pane={paneOf({ rows: [[cell("Бат", { label: "Нэр" }), cell("10", { numeric: true, label: "Дүн" })]] })} onSort={vi.fn()} select={NO_SELECT} />);
    const value = screen.getByText("10");
    expect(value.className).toBe("text-right tabular-nums");
    expect(value.getAttribute("data-label")).toBe("Дүн");
    expect(screen.getByText("Бат").getAttribute("data-label")).toBe("Нэр");
  });

  it("draws 100 rows without error", () => {
    const rows = Array.from({ length: 100 }, (_, i) => [cell(`Мөр ${i}`)]);
    render(<PaneTable pane={paneOf({ headers: [header("NAME")], rows, cut: true })} onSort={vi.fn()} select={NO_SELECT} />);
    expect(screen.getAllByRole("row")).toHaveLength(101);
    expect(screen.getByText("Эхний 100 мөр.")).toBeTruthy();
  });

  it("shows a hostile cell value as text", () => {
    const { container } = render(
      <PaneTable pane={paneOf({ rows: [[cell(HOSTILE)]], headers: [header("NAME")] })} onSort={vi.fn()} select={NO_SELECT} />,
    );
    expect(screen.getByText(HOSTILE)).toBeTruthy();
    expect(container.querySelector("script")).toBeNull();
  });

  it("shows «Олдсонгүй» in one cell when there are no rows", () => {
    render(<PaneTable pane={paneOf({ rows: [] })} onSort={vi.fn()} select={NO_SELECT} />);
    const cellEl = screen.getByText("Олдсонгүй");
    expect(cellEl.tagName).toBe("TD");
    expect(cellEl.getAttribute("colspan")).toBe("3");
  });

  it("draws nothing when there are no headers", () => {
    const { container } = render(<PaneTable pane={paneOf({ headers: [] })} onSort={vi.fn()} select={NO_SELECT} />);
    expect(container.querySelector("table")).toBeNull();
  });

  describe("grouped", () => {
    const SECTIONS: WorkspacePaneOut["sections"] = [
      { title: "Алба А", count: 2, empty: false, rows: [[cell("Бат")], [cell("Дорж")]] },
      { title: "Алба Б", count: 1, empty: false, rows: [[cell("Сар")]] },
      { title: "(хоосон)", count: null, empty: true, rows: [[cell("Ган")]] },
    ];
    const grouped = paneOf({ headers: [header("NAME")], sections: SECTIONS, group_label: "Алба" });

    it("draws one tbody per section with a heading row, its count and the strip", () => {
      const { container } = render(<PaneTable pane={grouped} onSort={vi.fn()} select={NO_SELECT} />);
      expect(container.querySelectorAll("tbody")).toHaveLength(3);
      expect(screen.getByText("Алба А")).toBeTruthy();
      expect(screen.getByText("2 мөр")).toBeTruthy();
      expect(screen.getByText("1 мөр")).toBeTruthy();
      expect(screen.getByText("Алба-аар бүлэглэсэн")).toBeTruthy();
      expect(screen.getByRole("button", { name: "Бүгдийг хураах" })).toBeTruthy();
      expect(screen.getByRole("button", { name: "Бүгдийг дэлгэх" })).toBeTruthy();
    });

    it("sets data-ws-group on each section's tbody", () => {
      const { container } = render(<PaneTable pane={grouped} onSort={vi.fn()} select={NO_SELECT} />);
      const bodies = container.querySelectorAll("tbody");
      expect(bodies[0].getAttribute("data-ws-group")).toBe("Алба А");
      expect(bodies[2].getAttribute("data-ws-group-empty")).toBe("");
      expect(bodies[0].hasAttribute("data-ws-group-empty")).toBe(false);
    });

    it("omits the count when it is null and mutes an empty group", () => {
      const { container } = render(<PaneTable pane={grouped} onSort={vi.fn()} select={NO_SELECT} />);
      const emptyBody = container.querySelectorAll("tbody")[2];
      expect(emptyBody.className).toBe("ws-group-empty");
      expect(within(emptyBody as HTMLElement).queryByText(/мөр$/)).toBeNull();
      expect(container.querySelectorAll("tbody")[0].className).toBe("");
    });

    it("folds a group's rows with its toggle and keeps the heading visible", () => {
      render(<PaneTable pane={grouped} onSort={vi.fn()} select={NO_SELECT} />);
      const toggle = screen.getByRole("button", { name: /Алба А/ });
      expect(toggle.getAttribute("aria-expanded")).toBe("true");
      expect(screen.getByText("Бат")).toBeTruthy();

      fireEvent.click(toggle);
      expect(toggle.getAttribute("aria-expanded")).toBe("false");
      expect(screen.queryByText("Бат")).toBeNull();
      expect(screen.queryByText("Дорж")).toBeNull();
      expect(screen.getByText("Сар")).toBeTruthy();
    });

    it("folds all groups with «Бүгдийг хураах» and opens them with «Бүгдийг дэлгэх»", () => {
      render(<PaneTable pane={grouped} onSort={vi.fn()} select={NO_SELECT} />);
      fireEvent.click(screen.getByRole("button", { name: "Бүгдийг хураах" }));
      expect(screen.queryByText("Бат")).toBeNull();
      expect(screen.queryByText("Сар")).toBeNull();
      expect(screen.queryByText("Ган")).toBeNull();
      const toggles = screen.getAllByRole("button", { expanded: false });
      expect(toggles).toHaveLength(3);

      fireEvent.click(screen.getByRole("button", { name: "Бүгдийг дэлгэх" }));
      expect(screen.getByText("Бат")).toBeTruthy();
      expect(screen.getByText("Сар")).toBeTruthy();
      expect(screen.getByText("Ган")).toBeTruthy();
    });

    it("opens every group again when the sort, filter or group changes, but not on a page change", () => {
      const onSort = vi.fn();
      const { rerender } = render(<PaneTable pane={grouped} onSort={onSort} select={NO_SELECT} />);
      fireEvent.click(screen.getByRole("button", { name: /Алба А/ }));
      expect(screen.queryByText("Бат")).toBeNull();

      // Same sort, filter and group (only the page differs): the fold stays.
      rerender(<PaneTable pane={{ ...grouped, page: 1 }} onSort={onSort} select={NO_SELECT} />);
      expect(screen.queryByText("Бат")).toBeNull();

      // A new sort: the group that was folded is open again.
      const sorted = { ...grouped, spec: { ...grouped.spec, sort: [{ column: "NAME", dir: "asc" }] } };
      rerender(<PaneTable pane={sorted} onSort={onSort} select={NO_SELECT} />);
      expect(screen.getByText("Бат")).toBeTruthy();
      expect(screen.getByRole("button", { name: /Алба А/ }).getAttribute("aria-expanded")).toBe("true");
    });

    it("draws no strip with a single section", () => {
      render(<PaneTable pane={paneOf({ headers: [header("NAME")], sections: [SECTIONS[0]], group_label: "Алба" })} onSort={vi.fn()} select={NO_SELECT} />);
      expect(screen.queryByRole("button", { name: "Бүгдийг хураах" })).toBeNull();
    });
  });
});

describe("PaneTable host", () => {
  afterEach(() => cleanup());

  it("renders the table inside a ptable-fit host, which keeps the table in the viewport", () => {
    render(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={NO_SELECT} />);
    const table = screen.getByRole("table", { name: "Хүснэгт: сумаар шилжинэ" });
    const host = table.closest(".ptable-fit");
    expect(host).not.toBeNull();
    expect(host?.classList.contains("ws-cards")).toBe(true);
  });
});

describe("PaneTable tick column", () => {
  afterEach(() => cleanup());

  it("test_tick_column_header_box_checks_all_drawn_rows_and_is_indeterminate_for_some", () => {
    const setHeader = vi.fn();
    const { rerender } = render(
      <PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel([], { setHeader })} />,
    );
    const header = () => screen.getByRole("checkbox", { name: "Харагдаж буй мөрийг бүгдийг сонгох" }) as HTMLInputElement;
    expect(header().checked).toBe(false);
    expect(header().indeterminate).toBe(false);
    fireEvent.click(header());
    expect(setHeader).toHaveBeenLastCalledWith(true);

    rerender(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel(["r0"], { setHeader })} />);
    expect(header().indeterminate).toBe(true);
    expect(header().checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Дорж" }) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(header());
    expect(setHeader).toHaveBeenLastCalledWith(true);

    rerender(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel(["r0", "r1"], { setHeader })} />);
    expect(header().checked).toBe(true);
    expect(header().indeterminate).toBe(false);
    fireEvent.click(header());
    expect(setHeader).toHaveBeenLastCalledWith(false);
  });

  it("test_row_click_toggles_only_in_selection_mode", () => {
    const toggle = vi.fn();
    const { rerender } = render(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel([], { toggle })} />);
    fireEvent.click(screen.getByText("Дорж"));
    expect(toggle).not.toHaveBeenCalled();

    rerender(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel(["r0"], { toggle })} />);
    fireEvent.click(screen.getByText("Дорж"));
    expect(toggle).toHaveBeenLastCalledWith("r1");
    expect(toggle).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Бат").closest("tr")?.classList.contains("is-picked")).toBe(true);
    expect(screen.getByText("Дорж").closest("tr")?.classList.contains("is-picked")).toBe(false);

    // The row's own box toggles once: its click is not counted again by the row.
    fireEvent.click(screen.getByRole("checkbox", { name: "Мөр сонгох: Дорж" }));
    expect(toggle).toHaveBeenCalledTimes(2);
  });

  it("test_ticks_survive_folding_a_group", () => {
    const toggle = vi.fn();
    const setHeader = vi.fn();
    const SECTIONS: WorkspacePaneOut["sections"] = [
      { title: "Алба А", count: 2, empty: false, rows: [[cell("Бат")], [cell("Дорж")]] },
      { title: "Алба Б", count: 1, empty: false, rows: [[cell("Сар")]] },
    ];
    const grouped = paneOf({ headers: [header("NAME")], sections: SECTIONS, group_label: "Алба" });
    render(
      <PaneTable
        pane={grouped}
        onSort={vi.fn()}
        select={sel(["s0-0", "s0-1", "s1-0"], { toggle, setHeader })}
      />,
    );
    const headerBox = () => screen.getByRole("checkbox", { name: "Харагдаж буй мөрийг бүгдийг сонгох" }) as HTMLInputElement;
    expect(headerBox().checked).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /Алба А/ }));
    expect(screen.queryByText("Бат")).toBeNull();
    expect(toggle).not.toHaveBeenCalled();
    expect(setHeader).not.toHaveBeenCalled();
    // The folded rows still count in the header box.
    expect(headerBox().checked).toBe(true);
    expect(headerBox().indeterminate).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: /Алба А/ }));
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }) as HTMLInputElement).checked).toBe(true);
    expect(toggle).not.toHaveBeenCalled();
  });

  it("draws no tick column without a select prop (no box, one column less)", () => {
    const { container } = render(<PaneTable pane={paneOf({ rows: [] })} onSort={vi.fn()} />);
    expect(container.querySelectorAll('input[type="checkbox"]')).toHaveLength(0);
    expect(container.querySelector("thead th.w-10")).toBeNull();
    expect(screen.getByText("Олдсонгүй").getAttribute("colspan")).toBe("2");
  });

  it("test_phone_label_box_ticks_all_drawn_rows", () => {
    const setHeader = vi.fn();
    render(<PaneTable pane={paneOf({})} onSort={vi.fn()} select={sel([], { setHeader })} />);
    const label = screen.getByText("Бүгдийг сонгох").closest("label") as HTMLElement;
    expect(label.className).toContain("md:hidden");
    fireEvent.click(within(label).getByRole("checkbox"));
    expect(setHeader).toHaveBeenLastCalledWith(true);
  });

  it("test_no_box_on_an_empty_pane", () => {
    const { container } = render(
      <PaneTable pane={paneOf({ rows: [] })} onSort={vi.fn()} select={sel([])} />,
    );
    expect(container.querySelectorAll('input[type="checkbox"]')).toHaveLength(0);
    expect(screen.getByText("Олдсонгүй").getAttribute("colspan")).toBe("3");
  });

  it("test_hostile_cell_text_stays_text", () => {
    const { container } = render(
      <PaneTable
        pane={paneOf({ rows: [[cell(HOSTILE)]], headers: [header("NAME")] })}
        onSort={vi.fn()}
        select={sel([])}
      />,
    );
    expect(screen.getByText(HOSTILE)).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: `Мөр сонгох: ${HOSTILE}` })).toBeTruthy();
    expect(container.querySelector("script")).toBeNull();
  });

  it("names a row's box «Мөр сонгох» when its first cell is empty", () => {
    render(<PaneTable pane={paneOf({ rows: [[cell("")]], headers: [header("NAME")] })} onSort={vi.fn()} select={sel([])} />);
    expect(screen.getByRole("checkbox", { name: "Мөр сонгох" })).toBeTruthy();
  });
});
