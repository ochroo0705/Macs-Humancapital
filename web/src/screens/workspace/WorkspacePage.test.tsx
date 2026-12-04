import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router";
import type { WorkspaceChartOut, WorkspacePaneOut } from "../../api/assistantWorkspace";
import { WorkspacePage } from "./WorkspacePage";
import { confirm } from "../../widgets/confirm";
import { resetChartLibraryForTests } from "../reports/layouts/ChartLayout";

// The API client is replaced by a stub that answers by path, so the real hooks run (as CataloguePage.test.tsx).
const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: (...args: unknown[]) => h.post(...args) },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

vi.mock("../../widgets/confirm", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../widgets/confirm")>();
  return { ...actual, confirm: vi.fn() };
});

// A test-only seam: the real ChatHistory, with a button in front of it that calls its onToggleExpanded (the page's own
// toggle is built in Task 9, so this is the only way for a test to expand the dock).
vi.mock("./ChatHistory", async (importOriginal) => {
  const { createElement, Fragment } = await import("react");
  const actual = await importOriginal<typeof import("./ChatHistory")>();
  type Props = Parameters<typeof actual.ChatHistory>[0];
  return {
    ...actual,
    ChatHistory: (props: Props) =>
      createElement(
        Fragment,
        null,
        createElement("button", { type: "button", "aria-label": "test expand", onClick: props.onToggleExpanded }),
        createElement(actual.ChatHistory, props),
      ),
  };
});

// The ECharts modules are replaced (the chart view draws through ChartFigure); no canvas is needed.
const echarts = vi.hoisted(() => {
  const instance = { setOption: vi.fn(), on: vi.fn(), resize: vi.fn(), dispose: vi.fn() };
  return { instance, init: vi.fn(() => instance), use: vi.fn() };
});
vi.mock("echarts/core", () => ({ init: echarts.init, use: echarts.use }));
vi.mock("echarts/charts", () => ({ BarChart: {}, LineChart: {}, PieChart: {} }));
vi.mock("echarts/components", () => ({
  GridComponent: {},
  TooltipComponent: {},
  LegendComponent: {},
  ToolboxComponent: {},
}));
vi.mock("echarts/renderers", () => ({ SVGRenderer: {} }));

const HOSTILE = "<img src=x onerror=alert(1)>";

const LIST = {
  max_tabs: 20,
  newest_id: 7,
  tabs: [
    { id: 6, title: "Эхний" },
    { id: 7, title: HOSTILE },
  ],
};

const TAB = {
  id: 7,
  title: HOSTILE,
  chat: {
    can_undo: false,
    chips: [],
    messages: [{ role: "user", text: "Бүлэглэ" }],
    sql: "SELECT 1",
    verified: false,
    verify_id: null,
    version_count: 1,
  },
};

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function fail(status: number, code?: string) {
  return {
    data: undefined,
    error: { form_errors: [], field_errors: {}, code },
    response: { ok: false, status },
  };
}

