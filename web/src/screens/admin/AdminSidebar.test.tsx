import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router";
import type { AdminHomeOut } from "../../api/adminPanel";
import { AdminSidebar, currentLabel, isCurrent } from "./AdminSidebar";

const GROUPS: AdminHomeOut["groups"] = [
  {
    label: "Хэрэглэгч ба эрх",
    tiles: [
      { label: "Хэрэглэгчид", count: 42, external: false, url: "/admin-app/users/" },
      { label: "Эрхийн бүлгүүд", count: 5, external: false, url: "/admin-app/roles/" },
    ],
  },
  {
    label: "Ажилтны өгөгдөл",
    tiles: [{ label: "Ажилтнууд", count: null, external: true, url: "/admin-app/macs/employee/" }],
  },
];

afterEach(() => cleanup());

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AdminSidebar groups={GROUPS} idPrefix="t" />
    </MemoryRouter>,
  );
}

describe("isCurrent", () => {
  it("matches the screen's own address and the pages below it, not a sibling with the same start", () => {
    expect(isCurrent("/admin-app/users/", "/admin-app/users/")).toBe(true);
    expect(isCurrent("/admin-app/users", "/admin-app/users/")).toBe(true);
    expect(isCurrent("/admin-app/users/12/", "/admin-app/users/")).toBe(true);
    expect(isCurrent("/admin-app/users-old/", "/admin-app/users/")).toBe(false);
    expect(isCurrent("/admin-app/roles/", "/admin-app/users/")).toBe(false);
  });
});

describe("AdminSidebar", () => {
  it("lists every group as a labelled section with its screens", () => {
    renderAt("/admin-app/");
    expect(screen.getByRole("navigation", { name: "Админ хэсгийн цэс" })).toBeTruthy();
    expect(screen.getByRole("list", { name: "Хэрэглэгч ба эрх" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Хэрэглэгчид" }).getAttribute("href")).toBe("/admin-app/users/");
    expect(screen.getByRole("link", { name: "Эрхийн бүлгүүд" })).toBeTruthy();
  });

  it("renders no count number even when a tile carries one (counts belong to the list pages)", () => {
    renderAt("/admin-app/");
    // GROUPS has count 42 and 5; no label has a digit, so any digit in the menu is a count.
    const nav = screen.getByRole("navigation", { name: "Админ хэсгийн цэс" });
    expect(nav.textContent).not.toMatch(/\d/);
    expect(screen.queryByText("42")).toBeNull();
    expect(screen.queryByText("5")).toBeNull();
  });

  it("draws group headings in sentence case with no icon, separated by space and not by a line", () => {
    renderAt("/admin-app/");
    const heading = screen.getByText("Хэрэглэгч ба эрх");
    expect(heading.className).not.toMatch(/\buppercase\b/);
    expect(heading.className).not.toMatch(/\btracking-wide\b/);
    expect(heading.className).toMatch(/\btext-xs\b/);
    expect(heading.className).toMatch(/\bpb-1\b/);
    expect(heading.querySelector("svg")).toBeNull();
    const group = heading.parentElement as HTMLElement;
    expect(group.className).toMatch(/\bmt-6\b/);
    expect(group.className).not.toMatch(/\bborder-t\b/);
  });

  it("marks the home link current on the home address only", () => {
    renderAt("/admin-app/");
    expect(screen.getByRole("link", { name: "Нүүр" }).getAttribute("aria-current")).toBe("page");
    cleanup();
    renderAt("/admin-app/users/");
    expect(screen.getByRole("link", { name: "Нүүр" }).getAttribute("aria-current")).toBeNull();
  });

  it("marks the screen current while one of its pages is open", () => {
    renderAt("/admin-app/users/12/");
    expect(screen.getByRole("link", { name: /Хэрэглэгчид/ }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: /Эрхийн бүлгүүд/ }).getAttribute("aria-current")).toBeNull();
  });

  it("an external screen is a plain link to Django admin with the Django tag and is never current", () => {
    renderAt("/admin-app/");
    const link = screen.getByRole("link", { name: /Ажилтнууд/ });
    expect(link.tagName).toBe("A");
    expect(link.getAttribute("href")).toBe("/admin-app/macs/employee/");
    expect(link.textContent).toContain("Django");
    expect(link.textContent).toContain("Django админ дээр нээгдэнэ");
    expect(link.getAttribute("aria-current")).toBeNull();
    expect(link.textContent).not.toMatch(/\d/);
  });
});

describe("currentLabel", () => {
  it("names the screen of the address, or null on home and unknown addresses", () => {
    expect(currentLabel(GROUPS, "/admin-app/roles/3/")).toBe("Эрхийн бүлгүүд");
    expect(currentLabel(GROUPS, "/admin-app/")).toBeNull();
  });
});

describe("AdminSidebar collapsible (phone)", () => {
  function renderCollapsible(path: string) {
    return render(
      <MemoryRouter initialEntries={[path]}>
        <AdminSidebar groups={GROUPS} idPrefix="p" collapsible />
      </MemoryRouter>,
    );
  }

  it("opens only the group of the current screen and toggles the others", () => {
    renderCollapsible("/admin-app/users/");
    expect(screen.getByRole("link", { name: /Хэрэглэгчид/ })).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Ажилтнууд/ })).toBeNull();
    const other = screen.getByRole("button", { name: "Ажилтны өгөгдөл" });
    expect(other.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(other);
    expect(other.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("link", { name: /Ажилтнууд/ })).toBeTruthy();
  });

  it("the group heading button is sentence case with no icon, only the chevron", () => {
    renderCollapsible("/admin-app/users/");
    const button = screen.getByRole("button", { name: "Ажилтны өгөгдөл" });
    expect(button.className).not.toMatch(/\buppercase\b/);
    expect(button.className).not.toMatch(/\btracking-wide\b/);
    expect(button.querySelectorAll("svg")).toHaveLength(1);
    expect(button.getAttribute("aria-controls")).toBe("p-1-list");
  });
});
