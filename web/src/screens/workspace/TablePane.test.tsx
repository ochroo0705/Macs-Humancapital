import { useMemo, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkspacePaneOut } from "../../api/assistantWorkspace";
import { searchOf, type PaneSpec } from "./address";

// The save form's request goes through the API client; the table tests only need its POST.
const h = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: vi.fn(), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));
import { TablePane } from "./TablePane";
import { PaneTable } from "./PaneTable";

const HOSTILE = "<img src=x onerror=alert(1)>";

const BASE: WorkspacePaneOut = {
  column_options: [
    { name: "ID", label: "Дугаар" },
    { name: "NAME", label: "Нэр" },
  ],
  conditions: [],
  controls: true,
  cut: false,
  empty_note: "",
  filters: [],
  first: 0,
  group_label: "",
  has_chart: false,
  has_next: false,
  has_prev: false,
  headers: [],
  last: 0,
  page: 0,
  paging: false,
  rows: [],
  sections: [],
  spec: { columns: [], filters: [], sort: [], group: "" },
  status_line: "",
  total: 12,
  unit: "мөр",
  unusable: 0,
};

function paneOf(patch: Partial<WorkspacePaneOut>): WorkspacePaneOut {
  return { ...BASE, ...patch };
}

describe("TablePane frame", () => {
  afterEach(() => cleanup());

  it("shows the status line as a status region", () => {
    render(<TablePane pane={paneOf({ status_line: "Хүснэгт түр зогссон", controls: false })} search="" pk={7} kind="ws" onSearch={vi.fn()} />);
    expect(screen.getByRole("status").textContent).toBe("Хүснэгт түр зогссон");
  });

  it("shows the empty note and no tools when controls are off", () => {
    render(
      <TablePane
        pane={paneOf({ empty_note: "Хүснэгт хараахан хоосон байна.", controls: false })}
        search=""
        pk={7}
        kind="ws"
        onSearch={vi.fn()}
      />,
    );
    expect(screen.getByText("Хүснэгт хараахан хоосон байна.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Шүүх" })).toBeNull();
    expect(screen.queryByText(/Нийт/)).toBeNull();
  });

  it("shows the unusable-columns note", () => {
    render(<TablePane pane={paneOf({ unusable: 3 })} search="" pk={7} kind="ws" onSearch={vi.fn()} />);
    expect(screen.getByText("3 багана хүснэгтийн хэрэгслээр ашиглагдахгүй")).toBeTruthy();
  });

  it("shows the row count", () => {
    render(<TablePane pane={paneOf({ total: 12, unit: "мөр" })} search="" pk={7} kind="ws" onSearch={vi.fn()} />);
    expect(screen.getByText("Нийт 12 мөр")).toBeTruthy();
  });

  it("shows «Нийт: —» when the total is unknown (null)", () => {
    render(<TablePane pane={paneOf({ total: null })} search="" pk={7} kind="ws" onSearch={vi.fn()} />);
    expect(screen.getByText("Нийт: —")).toBeTruthy();
  });

  it("joins the conditions with a middle dot after the sr-only prefix", () => {
    const { container } = render(
      <TablePane pane={paneOf({ conditions: ["Нас > 30", "Нэр агуулсан «a»"] })} search="" pk={7} kind="ws" onSearch={vi.fn()} />,
    );
    const line = container.querySelector("[data-ws-conditions]");
    expect(line?.textContent).toBe("Хүснэгтийн нөхцөл: Нас > 30 · Нэр агуулсан «a»");
  });

  it("draws the children below the tools (the table goes there)", () => {
    render(
      <TablePane pane={paneOf({})} search="" pk={7} kind="ws" onSearch={vi.fn()}>
        <p>Хүснэгтийн мөр</p>
      </TablePane>,
    );
    expect(screen.getByText("Хүснэгтийн мөр")).toBeTruthy();
  });
});