// A promise that never settles: the query stays in its loading state.
const NEVER = new Promise(() => {});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/assistant/workspace/:pk?" element={<WorkspacePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("WorkspacePage", () => {
  beforeEach(() => {
    h.get.mockReset();
  });
  afterEach(() => cleanup());

  it("shows the loading text while the list and the tab load", () => {
    h.get.mockImplementation(() => NEVER);
    renderAt("/assistant/workspace/7/");
    expect(screen.getAllByText("Хүснэгт ачаалж байна…").length).toBeGreaterThan(0);
  });

  it("never shows the default title before the tab title is known, and leaves the document title alone", () => {
    h.get.mockImplementation(() => NEVER);
    document.title = "before";
    renderAt("/assistant/workspace/7/");
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe("Хүснэгт ачаалж байна…");
    expect(heading.textContent).not.toBe("Асуулт, хүснэгт");
    expect(document.title).toBe("before");
  });

  it("uses the list row's title for the heading while the tab is still loading", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      return NEVER;
    });
    renderAt("/assistant/workspace/6/");
    await screen.findByRole("link", { name: "Эхний" });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Эхний");
  });

  it("still renders an open tab when the tab list request fails", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(fail(500));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      return NEVER;
    });
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Бүлэглэ")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(HOSTILE);
    expect(screen.queryByText("Мэдээлэл ачаалж чадсангүй.")).toBeNull();
  });

  it("opens the newest tab on the bare address and shows the strip and the chat", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      return NEVER;
    });
    renderAt("/assistant/workspace/");
    expect(await screen.findByText("Бүлэглэ")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Эхний" }).hasAttribute("aria-current")).toBe(false);
    expect(screen.getByRole("link", { name: HOSTILE }).getAttribute("aria-current")).toBe("page");
  });

  it("shows the no-tab text with the new-tab button, and no close or menu control, when the viewer has no tab", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") {
        return Promise.resolve(ok({ max_tabs: 20, newest_id: null, tabs: [] }));
      }
      return NEVER;
    });
    renderAt("/assistant/workspace/");
    expect(await screen.findByText("Хүснэгт алга. «Шинэ» дээр дарж эхлээрэй.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Шинэ хүснэгт" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Хаах/ })).toBeNull();
    expect(screen.queryByText("Үйлдэл ▾")).toBeNull();
    expect(document.querySelectorAll("button:not([data-ws-dock-grip])").length).toBe(1);
  });

  it("after a rename the strip and the heading show the new title", async () => {
    let title = HOSTILE;
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") {
        return Promise.resolve(ok({ ...LIST, tabs: [LIST.tabs[0], { id: 7, title }] }));
      }
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok({ ...TAB, title }));
      return NEVER;
    });
    h.post.mockImplementation(() => {
      title = "Шинэ нэр";
      return Promise.resolve(ok({ id: 7, title }));
    });
    renderAt("/assistant/workspace/7/");
    await screen.findByText("Бүлэглэ");
    fireEvent.click(screen.getByText("Үйлдэл ▾"));
    fireEvent.change(screen.getByLabelText("Нэр өөрчлөх"), { target: { value: "Шинэ нэр" } });
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Шинэ нэр"));
    expect(screen.getByRole("link", { name: "Шинэ нэр" }).getAttribute("aria-current")).toBe("page");
    expect(screen.queryByText(HOSTILE)).toBeNull();
  });

  it("renders a hostile title as text in the heading", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      return NEVER;
    });
    const { container } = renderAt("/assistant/workspace/7/");
    await screen.findByText("Бүлэглэ");
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.textContent).toBe(HOSTILE);
    expect(heading.getAttribute("title")).toBe(HOSTILE);
    expect(container.querySelector("img")).toBeNull();
  });

  it("shows the not-found page when the workspace is off (404 workspace_off)", async () => {
    h.get.mockImplementation(() => Promise.resolve(fail(404, "workspace_off")));
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(screen.queryByTestId("workspace-page")).toBeNull();
  });

  it("shows the not-found page for a tab that is not the viewer's", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(fail(404));
      return NEVER;
    });
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });
});

