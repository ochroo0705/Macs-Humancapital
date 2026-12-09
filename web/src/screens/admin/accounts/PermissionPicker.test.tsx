import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PermCardOut } from "../../../api/adminAccounts";
import { PermissionPicker } from "./PermissionPicker";

const SEARCH_DELAY = 150;

const CARDS: PermCardOut[] = [
  {
    label: "Ажилтан",
    items: [
      { id: 1, label: "Ажилтны мэдээлэл харах", help: "" },
      { id: 2, label: "Цалингийн мэдээлэл", help: "" },
      { id: 3, label: "Ажилтан устгах", help: "" },
    ],
  },
  {
    label: "Тайлан",
    items: [
      { id: 4, label: "Тайлан харах", help: "" },
      { id: 5, label: "Тайлан татах", help: "" },
      { id: 6, label: "Цалин тайлан", help: "" },
    ],
  },
];

function renderPicker(props: Partial<Parameters<typeof PermissionPicker>[0]> = {}) {
  const onChange = vi.fn();
  const utils = render(<PermissionPicker cards={CARDS} ticked={[]} onChange={onChange} {...props} />);
  return { ...utils, onChange };
}

function search(text: string) {
  fireEvent.change(screen.getByLabelText("Эрх хайх"), { target: { value: text } });
  act(() => vi.advanceTimersByTime(SEARCH_DELAY));
}

function box(name: string): HTMLInputElement {
  return screen.getByRole("checkbox", { name }) as HTMLInputElement;
}

describe("PermissionPicker help text", () => {
  afterEach(() => cleanup());

  it("shows the one-line help under a permission that has one, and nothing for one without", () => {
    const cards: PermCardOut[] = [
      {
        label: "Ажилтан",
        items: [
          { id: 1, label: "Цалин харах", help: "Цалин, даатгалыг харах." },
          { id: 2, label: "Тайлан харах", help: "" },
        ],
      },
    ];
    render(<PermissionPicker cards={cards} ticked={[]} onChange={vi.fn()} />);
    expect(screen.getByText("Цалин, даатгалыг харах.")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: /Цалин харах/ })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Тайлан харах" })).toBeTruthy();
  });
});

describe("PermissionPicker", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("the search filters the items after 150 ms and shows the empty line for no match, keeping the ticks", () => {
    const { onChange } = renderPicker({ ticked: [2] });
    fireEvent.change(screen.getByLabelText("Эрх хайх"), { target: { value: "цал" } });
    act(() => vi.advanceTimersByTime(SEARCH_DELAY - 1));
    expect(screen.getByText("Ажилтны мэдээлэл харах")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.queryByText("Ажилтны мэдээлэл харах")).toBeNull();
    expect(screen.getByText("Цалингийн мэдээлэл")).toBeTruthy();
    expect(screen.getByText("Цалин тайлан")).toBeTruthy();

    search("zzz");
    expect(screen.getByText("Эрх олдсонгүй.")).toBeTruthy();
    expect(screen.queryByRole("checkbox", { name: "Цалингийн мэдээлэл" })).toBeNull();

    search("");
    expect(box("Цалингийн мэдээлэл").checked).toBe(true);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("the card button ticks only the items the search shows", () => {
    const { onChange } = renderPicker();
    search("цал");
    fireEvent.click(screen.getByRole("button", { name: "Бүгдийг сонгох — Ажилтан" }));
    expect(onChange).toHaveBeenCalledWith([2]);
  });

  it("the card button keeps the ticks of items the search hides", () => {
    const { onChange } = renderPicker({ ticked: [1, 2, 3] });
    search("цал");
    fireEvent.click(screen.getByRole("button", { name: "Бүгдийг арилгах — Ажилтан" }));
    expect(onChange).toHaveBeenCalledWith([1, 3]);
  });

  it("the card button is disabled when every shown item of its card is locked", () => {
    renderPicker({ locked: new Map([[1, ["Админ"]]]) });
    search("Ажилтны");
    const button = screen.getByRole("button", { name: "Бүгдийг арилгах — Ажилтан" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it("each card heading shows checked/total", () => {
    renderPicker({ ticked: [2] });
    expect(screen.getByText("1/3")).toBeTruthy();
    expect(screen.getByText("0/3")).toBeTruthy();
  });

  it("a locked box is checked, disabled and titled with its role", () => {
    renderPicker({ locked: new Map([[1, ["Админ"]]]) });
    const item = box("Ажилтны мэдээлэл харах");
    expect(item.checked).toBe(true);
    expect(item.disabled).toBe(true);
    expect(screen.getByTitle("Админ бүлгээс")).toBeTruthy();
    expect(screen.queryByText("+ шууд")).toBeNull();
  });

  it("a locked and directly ticked box shows the direct tag and keeps its id in ticked", () => {
    const { onChange } = renderPicker({ ticked: [1], locked: new Map([[1, ["Админ"]]]) });
    expect(screen.getByText("+ шууд")).toBeTruthy();
    fireEvent.click(box("Цалингийн мэдээлэл"));
    expect(onChange).toHaveBeenCalledWith([1, 2]);
  });

  it("clicking a locked row calls no onChange", () => {
    const { onChange } = renderPicker({ locked: new Map([[1, ["Админ"]]]) });
    const row = screen.getByText("Ажилтны мэдээлэл харах").closest("label") as HTMLElement;
    fireEvent.click(row);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("onChange gets the ids sorted", () => {
    const { onChange } = renderPicker({ ticked: [5, 3] });
    fireEvent.click(box("Ажилтны мэдээлэл харах"));
    expect(onChange).toHaveBeenCalledWith([1, 3, 5]);
  });

  it("announces the shown count in a polite live region", () => {
    renderPicker();
    search("цал");
    const live = screen.getByRole("status");
    expect(live.getAttribute("aria-live")).toBe("polite");
    expect(live.textContent).toBe("Харуулж буй эрх: 2");
  });
});
