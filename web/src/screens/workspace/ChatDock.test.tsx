import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ChatDock } from "./ChatDock";

const GRIP_LABEL =
  "Чатыг зөөх. Сумаар шилжүүлнэ, Shift ба сумаар хэмжээг өөрчилнө, Home дарвал анхны байрлал руу буцна.";
const GRIP_TITLE = "Чатыг зөөх (давхар товшвол анхны байрлал)";

describe("ChatDock", () => {
  afterEach(() => cleanup());

  it("test_renders_the_grip_with_its_label_and_five_handles", () => {
    const { container } = render(
      <ChatDock expanded={false}>
        <p>log</p>
      </ChatDock>,
    );
    const grip = screen.getByRole("button", { name: GRIP_LABEL });
    expect(grip.hasAttribute("data-ws-dock-grip")).toBe(true);
    expect(grip.getAttribute("title")).toBe(GRIP_TITLE);
    expect(grip.getAttribute("type")).toBe("button");
    const handles = Array.from(container.querySelectorAll("[data-ws-dock-resize]"));
    expect(handles.map((el) => el.getAttribute("data-ws-dock-resize"))).toEqual(["n", "w", "e", "nw", "ne"]);
    handles.forEach((el) => expect(el.getAttribute("aria-hidden")).toBe("true"));
  });

  it("test_expanded_sets_data_expanded", () => {
    const { rerender } = render(
      <ChatDock expanded>
        <p>log</p>
      </ChatDock>,
    );
    const dock = screen.getByRole("complementary", { name: "Чат" });
    expect(dock.getAttribute("id")).toBe("ws-chat-pane");
    expect(dock.hasAttribute("data-expanded")).toBe(true);
    rerender(
      <ChatDock expanded={false}>
        <p>log</p>
      </ChatDock>,
    );
    expect(dock.hasAttribute("data-expanded")).toBe(false);
  });

  it("test_children_are_inside_the_dock_and_print_hidden", () => {
    render(
      <ChatDock expanded={false}>
        <p>log text</p>
      </ChatDock>,
    );
    const dock = screen.getByRole("complementary", { name: "Чат" });
    expect(dock.contains(screen.getByText("log text"))).toBe(true);
    expect(dock.className).toContain("print:hidden");
    expect(dock.className).toContain("max-h-[70vh]");
  });
});