describe("WorkspacePage closing the open tab", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
    vi.mocked(confirm).mockReset();
  });
  afterEach(() => cleanup());

  it("moves to next_id without reading the closed tab or its pane again", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    const NEXT = { id: 6, title: "Эхний", chat: TAB.chat };
    h.get.mockImplementation((path: string, init?: { params?: { path?: { pk?: number } } }) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") {
        return Promise.resolve(ok(init?.params?.path?.pk === 6 ? NEXT : TAB));
      }
      return NEVER;
    });
    h.post.mockResolvedValue(ok({ text: "closed", next_id: 6 }));
    renderAt("/assistant/workspace/7/");
    await screen.findByText("Бүлэглэ");

    const readsBeforeClose = h.get.mock.calls.length;
    fireEvent.click(screen.getByText("Үйлдэл ▾"));
    fireEvent.click(screen.getByRole("button", { name: "Хүснэгтийг хаах" }));

    await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Эхний"));
    const later = h.get.mock.calls.slice(readsBeforeClose);
    const closedTabReads = later.filter(
      ([path, init]) =>
        (path === "/api/v1/assistant/workspace/tabs/{pk}" || path === PANE_PATH) &&
        (init as { params?: { path?: { pk?: number } } } | undefined)?.params?.path?.pk === 7,
    );
    expect(closedTabReads).toHaveLength(0);
    expect(screen.queryByText("Хуудас олдсонгүй")).toBeNull();
  });
});

// A pane with one sortable column, as the server returns it (the fields the page and table read).
const PANE_PATH = "/api/v1/assistant/workspace/tabs/{pk}/table";

function paneWith(name: string, sort: WorkspacePaneOut["spec"]["sort"]): WorkspacePaneOut {
  return {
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
    headers: [{ name: "NAME", label: "NAME", numeric: false, after_number: false, sortable: true, sort_dir: "" }],
    last: 1,
    page: 0,
    paging: false,
    rows: [[{ text: name, label: "", numeric: false, after_number: false }]],
    sections: [],
    spec: { columns: [], filters: [], sort, group: "" },
    status_line: "",
    total: 1,
    unit: "мөр",
    unusable: 0,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

// A button outside the routes that moves the router to `to`, as a link inside the page would.
function GoTo({ to }: { to: string }) {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate(to)}>
      go
    </button>
  );
}

function renderWithGo(path: string, to: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <GoTo to={to} />
        <Routes>
          <Route path="/assistant/workspace/:pk?" element={<WorkspacePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("WorkspacePage while a new address loads", () => {
  beforeEach(() => {
    h.get.mockReset();
  });
  afterEach(() => cleanup());

  it("keeps the old rows drawn, dimmed and busy, until a sort's answer comes", async () => {
    const second = deferred<unknown>();
    let paneCalls = 0;
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      if (path === PANE_PATH) {
        paneCalls += 1;
        return paneCalls === 1 ? Promise.resolve(ok(paneWith("Бат", []))) : second.promise;
      }
      return NEVER;
    });
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Бат")).toBeTruthy();
    const section = document.getElementById("ws-table-pane") as HTMLElement;
    expect(section.getAttribute("aria-busy")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "NAME" }));
    await waitFor(() => expect(section.getAttribute("aria-busy")).toBe("true"));
    expect(section.className).toContain("opacity-60");
    expect(screen.getByText("Бат")).toBeTruthy();
    expect(screen.queryByText("Хүснэгт ачаалж байна…")).toBeNull();

    second.resolve(ok(paneWith("Дорж", [{ column: "NAME", dir: "asc" }])));
    expect(await screen.findByText("Дорж")).toBeTruthy();
    expect(screen.queryByText("Бат")).toBeNull();
    expect(section.getAttribute("aria-busy")).toBe("false");
    expect(section.className).not.toContain("opacity-60");
  });

  it("does not show the previous tab's rows when another tab is opened", async () => {
    const other = deferred<unknown>();
    h.get.mockImplementation((path: string, init?: { params?: { path?: { pk?: number } } }) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      if (path === PANE_PATH) {
        return init?.params?.path?.pk === 6 ? Promise.resolve(ok(paneWith("Бат", []))) : other.promise;
      }
      return NEVER;
    });
    renderWithGo("/assistant/workspace/6/", "/assistant/workspace/7/");
    expect(await screen.findByText("Бат")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "go" }));
    await waitFor(() => expect(screen.queryByText("Бат")).toBeNull());
    expect(screen.getAllByText("Хүснэгт ачаалж байна…").length).toBeGreaterThan(0);

    other.resolve(ok(paneWith("Ган", [])));
    expect(await screen.findByText("Ган")).toBeTruthy();
    expect(screen.queryByText("Бат")).toBeNull();
  });
});

