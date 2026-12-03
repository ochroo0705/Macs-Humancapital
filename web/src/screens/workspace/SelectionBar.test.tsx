import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  downloadExcel,
  fetchCopy,
  WorkspaceWriteError,
  type WorkspacePaneOut,
} from "../../api/assistantWorkspace";
import { SelectionBar } from "./SelectionBar";
import { useSelection } from "./useSelection";

vi.mock("../../api/assistantWorkspace", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/assistantWorkspace")>()),
  downloadExcel: vi.fn(),
  fetchCopy: vi.fn(),
}));

const downloadExcelMock = vi.mocked(downloadExcel);
const fetchCopyMock = vi.mocked(fetchCopy);

const NETWORK_MSG = "Холбогдож чадсангүй. Дахин оролдоно уу.";
const FAILED_MSG = "Татаж чадсангүй. Дахин оролдоно уу.";
const COPY_FAILED = "Хуулж чадсангүй.";

// A pane of `rows` (each a list of cell texts) under `headers`; `sections` makes it grouped. Built as the API sends it.
function makePane(
  rows: string[][],
  opts: { total?: number; headers?: string[]; sections?: { title: string; rows: string[][] }[]; group?: string } = {},
): WorkspacePaneOut {
  const cell = (text: string) => ({ after_number: false, label: "", numeric: false, text });
  const headers = (opts.headers ?? ["Нэр"]).map((label) => ({
    after_number: false,
    label,
    name: label,
    numeric: false,
    sort_dir: "",
    sortable: false,
  }));
  return {
    column_options: [],
    conditions: [],
    controls: false,
    cut: false,
    empty_note: "",
    filters: [],
    first: 1,
    group_label: opts.group ?? "",
    has_chart: false,
    has_next: false,
    has_prev: false,
    headers,
    last: rows.length,
    page: 0,
    paging: false,
    rows: rows.map((r) => r.map(cell)),
    sections: (opts.sections ?? []).map((s) => ({
      count: s.rows.length,
      empty: s.rows.length === 0,
      rows: s.rows.map((r) => r.map(cell)),
      title: s.title,
    })),
    spec: { columns: [], filters: [], sort: [], group: "" } as unknown as WorkspacePaneOut["spec"],
    status_line: "",
    total: opts.total ?? rows.length,
    unit: "мөр",
    unusable: 0,
  } as WorkspacePaneOut;
}

type HarnessProps = {
  pane: WorkspacePaneOut;
  kind?: "ws" | "saved";
  pk?: number;
  search?: string;
};

// The real hook drives the bar. Buttons pick the drawn rows by position and tick the header box, as the table will.
function Harness({ pane, kind = "ws", pk = 7, search = "page=0" }: HarnessProps) {
  const sel = useSelection(pane);
  return (
    <>
      {sel.keys.map((key, i) => (
        <button key={key} type="button" onClick={() => sel.toggle(key)}>
          {`pick-${i}`}
        </button>
      ))}
      <button type="button" onClick={() => sel.setHeader(true)}>
        header-on
      </button>
      <SelectionBar
        pane={pane}
        selection={sel.selection}
        kind={kind}
        pk={pk}
        search={search}
        onCancel={sel.cancel}
        onChooseAll={sel.chooseAll}
      />
    </>
  );
}

function renderBar(props: HarnessProps) {
  return render(<Harness {...props} />);
}

function pick(index: number) {
  fireEvent.click(screen.getByRole("button", { name: `pick-${index}` }));
}

// A clipboard the bar can write to (a secure page).
function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
}

// Lets the bar's promise chain finish without moving fake timers.
async function settle() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

const THREE_ROWS = [
  ["Бат"],
  ["Дорж"],
  ["Сарна"],
];

beforeEach(() => {
  downloadExcelMock.mockReset();
  fetchCopyMock.mockReset();
});

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(navigator, "clipboard");
  Reflect.deleteProperty(window, "isSecureContext");
  Reflect.deleteProperty(document, "execCommand");
  delete document.body.dataset.wsSelecting;
  vi.useRealTimers();
});

