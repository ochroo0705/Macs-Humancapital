import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OrdersMock } from "./OrdersMock";
import { orderFormLabels, orderRows, ordersMockLabels } from "./sampleData";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("OrdersMock (interactive hero demo)", () => {
  it("is one image when it is not interactive, and a group with working controls when it is", () => {
    const { container, rerender } = render(<OrdersMock />);
    expect(container.querySelector('[role="img"]')).toBeTruthy();
    expect(screen.queryByRole("button", { name: ordersMockLabels.newButton })).toBeNull();

    rerender(<OrdersMock interactive />);
    expect(container.querySelector('[role="img"]')).toBeNull();
    expect(screen.getByRole("button", { name: ordersMockLabels.newButton })).toBeTruthy();
  });

  it("opens a two-field form from the new button", () => {
    render(<OrdersMock interactive />);
    const button = screen.getByRole("button", { name: ordersMockLabels.newButton });
    expect(button.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByLabelText(orderFormLabels.person)).toBeTruthy();
    expect(screen.getByLabelText(orderFormLabels.type)).toBeTruthy();
  });

  it("adds a registered order on submit, selects it, and marks it signed a moment later", () => {
    const { container } = render(<OrdersMock interactive />);
    fireEvent.click(screen.getByRole("button", { name: ordersMockLabels.newButton }));
    fireEvent.change(screen.getByLabelText(orderFormLabels.type), { target: { value: "Албан тушаал сольсон" } });
    fireEvent.click(screen.getByRole("button", { name: orderFormLabels.submit }));

    const rows = container.querySelectorAll('[data-anim="order-row"]');
    expect(rows.length).toBe(orderRows.length + 1);
    const created = rows[0];
    expect(created.textContent).toContain("0147");
    expect(created.className).toContain("mock-orders-row--selected");
    expect(created.querySelector('[data-status="pending"]')).toBeTruthy();
    expect(container.querySelector(".mock-orders-seal--waiting")).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(1500);
    });
    expect(container.querySelector('.mock-orders-row--new [data-status="approved"]')).toBeTruthy();
    expect(container.querySelector(".mock-orders-seal--waiting")).toBeNull();
  });

  it("never grows past six rows", () => {
    const { container } = render(<OrdersMock interactive />);
    for (let i = 0; i < 4; i += 1) {
      fireEvent.click(screen.getByRole("button", { name: ordersMockLabels.newButton }));
      fireEvent.click(screen.getByRole("button", { name: orderFormLabels.submit }));
    }
    expect(container.querySelectorAll('[data-anim="order-row"]').length).toBe(6);
  });
});