// The chart route's path, and a chart answer: one value column of two categories.
const CHART_PATH = "/api/v1/assistant/workspace/tabs/{pk}/chart";

function chartOut(overrides: Partial<WorkspaceChartOut> = {}): WorkspaceChartOut {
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

// The pane's address as the server read it (the query serializer hands the raw string over).
function paneCalls(): string[] {
  return h.get.mock.calls
    .filter(([path]) => path === PANE_PATH)
    .map(([, init]) => (init as { querySerializer: () => string }).querySerializer());
}

function chartCalls(): number {
  return h.get.mock.calls.filter(([path]) => path === CHART_PATH).length;
}

// The routes of a tab with a chart: the list, the tab, the pane (with has_chart) and the chart answer.
function stubWithChart(pane: WorkspacePaneOut, chart: WorkspaceChartOut | "never") {
  h.get.mockImplementation((path: string) => {
    if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
    if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
    if (path === PANE_PATH) return Promise.resolve(ok(pane));
    if (path === CHART_PATH) return chart === "never" ? NEVER : Promise.resolve(ok(chart));
    return NEVER;
  });
}

function withChart(overrides: Partial<WorkspacePaneOut> = {}): WorkspacePaneOut {
  return { ...paneWith("Бат", []), has_chart: true, ...overrides };
}

// The table's tools: a column picker, paging with a next page (the pager and the tick column draw from these).
const WITH_TOOLS: Partial<WorkspacePaneOut> = {
  column_options: [{ name: "NAME", label: "Нэр" }],
  paging: true,
  has_next: true,
};

describe("WorkspacePage chat dock", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.post.mockReset();
  });
  afterEach(() => cleanup());

  function mockTab() {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      return NEVER;
    });
  }

  it("test_chat_is_the_dock_with_the_grip", async () => {
    mockTab();
    renderAt("/assistant/workspace/7/");
    await screen.findByText("Бүлэглэ");
    const dock = document.getElementById("ws-chat-pane") as HTMLElement;
    expect(dock.tagName).toBe("ASIDE");
    expect(dock.getAttribute("aria-label")).toBe("Чат");
    expect(dock.querySelector("button[data-ws-dock-grip]")).not.toBeNull();
    expect(dock.hasAttribute("data-expanded")).toBe(false);
  });

  it("test_changing_the_tab_collapses_the_history", async () => {
    // The dock is expanded through the test seam (see the ChatHistory mock), then the tab changes: it must collapse.
    mockTab();
    // A test-only button moves the router to tab 6 (a click on the strip's link does not navigate under jsdom here).
    function Jump() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate("/assistant/workspace/6/")}>
          перейти
        </button>
      );
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/assistant/workspace/7/"]}>
          <Routes>
            <Route
              path="/assistant/workspace/:pk?"
              element={
                <>
                  <WorkspacePage />
                  <Jump />
                </>
              }
            />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText("Бүлэглэ");
    fireEvent.click(screen.getByRole("button", { name: "test expand" }));
    const expandedDock = document.getElementById("ws-chat-pane") as HTMLElement;
    expect(expandedDock.hasAttribute("data-expanded")).toBe(true);
    expect(expandedDock.querySelector("[role='log']")?.classList.contains("max-h-72")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "перейти" }));
    await waitFor(() => expect(screen.getByRole("link", { name: "Эхний" }).getAttribute("aria-current")).toBe("page"));
    const dock = document.getElementById("ws-chat-pane") as HTMLElement;
    expect(dock.hasAttribute("data-expanded")).toBe(false);
    await waitFor(() => expect(dock.querySelector("[role='log']")).not.toBeNull());
    expect(dock.querySelector("[role='log']")?.classList.contains("max-h-24")).toBe(true);
  });

  it("test_ask_still_works_inside_the_dock", async () => {
    mockTab();
    h.post.mockReturnValue(new Promise(() => {}));
    renderAt("/assistant/workspace/7/");
    await screen.findByText("Бүлэглэ");
    const dock = document.getElementById("ws-chat-pane") as HTMLElement;
    fireEvent.change(within(dock).getByLabelText("Асуулт бичих"), { target: { value: "Нас нэм" } });
    fireEvent.click(within(dock).getByRole("button", { name: "Илгээх" }));
    await waitFor(() => expect(h.post).toHaveBeenCalledTimes(1));
    const [path, init] = h.post.mock.calls[0];
    expect(path).toBe("/api/v1/assistant/workspace/tabs/{pk}/ask");
    expect(init.body).toEqual({ q: "Нас нэм" });
  });
});

