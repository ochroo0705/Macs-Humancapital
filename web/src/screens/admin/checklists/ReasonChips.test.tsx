import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReasonChips } from "./ReasonChips";

// The reason choices of the chosen kind only (the page passes visibleReasons); ticks come back in the choices' order.
const CHOICES: [string, string][] = [
  ["resign", "Өөрөө гарах"],
  ["contract_end", "Гэрээ дуусах"],
  ["dismissed", "Халагдах"],
];
const HINT = "Хоосон бол энэ төрлийн бүх тохиолдолд ашиглана.";

afterEach(() => {
  cleanup();
});

describe("ReasonChips", () => {
  it("draws one tick box per choice, ticked where the value holds it", () => {
    render(<ReasonChips choices={CHOICES} value={["contract_end"]} onChange={() => {}} />);
    expect((screen.getByRole("checkbox", { name: "Өөрөө гарах" }) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: "Гэрээ дуусах" }) as HTMLInputElement).checked).toBe(true);
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
  });

  it("ticking a choice adds it in the order of the choices", () => {
    const onChange = vi.fn();
    render(<ReasonChips choices={CHOICES} value={["dismissed"]} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Өөрөө гарах" }));
    expect(onChange).toHaveBeenCalledWith(["resign", "dismissed"]);
  });

  it("unticking a choice removes it and keeps the rest", () => {
    const onChange = vi.fn();
    render(<ReasonChips choices={CHOICES} value={["resign", "dismissed"]} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Өөрөө гарах" }));
    expect(onChange).toHaveBeenCalledWith(["dismissed"]);
  });

  it("shows the empty hint only while nothing is ticked", () => {
    const { rerender } = render(<ReasonChips choices={CHOICES} value={[]} onChange={() => {}} />);
    expect(screen.getByText(HINT)).toBeTruthy();
    rerender(<ReasonChips choices={CHOICES} value={["resign"]} onChange={() => {}} />);
    expect(screen.queryByText(HINT)).toBeNull();
  });

  it("disabled boxes ignore clicks", () => {
    const onChange = vi.fn();
    render(<ReasonChips choices={CHOICES} value={[]} onChange={onChange} disabled />);
    const box = screen.getByRole("checkbox", { name: "Халагдах" }) as HTMLInputElement;
    expect(box.disabled).toBe(true);
    fireEvent.click(box);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("every tick row is at least 44 px high (min-h-11)", () => {
    render(<ReasonChips choices={CHOICES} value={[]} onChange={() => {}} />);
    const row = screen.getByRole("checkbox", { name: "Өөрөө гарах" }).closest("label");
    expect(row?.className).toContain("min-h-11");
  });
});
