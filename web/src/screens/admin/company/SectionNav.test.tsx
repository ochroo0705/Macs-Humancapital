import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SectionNav } from "./SectionNav";

const SECTIONS = [
  { key: "main", title: "Үндсэн мэдээлэл" },
  { key: "letterhead", title: "Албан бланк" },
  { key: "modules", title: "Модулиуд" },
];

afterEach(() => {
  cleanup();
  window.innerWidth = 1024;
});

describe("SectionNav", () => {
  it("calls onJump with the section key when its button is clicked", () => {
    const onJump = vi.fn();
    render(<SectionNav sections={SECTIONS} activeKey="main" onJump={onJump} />);
    fireEvent.click(screen.getByRole("button", { name: "Албан бланк" }));
    expect(onJump).toHaveBeenCalledWith("letterhead");
  });

  it("marks only the active section with aria-current", () => {
    render(<SectionNav sections={SECTIONS} activeKey="letterhead" onJump={() => {}} />);
    expect(screen.getByRole("button", { name: "Албан бланк" }).getAttribute("aria-current")).toBe("true");
    expect(screen.getByRole("button", { name: "Үндсэн мэдээлэл" }).getAttribute("aria-current")).toBeNull();
    expect(screen.getByRole("button", { name: "Модулиуд" }).getAttribute("aria-current")).toBeNull();
  });

  it("takes its sticky top from the page's --company-nav-top, not from a fixed class", () => {
    render(<SectionNav sections={SECTIONS} activeKey="main" onJump={() => {}} />);
    const nav = screen.getByRole("navigation");
    expect(nav.getAttribute("style")).toContain("var(--company-nav-top");
    expect(nav.className).not.toMatch(/\btop-14\b/);
    expect(nav.className).not.toMatch(/\blg:top-4\b/);
  });

  it("reports a row of chips on a phone and a list on a desktop", () => {
    window.innerWidth = 375;
    const { unmount } = render(<SectionNav sections={SECTIONS} activeKey="main" onJump={() => {}} />);
    expect(screen.getByRole("navigation").getAttribute("data-layout")).toBe("chips");
    unmount();
    window.innerWidth = 1280;
    render(<SectionNav sections={SECTIONS} activeKey="main" onJump={() => {}} />);
    expect(screen.getByRole("navigation").getAttribute("data-layout")).toBe("list");
  });

  it("gives every section button a 44 px minimum height", () => {
    render(<SectionNav sections={SECTIONS} activeKey="main" onJump={() => {}} />);
    for (const section of SECTIONS) {
      expect(screen.getByRole("button", { name: section.title }).className).toContain("min-h-11");
    }
  });
});