describe("WorkspacePage dock space under the table", () => {
  const savedInnerHeight = window.innerHeight;

  beforeEach(() => {
    h.get.mockReset();
    Object.defineProperty(window, "innerHeight", { configurable: true, value: 800 });
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      if (path === PANE_PATH) return Promise.resolve(ok(paneWith("Нэр", [])));
      return NEVER;
    });
  });
  afterEach(() => {
    cleanup();
    Object.defineProperty(window, "innerHeight", { configurable: true, value: savedInnerHeight });
  });

  // The dock's rect is a stub (jsdom has no layout); the window's resize makes the page refit the frame.
  function placeDock(top: number, bottom: number) {
    const dock = document.getElementById("ws-chat-pane") as HTMLElement;
    dock.getBoundingClientRect = () =>
      ({ top, bottom, left: 0, right: 0, width: 0, height: bottom - top, x: 0, y: top, toJSON() {} }) as DOMRect;
    window.dispatchEvent(new Event("resize"));
  }

  it("pads the real table frame by the dock's height plus 16 px while the dock sits at the bottom, and 0px once it is moved up", async () => {
    renderAt("/assistant/workspace/7/");
    await waitFor(() => expect(document.querySelector("#ws-table-pane .ptable-fit")).not.toBeNull());
    const frame = document.querySelector("#ws-table-pane .ptable-fit") as HTMLElement;

    // Dock from 600 to 780 in an 800 px window: ceil(800 - 600 + 16) = 216.
    placeDock(600, 780);
    expect(frame.style.paddingBottom).toBe("216px");

    // Dock moved up to 300..500: the frame needs no space under it.
    placeDock(300, 500);
    expect(frame.style.paddingBottom).toBe("0px");
  });

  it("in the chart view the table slot gets the dock space, since no table frame is drawn", async () => {
    resetChartLibraryForTests();
    stubWithChart(withChart(WITH_TOOLS), chartOut());
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByRole("img", { name: "График: Нийлбэр" })).toBeTruthy();
    expect(document.querySelector("#ws-table-pane .ptable-fit")).toBeNull();
    const slot = document.getElementById("ws-table-pane") as HTMLElement;

    // Dock from 600 to 780 in an 800 px window: ceil(800 - 600 + 16) = 216.
    placeDock(600, 780);
    expect(slot.style.paddingBottom).toBe("216px");
  });

  it("toggling from the chart to the table refits the new frame although the pane data is the same object", async () => {
    resetChartLibraryForTests();
    // The first pane read answers; the table's read (a new address) waits. The page keeps the previous pane as its data
    // meanwhile, so the frame that mounts is the only change.
    let paneReads = 0;
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      if (path === PANE_PATH) {
        paneReads += 1;
        return paneReads === 1 ? Promise.resolve(ok(withChart(WITH_TOOLS))) : NEVER;
      }
      if (path === CHART_PATH) return Promise.resolve(ok(chartOut()));
      return NEVER;
    });
    renderAt("/assistant/workspace/7/");
    // The toggle is read after the chart is drawn: the loading view and the drawn view hold different toggle elements.
    expect(await screen.findByRole("img", { name: "График: Нийлбэр" })).toBeTruthy();
    placeDock(600, 780);

    const group = screen.getByRole("group", { name: "Харагдац" });
    fireEvent.click(within(group).getByRole("link", { name: "Хүснэгт" }));
    await waitFor(() => expect(document.querySelector("#ws-table-pane .ptable-fit")).not.toBeNull());
    const frame = document.querySelector("#ws-table-pane .ptable-fit") as HTMLElement;
    expect(frame.style.paddingBottom).toBe("216px");
  });
});

