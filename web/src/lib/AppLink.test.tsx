import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { AppLink } from "./AppLink";
import { isPorted } from "./ported";

describe("isPorted", () => {
  it("ignores the query string and hash", () => {
    expect(isPorted("/me/?x=1")).toBe(true);
    expect(isPorted("/me/#top")).toBe(true);
  });

  it("treats the order register as ported, and a Django-only page as not", () => {
    expect(isPorted("/employees/orders/")).toBe(true);
    expect(isPorted("/reports/orders/excel/")).toBe(false);
  });

  it("isPorted true for /employees/orders/print/", () => {
    expect(isPorted("/employees/orders/print/")).toBe(true);
    expect(isPorted("/employees/orders/print/?year=2026&state=registered")).toBe(true);
    expect(isPorted("/employees/orders/print")).toBe(false);
  });

  it("treats the add-employee page as ported, with or without its query string", () => {
    expect(isPorted("/employees/new/")).toBe(true);
    expect(isPorted("/employees/new/?candidate=3")).toBe(true);
  });

  it("treats both log pages as ported, and their Excel exports as Django-only", () => {
    expect(isPorted("/logs/")).toBe(true);
    expect(isPorted("/logs/?q=test&kind=note")).toBe(true);
    expect(isPorted("/logs/system/")).toBe(true);
    expect(isPorted("/logs/system/?category=auth")).toBe(true);
    expect(isPorted("/api/v1/logs/employee/export")).toBe(false);
    expect(isPorted("/api/v1/logs/system/export?q=test")).toBe(false);
  });

  it("needs the trailing slash for the add-employee page, like the other ported routes", () => {
    expect(isPorted("/employees/new")).toBe(false);
    expect(isPorted("/employees/company")).toBe(false);
  });
});

describe("AppLink", () => {
  const originalLocation = window.location;

  beforeEach(() => {
    vi.stubEnv("VITE_LEGACY_ORIGIN", "http://dj");
    Object.defineProperty(window, "location", {
      value: { href: "" },
      writable: true,
      configurable: true,
    });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
    Object.defineProperty(window, "location", {
      value: originalLocation,
      writable: true,
      configurable: true,
    });
  });

  it("renders a router link, not a page load into Django, for a path that is not ported", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    render(
      <MemoryRouter>
        <AppLink to="/reports/orders/excel/">Profile</AppLink>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Profile" });
    expect(link.getAttribute("href")).toBe("/reports/orders/excel/");
    expect(warn).toHaveBeenCalled();
    fireEvent.click(link);
    expect(window.location.href).toBe("");
    warn.mockRestore();
  });

  it("renders a router link for a React admin screen (/admin-app/), not a page load", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    render(
      <MemoryRouter>
        <AppLink to="/admin-app/recruitment-settings/">Хадгалах</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Хадгалах" }).getAttribute("href")).toBe(
      "/admin-app/recruitment-settings/",
    );
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it("renders an in-app link for the add-employee page", () => {
    render(
      <MemoryRouter>
        <AppLink to="/employees/new/">Ажилтан нэмэх</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Ажилтан нэмэх" }).getAttribute("href")).toBe("/employees/new/");
  });

  it("renders a router link for a ported path", () => {
    render(
      <MemoryRouter>
        <AppLink to="/me/">Me</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Me" }).getAttribute("href")).toBe("/me/");
  });

  it("renders a plain href for a fragment without the origin prefix", () => {
    render(
      <MemoryRouter>
        <AppLink to="#attention">Диаграм</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Диаграм" }).getAttribute("href")).toBe("#attention");
  });

  it("renders a plain href for an absolute URL without the origin prefix", () => {
    render(
      <MemoryRouter>
        <AppLink to="https://x/y">Гадаад</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Гадаад" }).getAttribute("href")).toBe("https://x/y");
  });

  it("keeps the query string on a ported path", () => {
    render(
      <MemoryRouter>
        <AppLink to="/me/?x=1">Me</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Me" }).getAttribute("href")).toBe("/me/?x=1");
  });

  it("passes data-testid, title and onClick through a ported link", () => {
    const onClick = vi.fn();
    render(
      <MemoryRouter>
        <AppLink to="/me/" title="Миний хуудас" data-testid="nav-me" onClick={onClick}>
          Me
        </AppLink>
      </MemoryRouter>,
    );
    const link = screen.getByTestId("nav-me");
    expect(link.getAttribute("title")).toBe("Миний хуудас");
    fireEvent.click(link);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("leaves a ported link with a target to the browser", () => {
    const start = vi.fn();
    (document as unknown as { startViewTransition?: unknown }).startViewTransition = start;
    render(
      <MemoryRouter>
        <AppLink to="/me/" target="_blank">
          Me
        </AppLink>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("link", { name: "Me" }));
    expect(start).not.toHaveBeenCalled();
    delete (document as unknown as { startViewTransition?: unknown }).startViewTransition;
  });
});
