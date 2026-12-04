import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { downloadExcel, WorkspaceWriteError } from "../../api/assistantWorkspace";
import { cleared, searchOf, type PaneSpec } from "./address";
import { ToolRow } from "./ToolRow";

vi.mock("../../api/assistantWorkspace", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/assistantWorkspace")>()),
  downloadExcel: vi.fn(),
}));

const COLUMNS = [
  { name: "ID", label: "Дугаар" },
  { name: "NAME", label: "Нэр" },
  { name: "AGE", label: "Нас" },
];

const EMPTY: PaneSpec = cleared();

function setup(spec: PaneSpec = EMPTY, kind: "ws" | "saved" = "ws", pk = 7) {
  const onSearch = vi.fn();
  const view = render(
    <ToolRow spec={spec} columns={COLUMNS} kind={kind} pk={pk} onSearch={onSearch} />,
  );
  return { onSearch, ...view };
}

// The query the page would write for the spec handed to onSearch (page 0, as the page does).
function queryOf(call: unknown[]): string {
  return searchOf(call[0] as PaneSpec, 0);
}

describe("ToolRow filter form", () => {
  afterEach(() => cleanup());

  it("writes the filter with the chosen column, operator and value", () => {
    const { onSearch } = setup();
    fireEvent.change(screen.getByLabelText("Шүүлтүүр: багана"), { target: { value: "NAME" } });
    fireEvent.change(screen.getByLabelText("Нөхцөл"), { target: { value: "eq" } });
    fireEvent.change(screen.getByLabelText("Утга"), { target: { value: "a|b" } });
    fireEvent.click(screen.getByRole("button", { name: "Шүүх" }));
    expect(onSearch).toHaveBeenCalledTimes(1);
    expect(queryOf(onSearch.mock.calls[0])).toBe("f=NAME%7Ceq%7Ca%7Cb&page=0");
  });

  it("the default operator is «агуулсан» (contains)", () => {
    const { onSearch } = setup();
    fireEvent.change(screen.getByLabelText("Шүүлтүүр: багана"), { target: { value: "ID" } });
    fireEvent.change(screen.getByLabelText("Утга"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Шүүх" }));
    expect(queryOf(onSearch.mock.calls[0])).toBe("f=ID%7Ccontains%7C5&page=0");
  });

  it("lists the operators in the Django order", () => {
    setup();
    const ops = within(screen.getByLabelText("Нөхцөл")).getAllByRole("option").map((o) => o.textContent);
    expect(ops).toEqual(["агуулсан", "тэнцүү", "их", "бага", "хоосон", "хоосон биш"]);
  });

  it("an empty column does nothing", () => {
    const { onSearch } = setup();
    fireEvent.change(screen.getByLabelText("Утга"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Шүүх" }));
    expect(onSearch).not.toHaveBeenCalled();
  });
});

describe("ToolRow column picker", () => {
  afterEach(() => cleanup());

  it("with no columns in the spec, every column box is checked", () => {
    const { container } = setup();
    const boxes = Array.from(container.querySelectorAll<HTMLInputElement>('input[name="cols"]'));
    expect(boxes.map((b) => b.checked)).toEqual([true, true, true]);
  });

  it("saves the checked columns in the table's order", () => {
    const { onSearch, container } = setup();
    const box = container.querySelector<HTMLInputElement>('input[name="cols"][value="NAME"]');
    if (!box) throw new Error("no box for NAME");
    fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Хадгалах" }));
    expect(queryOf(onSearch.mock.calls[0])).toBe("cols=ID%2CAGE&page=0");
  });
});

describe("ToolRow group form", () => {
  afterEach(() => cleanup());

  it("groups by the chosen column", () => {
    const { onSearch } = setup();
    fireEvent.change(screen.getByLabelText("Бүлэглэх багана"), { target: { value: "AGE" } });
    fireEvent.click(screen.getByRole("button", { name: "Бүлэглэх" }));
    expect(queryOf(onSearch.mock.calls[0])).toBe("group=AGE&page=0");
  });

  it("«Бүлэглэхгүй» removes the grouping", () => {
    const { onSearch } = setup({ ...EMPTY, group: "AGE" });
    fireEvent.change(screen.getByLabelText("Бүлэглэх багана"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Бүлэглэх" }));
    expect(queryOf(onSearch.mock.calls[0])).toBe("page=0");
  });
});

describe("ToolRow export links and reset", () => {
  beforeEach(() => {
    vi.mocked(downloadExcel).mockReset();
    vi.mocked(downloadExcel).mockResolvedValue(undefined);
  });
  afterEach(() => cleanup());

  it("test_excel_button_downloads_for_the_spec_with_page_zero", async () => {
    setup({ ...EMPTY, filters: [{ column: "NAME", op: "contains", value: "a&b" }] });
    expect(screen.queryByRole("link", { name: "Excel" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() =>
      expect(downloadExcel).toHaveBeenCalledWith("ws", 7, "f=NAME%7Ccontains%7Ca%26b&page=0"),
    );
    expect(downloadExcel).toHaveBeenCalledTimes(1);
  });

  it("test_excel_refusal_line_is_shown", async () => {
    const LINE = "Хэт олон мөр байна.";
    vi.mocked(downloadExcel).mockRejectedValueOnce(new WorkspaceWriteError(409, "refused", LINE));
    const { container } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    const shown = await screen.findByText(LINE);
    expect(shown.closest("[aria-live]")).not.toBeNull();

    // A generic failure shows the download line; the next click clears the note first.
    vi.mocked(downloadExcel).mockRejectedValueOnce(new Error("network"));
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    expect(await screen.findByText("Татаж чадсангүй. Дахин оролдоно уу.")).toBeTruthy();
    expect(screen.queryByText(LINE)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(container.textContent).not.toContain("Татаж чадсангүй"));
  });

  it("test_print_link_goes_to_the_react_route_with_the_same_query", () => {
    setup({ ...EMPTY, filters: [{ column: "NAME", op: "contains", value: "a&b" }] });
    const print = screen.getByRole("link", { name: "Хэвлэх" });
    expect(print.getAttribute("href")).toBe("/assistant/workspace/7/print/?f=NAME%7Ccontains%7Ca%26b&page=0");
    expect(print.getAttribute("target")).toBe("_blank");
    expect(print.getAttribute("rel")).toBe("noopener");
  });

  it("test_excel_refusal_note_clears_on_a_spec_change", async () => {
    const LINE = "Хэт олон мөр байна.";
    vi.mocked(downloadExcel).mockRejectedValueOnce(new WorkspaceWriteError(409, "refused", LINE));
    const { rerender, onSearch } = setup();
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    expect(await screen.findByText(LINE)).toBeTruthy();

    rerender(
      <ToolRow
        spec={{ ...EMPTY, sort: [{ column: "NAME", dir: "asc" }] }}
        columns={COLUMNS}
        kind="ws"
        pk={7}
        onSearch={onSearch}
      />,
    );
    expect(screen.queryByText(LINE)).toBeNull();
  });

  it("test_excel_button_is_disabled_while_a_download_is_pending", async () => {
    let finish: () => void = () => {};
    vi.mocked(downloadExcel).mockReturnValueOnce(new Promise<void>((resolve) => (finish = resolve)));
    setup();
    const button = screen.getByRole("button", { name: "Excel" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(downloadExcel).toHaveBeenCalledTimes(1);
    expect(button.hasAttribute("disabled")).toBe(true);
    expect(button.getAttribute("aria-busy")).toBe("true");

    finish();
    await waitFor(() => expect(button.hasAttribute("disabled")).toBe(false));
    expect(button.getAttribute("aria-busy")).toBe("false");
  });

  it("test_saved_kind_uses_the_saved_route", async () => {
    setup(EMPTY, "saved", 5);
    fireEvent.click(screen.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(downloadExcel).toHaveBeenCalledWith("saved", 5, "page=0"));
    expect(screen.getByRole("link", { name: "Хэвлэх" }).getAttribute("href")).toBe("/assistant/saved/5/print/?page=0");
  });

  it("the reset button is hidden when the spec has no tool", () => {
    setup(EMPTY);
    expect(screen.queryByRole("button", { name: "Бүгдийг арилгах" })).toBeNull();
  });

  it("the reset button shows when a tool is set, and clears everything", () => {
    const { onSearch } = setup({ ...EMPTY, group: "AGE" });
    const reset = screen.getByRole("button", { name: "Бүгдийг арилгах" });
    expect(reset.getAttribute("title")).toBe("Бүгдийг арилгах: шүүлтүүр, эрэмбэ, багана, бүлэглэлт");
    fireEvent.click(reset);
    expect(queryOf(onSearch.mock.calls[0])).toBe("page=0");
  });

  it("does not draw the save-to-report, chart or selection controls", () => {
    setup();
    expect(screen.queryByText("Тайланд хадгалах")).toBeNull();
  });
});
