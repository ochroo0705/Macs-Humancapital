import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApplyFieldOut, Row } from "./formState";
import { RowsBox } from "./RowsBox";

const TEMPLATE: ApplyFieldOut[] = [
  {
    answers_path: "education.__i__.org_name",
    choices: null,
    errors: [],
    input_type: "text",
    label: "Байгууллагын нэр",
    max_length: 200,
    name: "org_name",
    required: false,
    value: "",
  },
];

function titles(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("[data-row] p.text-base.font-semibold")).map((p) => p.textContent ?? "");
}

// A stateful host, so the add and remove buttons change the rows the way the page does.
function Host({ start, max, onAdd }: { start: number; max: number; onAdd?: () => void }) {
  const [rows, setRows] = useState<Row[]>(() => Array.from({ length: start }, () => ({ org_name: "" })));
  return (
    <RowsBox
      kind="education"
      rows={rows}
      template={TEMPLATE}
      max={max}
      label="Боловсрол"
      onAdd={() => {
        onAdd?.();
        setRows((current) => [...current, { org_name: "" }]);
      }}
      onRemove={(index) => setRows((current) => current.filter((_, i) => i !== index))}
      renderField={(index, f) => (
        <input aria-label={`${f.name} ${index + 1}`} defaultValue="" />
      )}
    />
  );
}

afterEach(cleanup);

describe("RowsBox", () => {
  it("RowsBox adds with the next index, renumbers titles after a removal and hides add at the cap", () => {
    const onAdd = vi.fn();
    const { container } = render(<Host start={2} max={3} onAdd={onAdd} />);
    expect(titles(container)).toEqual(["Боловсрол 1", "Боловсрол 2"]);
    const removes = screen.getAllByRole("button", { name: /^Устгах/ });
    expect(removes.length).toBe(2);

    fireEvent.click(screen.getByRole("button", { name: "+ Боловсрол нэмэх" }));
    expect(onAdd).toHaveBeenCalledTimes(1);
    expect(titles(container)).toEqual(["Боловсрол 1", "Боловсрол 2", "Боловсрол 3"]);
    // At the cap the add button is gone.
    expect(screen.queryByRole("button", { name: "+ Боловсрол нэмэх" })).toBeNull();

    // Removing the first row renumbers the rest from 1.
    fireEvent.click(screen.getAllByRole("button", { name: /^Устгах/ })[0]);
    expect(titles(container)).toEqual(["Боловсрол 1", "Боловсрол 2"]);
    expect(screen.getByRole("button", { name: "+ Боловсрол нэмэх" })).toBeTruthy();
  });

  it("each remove button names its row for a screen reader and keeps the visible text", () => {
    render(<Host start={2} max={3} />);
    const remove = screen.getByRole("button", { name: "Устгах: Боловсрол 2" });
    expect(remove.textContent).toBe("Устгах");
  });

  it("a new row gets focus on its first input", () => {
    const { container } = render(<Host start={1} max={3} />);
    fireEvent.click(screen.getByRole("button", { name: "+ Боловсрол нэмэх" }));
    const rows = container.querySelectorAll("[data-row]");
    const first = rows[rows.length - 1].querySelector("input") as HTMLInputElement;
    expect(document.activeElement).toBe(first);
  });

  it("calls onRemove with the row index", () => {
    const onRemove = vi.fn();
    render(
      <RowsBox
        kind="family"
        rows={[{}, {}]}
        template={TEMPLATE}
        max={20}
        label="Гэр бүлийн гишүүн"
        onAdd={() => {}}
        onRemove={onRemove}
        renderField={() => null}
      />,
    );
    fireEvent.click(screen.getAllByRole("button", { name: /^Устгах/ })[1]);
    expect(onRemove).toHaveBeenCalledWith(1);
    expect(screen.getByRole("button", { name: "+ Гэр бүлийн гишүүн нэмэх" })).toBeTruthy();
  });
});
