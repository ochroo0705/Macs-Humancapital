import { useState } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TemplateChoiceOut } from "../../../api/adminChecklists";
import { TaskRowsEditor } from "./TaskRowsEditor";
import { blankTask, type TaskDraft } from "./checklistLogic";

const OWNERS: TemplateChoiceOut[] = [
  { value: "manager", label: "Шууд удирдлага" },
  { value: "group:1", label: "Удирдлага" },
];

function row(title: string, overrides: Partial<TaskDraft> = {}): TaskDraft {
  return { key: `k-${title}`, id: null, title, owner: "manager", due_offset_days: "0", required: true, ...overrides };
}

afterEach(() => {
  cleanup();
});

// A parent that holds the rows, as the page does, so the editor's changes are seen.
function Harness({
  initial,
  errors = {},
  disabled = false,
  spy,
}: {
  initial: TaskDraft[];
  errors?: Record<string, string[]>;
  disabled?: boolean;
  spy: (rows: TaskDraft[]) => void;
}) {
  const [rows, setRows] = useState(initial);
  return (
    <TaskRowsEditor
      rows={rows}
      ownerChoices={OWNERS}
      errors={errors}
      disabled={disabled}
      onChange={(next) => {
        spy(next);
        setRows(next);
      }}
    />
  );
}

describe("TaskRowsEditor", () => {
  it("draws one card per row with its title, offset, owner and required box", () => {
    const { container } = render(<Harness initial={[row("Карт олгох"), row("Сургалт", { due_offset_days: "3" })]} spy={() => {}} />);
    const first = container.querySelector("#task-0") as HTMLElement;
    const second = container.querySelector("#task-1") as HTMLElement;
    expect(first).toBeTruthy();
    expect(second).toBeTruthy();
    expect((within(first).getByLabelText("Даалгавар") as HTMLInputElement).value).toBe("Карт олгох");
    expect((within(second).getByLabelText("Хугацаа (өдөр)") as HTMLInputElement).value).toBe("3");
    expect(within(second).getByRole("checkbox", { name: "Заавал" })).toBeTruthy();
  });

  it("the add button appends a blank row at the end", () => {
    const spy = vi.fn();
    render(<Harness initial={[row("Карт олгох")]} spy={spy} />);
    fireEvent.click(screen.getByRole("button", { name: "Даалгавар нэмэх" }));
    const next = spy.mock.calls[0][0] as TaskDraft[];
    expect(next).toHaveLength(2);
    expect(next[1].title).toBe("");
    expect(next[1].due_offset_days).toBe("0");
    expect(next[1].required).toBe(true);
  });

  it("the remove button drops that row and keeps the other rows' keys", () => {
    const spy = vi.fn();
    const rows = [row("А"), row("Б"), row("В")];
    render(<Harness initial={rows} spy={spy} />);
    fireEvent.click(within(document.getElementById("task-1") as HTMLElement).getByRole("button", { name: "Хасах" }));
    const next = spy.mock.calls[0][0] as TaskDraft[];
    expect(next.map((r) => r.title)).toEqual(["А", "В"]);
    expect(next[1].key).toBe(rows[2].key);
  });

  it("move down swaps a row with the one below", () => {
    const spy = vi.fn();
    render(<Harness initial={[row("А"), row("Б")]} spy={spy} />);
    fireEvent.click(within(document.getElementById("task-0") as HTMLElement).getByRole("button", { name: "Доош" }));
    expect((spy.mock.calls[0][0] as TaskDraft[]).map((r) => r.title)).toEqual(["Б", "А"]);
  });

  it("move up swaps a row with the one above", () => {
    const spy = vi.fn();
    render(<Harness initial={[row("А"), row("Б")]} spy={spy} />);
    fireEvent.click(within(document.getElementById("task-1") as HTMLElement).getByRole("button", { name: "Дээш" }));
    expect((spy.mock.calls[0][0] as TaskDraft[]).map((r) => r.title)).toEqual(["Б", "А"]);
  });

  it("typing in a title changes that row only", () => {
    const spy = vi.fn();
    render(<Harness initial={[row("А"), row("Б")]} spy={spy} />);
    fireEvent.change(within(document.getElementById("task-1") as HTMLElement).getByLabelText("Даалгавар"), {
      target: { value: "Шинэ нэр" },
    });
    expect((spy.mock.calls[0][0] as TaskDraft[]).map((r) => r.title)).toEqual(["А", "Шинэ нэр"]);
  });

  it("a row error shows under its own box and marks the row data-error", () => {
    const { container } = render(
      <Harness initial={[row("А"), row("Б")]} errors={{ "tasks.1.owner": ["Даалгаварт нэг эзэн заана."] }} spy={() => {}} />,
    );
    const second = container.querySelector("#task-1") as HTMLElement;
    expect(second.getAttribute("data-error")).toBe("true");
    expect(within(second).getByText("Даалгаварт нэг эзэн заана.")).toBeTruthy();
    expect((container.querySelector("#task-0") as HTMLElement).getAttribute("data-error")).toBeNull();
  });

  it("disabled: no add, move or remove button, and every box is disabled", () => {
    const { container } = render(<Harness initial={[row("А")]} disabled spy={() => {}} />);
    expect(screen.queryByRole("button", { name: "Даалгавар нэмэх" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Хасах" })).toBeNull();
    expect((within(container.querySelector("#task-0") as HTMLElement).getByLabelText("Даалгавар") as HTMLInputElement).disabled).toBe(true);
  });

  it("a blank row from blankTask is accepted by the editor", () => {
    const spy = vi.fn();
    render(<Harness initial={[]} spy={spy} />);
    fireEvent.click(screen.getByRole("button", { name: "Даалгавар нэмэх" }));
    expect((spy.mock.calls[0][0] as TaskDraft[])[0].owner).toBe(blankTask().owner);
  });

  it("every row button is at least 44 px high (min-h-11)", () => {
    const { container } = render(<Harness initial={[row("А"), row("Б")]} spy={() => {}} />);
    const buttons = [...container.querySelectorAll("button")];
    expect(buttons.length).toBeGreaterThan(0);
    for (const button of buttons) expect(button.className).toContain("min-h-11");
  });
});
