import "../../api/testSupport";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { WorkspaceChartOut } from "../../api/assistantWorkspace";
import { resetChartLibraryForTests } from "../reports/layouts/ChartLayout";
import { ChartPane } from "./ChartPane";

// The ECharts modules are replaced, as ChartLayout.test.tsx does: the drawing is a spy, no canvas is needed.
const mocks = vi.hoisted(() => {
  const instance = { setOption: vi.fn(), on: vi.fn(), resize: vi.fn(), dispose: vi.fn() };
  return { instance, init: vi.fn(() => instance), use: vi.fn() };
});

vi.mock("echarts/core", () => ({ init: mocks.init, use: mocks.use }));
vi.mock("echarts/charts", () => ({ BarChart: {}, LineChart: {}, PieChart: {} }));
vi.mock("echarts/components", () => ({
  GridComponent: {},
  TooltipComponent: {},
  LegendComponent: {},
  ToolboxComponent: {},
}));
vi.mock("echarts/renderers", () => ({ SVGRenderer: {} }));

const HOSTILE = '<img src=x onerror=alert(1)>"><script>';
const FIGURE_NAME = "График: Нийлбэр";

// A chart of one value column: two categories, a plain total.
function single(overrides: Partial<WorkspaceChartOut> = {}): WorkspaceChartOut {
  return {
    category: "Алба",
    chart: {
      kind: "bar",
      labels: ["Санхүү", "Ажил"],
      values: [3000, 1000],
      money: false,
      percent: false,
      value_label: "Нийлбэр",
      series: [],
      hrefs: ["", ""],
    },
    has_chart: true,
    heads: ["Нийлбэр"],
    lines: [
      { label: "Санхүү", cells: ["3,000"] },
      { label: "Ажил", cells: ["1,000"] },
    ],
    status_line: "",
    ...overrides,
  };
}

// A chart of two series: a column per head.
function series(): WorkspaceChartOut {
  return single({
    chart: {
      kind: "line",
      labels: ["2025", "2026"],
      values: [],
      money: false,
      percent: false,
      value_label: "Тоо",
      series: [
        { label: "Эрэгтэй", values: [4, 5] },
        { label: "Эмэгтэй", values: [6, null] },
      ],
      hrefs: ["", ""],
    },
    category: "Он",
    heads: ["Эрэгтэй", "Эмэгтэй"],
    lines: [
      { label: "2025", cells: ["4", "6"] },
      { label: "2026", cells: ["5", "—"] },
    ],
  });
}

describe("ChartPane", () => {
  beforeEach(() => {
    resetChartLibraryForTests();
    mocks.init.mockClear();
    mocks.use.mockClear();
  });

  afterEach(() => {
    cleanup();
  });

  it("test_draws_the_figure_with_the_aria_label_and_the_numbers_table", async () => {
    render(<ChartPane chart={single()} />);
    expect(screen.getByRole("img", { name: FIGURE_NAME })).toBeTruthy();
    await waitFor(() => expect(mocks.init).toHaveBeenCalled());
    const table = screen.getByRole("table");
    const headers = table.querySelectorAll("thead th");
    expect(headers[0].textContent).toBe("Алба");
    expect(headers[1].textContent).toBe("Нийлбэр");
    expect(headers[1].className).toContain("text-right");
    const rows = table.querySelectorAll("tbody tr");
    expect(rows).toHaveLength(2);
    expect(rows[0].querySelectorAll("td")[0].textContent).toBe("Санхүү");
    const cell = rows[0].querySelectorAll("td")[1];
    expect(cell.textContent).toBe("3,000");
    expect(cell.className).toContain("tabular-nums");
    expect(cell.className).toContain("text-right");
  });

  it("test_series_chart_has_a_column_per_head", () => {
    render(<ChartPane chart={series()} />);
    const headers = screen.getByRole("table").querySelectorAll("thead th");
    expect(Array.from(headers).map((th) => th.textContent)).toEqual(["Он", "Эрэгтэй", "Эмэгтэй"]);
    const rows = screen.getByRole("table").querySelectorAll("tbody tr");
    expect(rows[1].querySelectorAll("td")).toHaveLength(3);
    expect(rows[1].querySelectorAll("td")[2].textContent).toBe("—");
  });

  it("test_no_chart_and_no_line_says_it_cannot_be_drawn", () => {
    render(<ChartPane chart={single({ chart: null, has_chart: false, heads: [], lines: [], status_line: "" })} />);
    expect(screen.getByText("Энэ үр дүнгээс график гаргах боломжгүй.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(mocks.init).not.toHaveBeenCalled();
  });

  it("test_a_hostile_label_is_text_in_the_table", () => {
    const chart = single({
      category: HOSTILE,
      heads: [HOSTILE],
      lines: [{ label: HOSTILE, cells: ["1"] }],
    });
    const { container } = render(<ChartPane chart={chart} />);
    // The category and the head are table headings; the row label is a plain cell. All three are text.
    expect(screen.getAllByText(HOSTILE).map((el) => el.tagName)).toEqual(["TH", "TH", "TD"]);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("test_failed_library_shows_the_failed_note_and_keeps_the_table", async () => {
    mocks.use.mockImplementationOnce(() => {
      throw new Error("library unavailable");
    });
    render(<ChartPane chart={single()} />);
    expect(await screen.findByText("График ачаалж чадсангүй. Доорх хүснэгтээс харна уу.")).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
  });
});
