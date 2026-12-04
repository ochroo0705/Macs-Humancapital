// CardLinkView: one link of an assistant card. A pop-up link opens its pop-up through PalettePopups and keeps the panel
// open; a same-site page link is an anchor (AppLink) and closes the panel (onNavigate) on a plain left click only; a path
// that fails isRelativePath (or a missing one) renders the label as plain text, with no anchor. The label is text, never HTML.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { PaletteOpenOut } from "../../api/palette";
import type { AssistantCardLink } from "../../api/assistant";
import { PalettePopupsContext, type PalettePopupsApi } from "../palette/PalettePopups";
import { CardLinkView } from "./CardLinkView";

afterEach(() => {
  cleanup();
});

const POPUP_OPEN: PaletteOpenOut = {
  employee: 7,
  event_type: null,
  kind: "popup",
  order: null,
  path: "",
  popup: "leave_request",
  year: null,
};

function renderLink(link: AssistantCardLink, api: PalettePopupsApi, onNavigate?: () => void) {
  return render(
    <MemoryRouter>
      <PalettePopupsContext.Provider value={api}>
        <CardLinkView link={link} className="link-class" onNavigate={onNavigate} />
      </PalettePopupsContext.Provider>
    </MemoryRouter>,
  );
}

describe("CardLinkView", () => {
  it("a pop-up link is a button: a click opens the pop-up and does not close the panel", () => {
    const api: PalettePopupsApi = { open: vi.fn() };
    const onNavigate = vi.fn();
    const { container } = renderLink({ label: "Хүсэлт гаргах", path: "/leave/", open: POPUP_OPEN }, api, onNavigate);

    const button = screen.getByRole("button", { name: "Хүсэлт гаргах" });
    expect(button.getAttribute("type")).toBe("button");
    expect(container.querySelector("a")).toBeNull();

    fireEvent.click(button);
    expect(api.open).toHaveBeenCalledWith(POPUP_OPEN);
    expect(onNavigate).not.toHaveBeenCalled();
  });

  it("a page link renders an anchor with the path as href, and a plain click calls onNavigate", () => {
    const api: PalettePopupsApi = { open: vi.fn() };
    const onNavigate = vi.fn();
    renderLink({ label: "Ажилтнууд", path: "/reports/staff-list/", open: null }, api, onNavigate);

    const anchor = screen.getByRole("link", { name: "Ажилтнууд" });
    expect(anchor.getAttribute("href")).toBe("/reports/staff-list/");
    expect(anchor.className).toBe("link-class");

    fireEvent.click(anchor, { button: 0 });
    expect(onNavigate).toHaveBeenCalledTimes(1);
    expect(api.open).not.toHaveBeenCalled();
  });

  it("a page link with Ctrl, Meta, Shift or Alt, or a middle click, does not call onNavigate (a new tab keeps the panel)", () => {
    const onNavigate = vi.fn();
    renderLink({ label: "Ажилтнууд", path: "/reports/staff-list/", open: null }, { open: vi.fn() }, onNavigate);
    const anchor = screen.getByRole("link", { name: "Ажилтнууд" });
    fireEvent.click(anchor, { button: 0, ctrlKey: true });
    fireEvent.click(anchor, { button: 0, metaKey: true });
    fireEvent.click(anchor, { button: 0, shiftKey: true });
    fireEvent.click(anchor, { button: 0, altKey: true });
    fireEvent.click(anchor, { button: 1 });
    expect(onNavigate).not.toHaveBeenCalled();
  });

  it("a page link with a query and a hash keeps them in the href", () => {
    renderLink({ label: "Жагсаалт", path: "/reports/staff-list/?x=1#top", open: null }, { open: vi.fn() });
    expect(screen.getByRole("link", { name: "Жагсаалт" }).getAttribute("href")).toBe("/reports/staff-list/?x=1#top");
  });

  it("a protocol-relative path renders its label as text, with no anchor", () => {
    const { container } = renderLink({ label: "Гадуур", path: "//evil.example/x", open: null }, { open: vi.fn() });
    expect(container.querySelector("a")).toBeNull();
    expect(screen.getByText("Гадуур")).toBeTruthy();
  });

  it("a javascript: path renders its label as text, with no anchor", () => {
    const { container } = renderLink({ label: "Нээх", path: "javascript:alert(1)", open: null }, { open: vi.fn() });
    expect(container.querySelector("a")).toBeNull();
    expect(screen.getByText("Нээх")).toBeTruthy();
  });

  it("a label of HTML renders as text, with no img element", () => {
    const label = "<img src=x onerror=alert(1)>";
    const { container } = renderLink({ label, path: "/x/", open: null }, { open: vi.fn() });
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(label)).toBeTruthy();
  });

  it("works with no onNavigate", () => {
    renderLink({ label: "Ажилтнууд", path: "/reports/staff-list/", open: null }, { open: vi.fn() });
    expect(() => fireEvent.click(screen.getByRole("link", { name: "Ажилтнууд" }))).not.toThrow();
  });
});
