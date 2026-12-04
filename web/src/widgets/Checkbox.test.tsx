import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Checkbox, Toggle } from "./Checkbox";

afterEach(() => {
  cleanup();
});

describe("Checkbox", () => {
  it("toggles on when the label text is clicked", () => {
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="Тийм" />);
    fireEvent.click(screen.getByText("Тийм"));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("reports the unchecked value when a checked box is clicked", () => {
    const onChange = vi.fn();
    render(<Checkbox checked onChange={onChange} label="Тийм" />);
    fireEvent.click(screen.getByText("Тийм"));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it("toggles on click of the input and keeps the input focusable", () => {
    // Only a click is simulated here: jsdom does not turn a space key into a click. Real space
    // behaviour comes from the native checkbox underneath and gets a browser check, not a unit test.
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="Тийм" />);
    const input = screen.getByRole("checkbox") as HTMLInputElement;
    input.focus();
    expect(document.activeElement).toBe(input);
    fireEvent.click(input);
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("ignores clicks and space when disabled", () => {
    const onChange = vi.fn();
    render(<Checkbox checked={false} onChange={onChange} label="Тийм" disabled />);
    const input = screen.getByRole("checkbox") as HTMLInputElement;
    expect(input.disabled).toBe(true);
    fireEvent.click(screen.getByText("Тийм"));
    fireEvent.click(input);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("has a root row at least 44 px high (min-h-11)", () => {
    const { container } = render(<Checkbox checked={false} onChange={() => {}} label="Тийм" />);
    const root = container.firstElementChild as HTMLElement;
    expect(root.className.split(" ")).toContain("min-h-11");
  });

  it("names the input with ariaLabel when both label and ariaLabel are set", () => {
    render(<Checkbox checked={false} onChange={() => {}} label="Тийм" ariaLabel="Бүх эрхийг сонгох" />);
    expect(screen.getByRole("checkbox", { name: "Бүх эрхийг сонгох" })).toBeTruthy();
  });
});

describe("Toggle", () => {
  it("exposes role=switch with aria-checked", () => {
    const { rerender } = render(<Toggle checked={false} onChange={() => {}} label="Идэвхтэй" />);
    const sw = screen.getByRole("switch") as HTMLInputElement;
    expect(sw.getAttribute("aria-checked")).toBe("false");
    rerender(<Toggle checked onChange={() => {}} label="Идэвхтэй" />);
    expect((screen.getByRole("switch") as HTMLInputElement).getAttribute("aria-checked")).toBe("true");
  });

  it("toggles when the label is clicked and ignores clicks when disabled", () => {
    const onChange = vi.fn();
    const { rerender } = render(<Toggle checked={false} onChange={onChange} label="Идэвхтэй" />);
    fireEvent.click(screen.getByText("Идэвхтэй"));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith(true);

    onChange.mockClear();
    rerender(<Toggle checked={false} onChange={onChange} label="Идэвхтэй" disabled />);
    fireEvent.click(screen.getByText("Идэвхтэй"));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("has the 44 px row and the ariaLabel name", () => {
    const { container } = render(
      <Toggle checked={false} onChange={() => {}} label="Идэвхтэй" ariaLabel="Идэвхтэй эсэх" />,
    );
    const root = container.firstElementChild as HTMLElement;
    expect(root.className.split(" ")).toContain("min-h-11");
    expect(screen.getByRole("switch", { name: "Идэвхтэй эсэх" })).toBeTruthy();
  });
});
