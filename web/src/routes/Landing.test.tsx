import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Landing } from "./Landing";
import { useMeta } from "../shell/useMeta";

vi.mock("../shell/useMeta", () => ({ useMeta: vi.fn() }));

function Probe() {
  const { pathname, search } = useLocation();
  return <p data-testid="location">{`${pathname}${search}`}</p>;
}

function renderLanding(landing: string) {
  vi.mocked(useMeta).mockReturnValue({ data: { user: { landing } } } as unknown as ReturnType<typeof useMeta>);
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route
          path="/"
          element={
            <>
              <Landing />
              <Probe />
            </>
          }
        />
        <Route path="/logs/system/" element={<p>Системийн аудит тест</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Landing route", () => {
  afterEach(() => {
    cleanup();
    vi.mocked(useMeta).mockReset();
    vi.restoreAllMocks();
  });

  it("routes a ported landing to its React page", async () => {
    renderLanding("/logs/system/");
    expect(await screen.findByText("Системийн аудит тест")).toBeTruthy();
  });

  it("does not send an unported landing to Django: it reports the path and shows the NotFound screen at /", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    renderLanding("/not-ported/");
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
    expect(consoleError).toHaveBeenCalled();
    expect(consoleError.mock.calls[0].join(" ")).toContain("/not-ported/");
    expect(screen.getByTestId("location").textContent).toBe("/");
  });
});