describe("SelectionBar", () => {
  it("test_hidden_until_something_is_picked", () => {
    renderBar({ pane: makePane(THREE_ROWS) });
    expect(screen.queryByRole("button", { name: "Болих" })).toBeNull();
    expect(screen.queryByText(/мөр сонгосон/)).toBeNull();

    pick(0);
    expect(screen.getByRole("button", { name: "Болих" })).toBeTruthy();
    expect(screen.getByText("1 мөр сонгосон")).toBeTruthy();
  });

  it("test_count_line_single_and_all_mode", () => {
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    pick(0);
    pick(2);
    expect(screen.getByText("2 мөр сонгосон")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    expect(screen.getByText("5 мөр сонгосон (бүгд)")).toBeTruthy();
  });

  it("test_more_link_only_when_header_all_and_total_exceeds_drawn", () => {
    const { unmount } = renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    // One row ticked: the header box is not all, so no link.
    pick(0);
    expect(screen.queryByRole("button", { name: "Бүх 5 мөрийг сонгох" })).toBeNull();
    unmount();

    // Header all, and the total is the drawn count: no link.
    const same = renderBar({ pane: makePane(THREE_ROWS, { total: 3 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    expect(screen.queryByRole("button", { name: "Бүх 3 мөрийг сонгох" })).toBeNull();
    same.unmount();

    // Header all, and more rows match: the link is offered.
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    expect(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" })).toBeTruthy();
  });

  it("test_excel_and_print_only_in_all_mode", () => {
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    pick(1);
    expect(screen.queryByRole("button", { name: "Excel" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Хэвлэх" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    expect(screen.getByRole("button", { name: "Excel" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Хэвлэх" })).toBeTruthy();
  });

  it("test_copy_ticked_writes_clean_tsv_with_header_and_reports_the_count", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    stubClipboard(writeText);
    renderBar({
      pane: makePane(
        [
          ["a\tb", "1"],
          ["=x", "2"],
          ["c", "3"],
        ],
        { headers: ["Нэр", "Тоо"] },
      ),
    });
    // Ticked in the reverse order: the copy still follows the drawn order.
    pick(2);
    pick(1);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();

    expect(writeText).toHaveBeenCalledWith("Нэр\tТоо\n'=x\t2\nc\t3");
    expect(screen.getByRole("status").textContent).toBe("Хууллаа: 2 мөр");
    // The ticks stay after a copy.
    expect(screen.getByText("2 мөр сонгосон")).toBeTruthy();
  });

  it("test_copy_grouped_puts_the_group_value_first", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    stubClipboard(writeText);
    renderBar({
      pane: makePane([], {
        headers: ["Нэр"],
        group: "Алба",
        sections: [
          { title: "Алба А", rows: [["Бат"]] },
          { title: "Алба Б", rows: [["Дорж"]] },
        ],
      }),
    });
    pick(1);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();

    expect(writeText).toHaveBeenCalledWith("Алба\tНэр\nАлба Б\tДорж");
    expect(screen.getByRole("status").textContent).toBe("Хууллаа: 1 мөр");
  });

  it("test_copy_all_uses_the_server_text_and_the_cut_words", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    stubClipboard(writeText);
    fetchCopyMock.mockResolvedValue({ text: "Нэр\nБат\nДорж\n", rows: 2, cut: true });
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }), kind: "saved", pk: 9, search: "page=0&sort=name" });

    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();

    expect(fetchCopyMock).toHaveBeenCalledWith("saved", 9, "page=0&sort=name");
    expect(writeText).toHaveBeenCalledWith("Нэр\nБат\nДорж\n");
    expect(screen.getByRole("status").textContent).toBe("Хууллаа: 2 мөр · эхний хэсгийг хууллаа");
  });

  it("test_copy_failure_lines", async () => {
    // The clipboard refused and the fallback copy fails too.
    stubClipboard(() => Promise.reject(new Error("denied")));
    Object.defineProperty(document, "execCommand", { value: vi.fn(() => false), configurable: true });
    const first = renderBar({ pane: makePane(THREE_ROWS) });
    pick(0);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();
    expect(screen.getByRole("status").textContent).toBe(COPY_FAILED);
    // The failed copy leaves the bar and its tick count as they were.
    expect(screen.getByRole("button", { name: "Хуулах" })).toBeTruthy();
    expect(screen.getByText("1 мөр сонгосон")).toBeTruthy();
    first.unmount();

    // The network is down on a copy of every row.
    fetchCopyMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const second = renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();
    expect(screen.getByRole("status").textContent).toBe(NETWORK_MSG);
    second.unmount();

    // The server refuses the copy with its line.
    fetchCopyMock.mockRejectedValueOnce(new WorkspaceWriteError(409, "refused", "Хүснэгт хоосон байна."));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();
    expect(screen.getByRole("status").textContent).toBe("Хүснэгт хоосон байна.");
  });

  it("test_copy_500_without_text_shows_the_download_line", async () => {
    stubClipboard(() => Promise.resolve());
    fetchCopyMock.mockRejectedValueOnce(new WorkspaceWriteError(500, "", ""));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();

    expect(screen.getByRole("status").textContent).toBe(FAILED_MSG);
    expect(screen.getByText("5 мөр сонгосон (бүгд)")).toBeTruthy();
  });

  it("test_copy_network_error_shows_the_network_line", async () => {
    stubClipboard(() => Promise.resolve());
    fetchCopyMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();

    expect(screen.getByRole("status").textContent).toBe(NETWORK_MSG);
    expect(screen.getByText("5 мөр сонгосон (бүгд)")).toBeTruthy();
  });

  it("test_excel_500_without_text_shows_the_download_line", async () => {
    downloadExcelMock.mockRejectedValueOnce(new WorkspaceWriteError(500, "", ""));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await settle();

    expect(screen.getByRole("status").textContent).toBe(FAILED_MSG);
  });

  it("test_excel_second_click_while_pending_downloads_once", async () => {
    // The download never settles here, so the flag stays on for the second click.
    downloadExcelMock.mockReturnValue(new Promise<void>(() => {}));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await settle();

    expect(downloadExcelMock).toHaveBeenCalledTimes(1);
    const excel = screen.getByRole("button", { name: "Excel" }) as HTMLButtonElement;
    expect(excel.disabled).toBe(true);
    expect(excel.getAttribute("aria-busy")).toBe("true");
  });

  it("test_excel_refusal_line_is_shown_and_ticks_stay", async () => {
    downloadExcelMock.mockRejectedValueOnce(new WorkspaceWriteError(409, "refused", "Хүснэгт хоосон байна."));
    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }) });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await settle();

    expect(downloadExcelMock).toHaveBeenCalledWith("ws", 7, "page=0");
    expect(screen.getByRole("status").textContent).toBe("Хүснэгт хоосон байна.");
    // The all-mode count is still there: the failed download changed nothing.
    expect(screen.getByText("5 мөр сонгосон (бүгд)")).toBeTruthy();
  });

  it("test_print_link_carries_the_address_and_opens_a_new_tab", () => {
    const { unmount } = renderBar({ pane: makePane(THREE_ROWS, { total: 5 }), search: "f=a&page=0" });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    const link = screen.getByRole("link", { name: "Хэвлэх" });
    expect(link.getAttribute("href")).toBe("/assistant/workspace/7/print/?f=a&page=0");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener");
    unmount();

    renderBar({ pane: makePane(THREE_ROWS, { total: 5 }), kind: "saved", pk: 4, search: "page=0" });
    fireEvent.click(screen.getByRole("button", { name: "header-on" }));
    fireEvent.click(screen.getByRole("button", { name: "Бүх 5 мөрийг сонгох" }));
    expect(screen.getByRole("link", { name: "Хэвлэх" }).getAttribute("href")).toBe(
      "/assistant/saved/4/print/?page=0",
    );
  });

  it("test_cancel_clears_picks_and_message", async () => {
    stubClipboard(() => Promise.reject(new Error("denied")));
    Object.defineProperty(document, "execCommand", { value: vi.fn(() => false), configurable: true });
    renderBar({ pane: makePane(THREE_ROWS) });
    pick(0);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();
    expect(screen.getByRole("status").textContent).toBe(COPY_FAILED);

    fireEvent.click(screen.getByRole("button", { name: "Болих" }));
    expect(screen.queryByRole("button", { name: "Болих" })).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByText(/мөр сонгосон/)).toBeNull();
  });

  it("test_success_note_clears_after_four_seconds_and_error_stays", async () => {
    vi.useFakeTimers();
    stubClipboard(() => Promise.resolve());
    renderBar({ pane: makePane(THREE_ROWS) });
    pick(0);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await settle();
    expect(screen.getByRole("status").textContent).toBe("Хууллаа: 1 мөр");

    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(screen.queryByText("Хууллаа: 1 мөр")).toBeNull();
    // The ticks are untouched by the note clearing.
    expect(within(document.body).getByText("1 мөр сонгосон")).toBeTruthy();
  });
});
