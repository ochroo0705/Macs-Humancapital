import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { ViewToggle } from "./ViewToggle";

function renderAt(path: string, view: "table" | "chart", onView = vi.fn()) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <ViewToggle view={view} onView={onView} />
    </MemoryRouter>,
  );
  return onView;
}

describe("ViewToggle", () => {
  afterEach(() => {
    cleanup();
  });

  it("test_current_view_is_picked_and_aria_current", () => {
    renderAt("/assistant/workspace/7?view=table", "table");
    const group = screen.getByRole("group", { name: "Харагдац" });
    const table = screen.getByRole("link", { name: "Хүснэгт" });
    const chart = screen.getByRole("link", { name: "График" });
    expect(group).toBeTruthy();
    expect(table.className).toContain("is-picked");
    expect(table.className).toContain("font-semibold");
    expect(table.getAttribute("aria-current")).toBe("page");
    expect(chart.className).not.toContain("is-picked");
    expect(chart.getAttribute("aria-current")).toBeNull();
  });

  it("test_click_calls_on_view_and_does_not_navigate_the_page", () => {
    const onView = renderAt("/assistant/workspace/7?sort=NAME%3Aasc&view=table", "table");
    const chart = screen.getByRole("link", { name: "График" });
    // The chart address keeps the sort and drops the view.
    expect(chart.getAttribute("href")).toBe("/assistant/workspace/7?sort=NAME%3Aasc");
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    fireEvent(chart, event);
    expect(event.defaultPrevented).toBe(true);
    expect(onView).toHaveBeenCalledWith("chart");
  });
});