describe("TablePane filter chips", () => {
  afterEach(() => cleanup());

  const TWO: PaneSpec = {
    columns: [],
    filters: [
      { column: "ID", op: "eq", value: "1" },
      { column: "NAME", op: "contains", value: "b" },
    ],
    sort: [],
    group: "",
  };

  function withTwo(onSearch: (spec: PaneSpec) => void) {
    return render(
      <TablePane
        pane={paneOf({
          spec: {
            columns: [],
            filters: TWO.filters.map((f) => ({ ...f })),
            sort: [],
            group: "",
          },
          filters: ["Дугаар тэнцүү «1»", "Нэр агуулсан «b»"],
        })}
        search=""
        pk={7}
        kind="ws"
        onSearch={onSearch}
      />,
    );
  }

  it("the × of a chip removes only its own filter", () => {
    const onSearch = vi.fn();
    withTwo(onSearch);
    fireEvent.click(screen.getByRole("button", { name: "Шүүлтүүрийг арилгах: Нэр агуулсан «b»" }));
    expect(onSearch).toHaveBeenCalledTimes(1);
    expect(searchOf(onSearch.mock.calls[0][0] as PaneSpec, 0)).toBe("f=ID%7Ceq%7C1&page=0");
  });

  it("the first chip's × keeps the second filter", () => {
    const onSearch = vi.fn();
    withTwo(onSearch);
    fireEvent.click(screen.getByRole("button", { name: "Шүүлтүүрийг арилгах: Дугаар тэнцүү «1»" }));
    expect(searchOf(onSearch.mock.calls[0][0] as PaneSpec, 0)).toBe("f=NAME%7Ccontains%7Cb&page=0");
  });

  it("a hostile filter label is text, never markup", () => {
    const { container } = render(
      <TablePane
        pane={paneOf({
          spec: { columns: [], filters: [{ column: "NAME", op: "eq", value: HOSTILE }], sort: [], group: "" },
          filters: [`Нэр тэнцүү «${HOSTILE}»`],
        })}
        search=""
        pk={7}
        kind="ws"
        onSearch={vi.fn()}
      />,
    );
    expect(screen.getByText(`Нэр тэнцүү «${HOSTILE}»`)).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("TablePane export links", () => {
  afterEach(() => cleanup());

  it("a workspace tab's print link uses /assistant/workspace/<pk>/print/", () => {
    render(<TablePane pane={paneOf({})} search="" pk={7} kind="ws" onSearch={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Excel" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Хэвлэх" }).getAttribute("href")).toBe("/assistant/workspace/7/print/?page=0");
  });

  it("a saved table's print link uses /assistant/saved/<pk>/print/", () => {
    render(<TablePane pane={paneOf({})} search="" pk={5} kind="saved" onSearch={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Excel" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Хэвлэх" }).getAttribute("href")).toBe("/assistant/saved/5/print/?page=0");
  });
});

describe("TablePane save form", () => {
  afterEach(() => cleanup());

  function renderPane(pane: WorkspacePaneOut, kind: "ws" | "saved", tab?: { id: number; title: string }) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <TablePane pane={pane} search="" onSearch={vi.fn()} pk={7} kind={kind} tab={tab} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  it("draws «Тайланд хадгалах» for a workspace tab with controls", () => {
    renderPane(paneOf({}), "ws", { id: 7, title: "Жилийн тайлан" });
    expect(screen.getByText("Тайланд хадгалах")).toBeTruthy();
  });

  it("hides it for an empty tab (no controls)", () => {
    renderPane(paneOf({ controls: false, empty_note: "Хүснэгт хоосон" }), "ws", { id: 7, title: "Шинэ" });
    expect(screen.queryByText("Тайланд хадгалах")).toBeNull();
  });

  it("a bare address saves the pane's effective spec, not the address", async () => {
    h.post.mockResolvedValue({
      data: { id: 44, name: "A", visibility: "shared", visibility_label: "Хамтын" },
      error: undefined,
      response: { ok: true, status: 201 },
    });
    renderPane(
      paneOf({
        spec: {
          columns: ["NAME"],
          filters: [{ column: "AGE", op: "gt", value: "30" }],
          sort: [{ column: "NAME", dir: "desc" }],
          group: "DEPT",
        },
      }),
      "ws",
      { id: 7, title: "A" },
    );
    fireEvent.click(screen.getByText("Тайланд хадгалах"));
    const form = screen.getByRole("textbox", { name: "Нэр" }).closest("form") as HTMLElement;
    fireEvent.click(within(form).getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    expect(h.post.mock.calls[0][1].body).toEqual({
      name: "A",
      visibility: "shared",
      page: "0",
      sort: ["NAME:desc"],
      f: ["AGE|gt|30"],
      cols: ["NAME"],
      group: "DEPT",
    });
  });

  it("hides it for a saved table", () => {
    renderPane(paneOf({}), "saved");
    expect(screen.queryByText("Тайланд хадгалах")).toBeNull();
  });
});

// A table pane as a page builds it: the pane is memoised on the sort, and a click on the NAME heading sorts it.
function namesPane(sorted: boolean): WorkspacePaneOut {
  const cell = (text: string) => ({ text, label: "", numeric: false, after_number: false });
  const rows = sorted ? [[cell("Дорж")], [cell("Бат")]] : [[cell("Бат")], [cell("Дорж")]];
  return paneOf({
    headers: [{ name: "NAME", label: "NAME", numeric: false, after_number: false, sortable: true, sort_dir: "" }],
    rows,
    spec: { columns: [], filters: [], group: "", sort: sorted ? [{ column: "NAME", dir: "asc" }] : [] },
  });
}

function SortingTable() {
  const [sorted, setSorted] = useState(false);
  const pane = useMemo(() => namesPane(sorted), [sorted]);
  return (
    <TablePane pane={pane} search="" pk={7} kind="ws" onSearch={vi.fn()}>
      <PaneTable pane={pane} onSort={() => setSorted((on) => !on)} />
    </TablePane>
  );
}

describe("TablePane selection", () => {
  afterEach(() => cleanup());

  it("test_sort_click_clears_the_ticks", () => {
    render(<SortingTable />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }));
    expect(screen.getByText("1 мөр сонгосон")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }) as HTMLInputElement).checked).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "NAME" }));
    expect(screen.getByRole("columnheader", { name: /NAME/ }).getAttribute("aria-sort")).toBe("ascending");
    expect(screen.queryByText("1 мөр сонгосон")).toBeNull();
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }) as HTMLInputElement).checked).toBe(false);
  });

  it("test_phone_label_ticks_every_drawn_row", () => {
    render(<SortingTable />);
    const label = screen.getByText("Бүгдийг сонгох").closest("label") as HTMLElement;
    expect(label.className).toContain("md:hidden");

    fireEvent.click(within(label).getByRole("checkbox"));
    expect(screen.getByText("2 мөр сонгосон")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Бат" }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("checkbox", { name: "Мөр сонгох: Дорж" }) as HTMLInputElement).checked).toBe(true);

    fireEvent.click(within(label).getByRole("checkbox"));
    expect(screen.queryByText(/мөр сонгосон/)).toBeNull();
  });

  it("test_zero_rows_draws_no_selection_bar", () => {
    const empty = paneOf({
      headers: [{ name: "NAME", label: "NAME", numeric: false, after_number: false, sortable: true, sort_dir: "" }],
      rows: [],
    });
    const { container } = render(
      <TablePane pane={empty} search="" pk={7} kind="ws" onSearch={vi.fn()}>
        <PaneTable pane={empty} onSort={vi.fn()} />
      </TablePane>,
    );
    expect(screen.getByText("Олдсонгүй")).toBeTruthy();
    expect(container.querySelector("[data-ws-bar]")).toBeNull();
    // Scoped to the table: the tool row has its own checkboxes.
    expect(container.querySelectorAll('table input[type="checkbox"]')).toHaveLength(0);
  });
});
