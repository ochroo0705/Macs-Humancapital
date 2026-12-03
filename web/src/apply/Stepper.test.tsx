import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Stepper } from "./Stepper";

afterEach(cleanup);

describe("Stepper", () => {
  it("Stepper hides back on the first step and next on the last", () => {
    const onBack = vi.fn();
    const onNext = vi.fn();
    const { rerender, container } = render(
      <Stepper step={1} total={4} status="" onBack={onBack} onNext={onNext} />,
    );
    expect(screen.getByText("1 / 4")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Өмнөх" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Дараах" }));
    expect(onNext).toHaveBeenCalledTimes(1);

    rerender(<Stepper step={2} total={4} status="" onBack={onBack} onNext={onNext} />);
    fireEvent.click(screen.getByRole("button", { name: "Өмнөх" }));
    expect(onBack).toHaveBeenCalledTimes(1);

    rerender(<Stepper step={4} total={4} status="" onBack={onBack} onNext={onNext} />);
    expect(screen.getByText("4 / 4")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Өмнөх" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Дараах" })).toBeNull();
    expect(container.querySelector("[role='status']")).toBeTruthy();
  });

  it("shows the status line in a polite live region", () => {
    render(<Stepper step={2} total={4} status="Хадгалсан" onBack={() => {}} onNext={() => {}} />);
    const status = screen.getByRole("status");
    expect(status.getAttribute("aria-live")).toBe("polite");
    expect(status.textContent).toBe("Хадгалсан");
  });
});
