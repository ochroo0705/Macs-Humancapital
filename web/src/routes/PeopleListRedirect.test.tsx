import { cleanup, render } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { PeopleListRedirect, peopleListTarget } from "./PeopleListRedirect";

function Probe() {
  const { pathname, search } = useLocation();
  return <p data-testid="location">{`${pathname}${search}`}</p>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/employees/" element={<PeopleListRedirect />} />
        <Route path="/reports/staff-list/" element={<Probe />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("PeopleListRedirect (/employees/)", () => {
  afterEach(() => {
    cleanup();
  });

  it("maps a bare /employees/ to the staff-list report with no query", () => {
    expect(peopleListTarget("")).toBe("/reports/staff-list/");
  });

  it("keeps department, state and group=1 as group=department, and drops x", () => {
    expect(peopleListTarget("?department=7&state=left&group=1&x=1")).toBe(
      "/reports/staff-list/?department=7&state=left&group=department",
    );
  });

  it("drops a non-digit department and an unknown state", () => {
    expect(peopleListTarget("?department=abc&state=bogus")).toBe("/reports/staff-list/");
  });

  it("drops group values other than 1", () => {
    expect(peopleListTarget("?group=2")).toBe("/reports/staff-list/");
  });

  it("redirects /employees/ to /reports/staff-list/", () => {
    const { getByTestId } = renderAt("/employees/");
    expect(getByTestId("location").textContent).toBe("/reports/staff-list/");
  });

  it("redirects with the mapped query string", () => {
    const { getByTestId } = renderAt("/employees/?department=7&state=left&group=1&x=1");
    expect(getByTestId("location").textContent).toBe(
      "/reports/staff-list/?department=7&state=left&group=department",
    );
  });

  it("redirects with no query when the filters are invalid", () => {
    const { getByTestId } = renderAt("/employees/?department=abc&state=bogus");
    expect(getByTestId("location").textContent).toBe("/reports/staff-list/");
  });
});
