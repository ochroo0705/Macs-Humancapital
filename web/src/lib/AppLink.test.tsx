import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { AppLink } from "./AppLink";

describe("AppLink", () => {
  const originalLocation = window.location;

  beforeEach(() => {
    Object.defineProperty(window, "location", {
      value: { href: "" },
      writable: true,
      configurable: true,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    Object.defineProperty(window, "location", {
      value: originalLocation,
      writable: true,
      configurable: true,
    });
  });

  it("renders a router link for a path that has no React route, with no console warning", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    render(
      <MemoryRouter>
        <AppLink to="/nope/">Nope</AppLink>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Nope" });
    expect(link.getAttribute("href")).toBe("/nope/");
    expect(warn).not.toHaveBeenCalled();
    fireEvent.click(link);
    expect(window.location.href).toBe("");
  });

  it("renders a router link for a React admin screen (/admin-app/)", () => {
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
  });

  it("renders a router link for the add-employee page", () => {
    render(
      <MemoryRouter>
        <AppLink to="/employees/new/">Ажилтан нэмэх</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Ажилтан нэмэх" }).getAttribute("href")).toBe("/employees/new/");
  });

  it("keeps the query string on a router link", () => {
    render(
      <MemoryRouter>
        <AppLink to="/me/?x=1">Me</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Me" }).getAttribute("href")).toBe("/me/?x=1");
  });

  it("keeps plain anchors for #x, ?q=1, https://x and mailto:", () => {
    render(
      <MemoryRouter>
        <AppLink to="#attention">Фрагмент</AppLink>
        <AppLink to="?q=1">Асуулга</AppLink>
        <AppLink to="https://x/y">Гадаад</AppLink>
        <AppLink to="mailto:a@b.mn">Имэйл</AppLink>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Фрагмент" }).getAttribute("href")).toBe("#attention");
    expect(screen.getByRole("link", { name: "Асуулга" }).getAttribute("href")).toBe("?q=1");
    expect(screen.getByRole("link", { name: "Гадаад" }).getAttribute("href")).toBe("https://x/y");
    expect(screen.getByRole("link", { name: "Имэйл" }).getAttribute("href")).toBe("mailto:a@b.mn");
  });

  it("keeps a protocol-relative //host target as a plain anchor", () => {
    render(
      <MemoryRouter>
        <AppLink to="//example.com/x">Хост</AppLink>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Хост" });
    expect(link.tagName).toBe("A");
    expect(link.getAttribute("href")).toBe("//example.com/x");
  });

  it("passes data-testid, title and onClick through a router link", () => {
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

  it("leaves a router link with a target to the browser", () => {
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