describe("WorkspacePage chart view", () => {
  beforeEach(() => {
    h.get.mockReset();
    resetChartLibraryForTests();
    echarts.init.mockClear();
  });
  afterEach(() => cleanup());

  it("test_chart_is_default_when_the_tab_has_one", async () => {
    stubWithChart(withChart(WITH_TOOLS), chartOut());
    renderAt("/assistant/workspace/7/");
    const group = await screen.findByRole("group", { name: "Харагдац" });
    const chart = within(group).getByRole("link", { name: "График" });
    expect(chart.getAttribute("aria-current")).toBe("page");
    expect(await screen.findByRole("img", { name: "График: Нийлбэр" })).toBeTruthy();
    expect(screen.getByRole("table")).toBeTruthy();
    // The table's tools belong to the table view only: none of them is drawn in the chart view.
    expect(screen.queryByText("Нийт 1 мөр")).toBeNull();
    expect(screen.queryByText("Багана сонгох")).toBeNull();
    expect(screen.queryByRole("link", { name: "Excel" })).toBeNull();
    expect(screen.queryByText("Excel")).toBeNull();
    expect(screen.queryByText("Хэвлэх")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Хуудас" })).toBeNull();
    expect(document.querySelector(".selection-bar")).toBeNull();
    expect(chartCalls()).toBe(1);
  });

  it("the table view draws the same tools the chart view leaves out (positive control)", async () => {
    stubWithChart(withChart(WITH_TOOLS), "never");
    renderAt("/assistant/workspace/7/?view=table");
    expect(await screen.findByText("Бат")).toBeTruthy();
    expect(screen.getByText("Багана сонгох")).toBeTruthy();
    expect(screen.getByText("Excel")).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Хуудас" })).toBeTruthy();
    expect(screen.getAllByRole("checkbox").length).toBeGreaterThan(0);
  });

  it("test_chart_loading_shows_the_toggle_and_the_loading_text", async () => {
    stubWithChart(withChart(WITH_TOOLS), "never");
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("График ачаалж байна…")).toBeTruthy();
    const group = screen.getByRole("group", { name: "Харагдац" });
    expect(within(group).getByRole("link", { name: "График" }).getAttribute("aria-current")).toBe("page");
    expect(screen.queryByRole("img", { name: /График/ })).toBeNull();
    expect(screen.queryByText("Багана сонгох")).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Хуудас" })).toBeNull();
    expect(echarts.init).not.toHaveBeenCalled();
  });

  it("test_chart_error_shows_the_load_failed_text_with_the_toggle", async () => {
    h.get.mockImplementation((path: string) => {
      if (path === "/api/v1/assistant/workspace") return Promise.resolve(ok(LIST));
      if (path === "/api/v1/assistant/workspace/tabs/{pk}") return Promise.resolve(ok(TAB));
      if (path === PANE_PATH) return Promise.resolve(ok(withChart(WITH_TOOLS)));
      // A 403 is not retried (the query retries 5xx up to three times, which would outlast the wait).
      if (path === CHART_PATH) return Promise.resolve(fail(403));
      return NEVER;
    });
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Мэдээлэл ачаалж чадсангүй.")).toBeTruthy();
    const group = screen.getByRole("group", { name: "Харагдац" });
    expect(within(group).getByRole("link", { name: "График" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /График/ })).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("hostile labels and value label are text in the figure name and the table", async () => {
    stubWithChart(
      withChart(),
      chartOut({
        category: HOSTILE,
        heads: [HOSTILE],
        lines: [{ label: HOSTILE, cells: ["1"] }],
        chart: {
          kind: "bar",
          labels: [HOSTILE],
          values: [1],
          money: false,
          percent: false,
          value_label: HOSTILE,
          series: [],
          hrefs: [""],
        },
      }),
    );
    const { container } = renderAt("/assistant/workspace/7/");
    expect(await screen.findByRole("img", { name: `График: ${HOSTILE}` })).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    // Only the pane counts: the heading and the tab strip also show the hostile tab title.
    const pane = within(document.getElementById("ws-table-pane") as HTMLElement);
    expect(pane.getAllByText(HOSTILE).map((el) => el.tagName)).toEqual(["TH", "TH", "TD"]);
  });

  it("test_view_table_shows_the_table_and_the_toggle", async () => {
    stubWithChart(withChart(), "never");
    renderAt("/assistant/workspace/7/?view=table");
    expect(await screen.findByText("Бат")).toBeTruthy();
    const group = screen.getByRole("group", { name: "Харагдац" });
    expect(within(group).getByRole("link", { name: "Хүснэгт" }).getAttribute("aria-current")).toBe("page");
    expect(chartCalls()).toBe(0);
  });

  it("test_has_chart_false_from_the_chart_route_shows_the_table_without_a_toggle", async () => {
    stubWithChart(
      withChart(),
      chartOut({ has_chart: false, chart: null, heads: [], lines: [], status_line: "" }),
    );
    renderAt("/assistant/workspace/7/");
    expect(await screen.findByText("Бат")).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Харагдац" })).toBeNull();
    expect(screen.queryByRole("img", { name: /График/ })).toBeNull();
  });

  it("test_chart_refusal_line_shows_with_the_toggle", async () => {
    stubWithChart(
      withChart(),
      chartOut({ chart: null, heads: [], lines: [], status_line: "Энэ хүснэгтэд график байхгүй." }),
    );
    renderAt("/assistant/workspace/7/");
    const line = await screen.findByRole("status");
    expect(line.textContent).toBe("Энэ хүснэгтэд график байхгүй.");
    expect(screen.getByRole("group", { name: "Харагдац" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /График/ })).toBeNull();
    expect(screen.queryByText("Энэ үр дүнгээс график гаргах боломжгүй.")).toBeNull();
  });

  it("test_sort_from_the_table_view_keeps_view_table", async () => {
    stubWithChart(withChart(), "never");
    renderAt("/assistant/workspace/7/?view=table");
    fireEvent.click(await screen.findByRole("button", { name: "NAME" }));
    await waitFor(() => expect(paneCalls().some((raw) => raw.includes("sort=NAME%3Aasc"))).toBe(true));
    expect(paneCalls()).toContain("sort=NAME%3Aasc&page=0&view=table");
  });

  it("test_chart_is_not_requested_in_table_view", async () => {
    stubWithChart(withChart(), "never");
    renderAt("/assistant/workspace/7/?view=table");
    expect(await screen.findByText("Бат")).toBeTruthy();
    expect(chartCalls()).toBe(0);
  });

  it("the chart toggle keeps the other parameters and moves to the table", async () => {
    stubWithChart(withChart(), chartOut());
    renderAt("/assistant/workspace/7/?sort=NAME%3Aasc&page=0");
    const group = await screen.findByRole("group", { name: "Харагдац" });
    fireEvent.click(within(group).getByRole("link", { name: "Хүснэгт" }));
    expect(await screen.findByText("Бат")).toBeTruthy();
    expect(paneCalls().some((raw) => raw.includes("view=table"))).toBe(true);
  });
});
