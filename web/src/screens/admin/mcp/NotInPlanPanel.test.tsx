import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router";
import { NotInPlanPanel } from "./NotInPlanPanel";

afterEach(() => {
  cleanup();
});

describe("NotInPlanPanel", () => {
  it("says the plan does not include the feature, in Mongolian, as a calm notice", () => {
    render(
      <MemoryRouter>
        <NotInPlanPanel />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { name: "Таны багцад AI холболт ороогүй байна" })).toBeTruthy();
    expect(screen.getByText("Энэ боломжийг нэмэх бол InfoSystems-тэй холбогдоно уу.")).toBeTruthy();
    const notice = screen.getByRole("status");
    expect(notice.className).toContain("bg-sky-50");
    expect(notice.className).not.toContain("red");
    expect(notice.textContent).not.toMatch(/MCP/i);
  });

  it("has no button, and no link unless it is given a way back", () => {
    render(
      <MemoryRouter>
        <NotInPlanPanel />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("with backTo shows one link «Буцах» to that address", () => {
    render(
      <MemoryRouter>
        <NotInPlanPanel backTo="/admin-app/mcp-tokens/" />
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Буцах" });
    expect(link.getAttribute("href")).toBe("/admin-app/mcp-tokens/");
    expect(screen.queryByRole("button")).toBeNull();
  });
});
