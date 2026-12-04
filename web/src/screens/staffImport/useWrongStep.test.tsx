import { cleanup, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MemoryRouter, useLocation, useNavigationType } from "react-router";
import type { ReactNode } from "react";
import { useWrongStep } from "./useWrongStep";

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";

function Probe() {
  const location = useLocation();
  const navType = useNavigationType();
  return (
    <>
      <div data-testid="loc">{location.pathname}</div>
      <div data-testid="nav">{navType}</div>
    </>
  );
}

function wrapper({ children }: { children: ReactNode }) {
  return (
    <MemoryRouter initialEntries={[`/employees/import/${ID}/map/`]}>
      {children}
      <Probe />
    </MemoryRouter>
  );
}

function wrongStep(step: string) {
  return Object.assign(new Error("staff import request failed"), {
    status: 409,
    code: "wrong_step",
    step,
    detail: null,
    formErrors: [],
    fieldErrors: {},
  });
}

describe("useWrongStep", () => {
  afterEach(() => cleanup());

  it("navigates for a 409 wrong_step (replace) to the step the draft is at", async () => {
    // The error is made once: a query keeps one error object between renders, as the hook expects.
    const error = wrongStep("preview");
    renderHook(() => useWrongStep(error, ID), { wrapper });

    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe(`/employees/import/${ID}/preview/`));
    expect(screen.getByTestId("nav").textContent).toBe("REPLACE");
  });

  it("does nothing for an error that is not a wrong step", async () => {
    renderHook(() => useWrongStep(Object.assign(new Error("x"), { status: 404 }), ID), { wrapper });

    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.getByTestId("loc").textContent).toBe(`/employees/import/${ID}/map/`);
  });
});
