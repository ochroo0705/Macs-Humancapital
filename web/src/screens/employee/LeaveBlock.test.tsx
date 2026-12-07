import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { EmployeeWorkOut } from "../../api/employee";
import { EmployeePopups } from "./EmployeePopups";
import { LeaveBlock } from "./LeaveBlock";

// The leave form is a stub here (EmployeePopups.test covers its mounting); the test checks what LeaveBlock asks for.
vi.mock("../leave/LeaveFormModal", async () => {
  const { createElement } = await import("react");
  return {
    LeaveFormModal: (props: { mode: { kind: string; employee?: number | null }; canSettings?: boolean; onClose: () => void }) =>
      createElement(
        "div",
        { "data-testid": "leave-add", "data-pk": String(props.mode.employee ?? ""), "data-settings": String(props.canSettings) },
        createElement("button", { type: "button", onClick: props.onClose }, "stub close"),
      ),
  };
});

// Only the fields LeaveBlock reads; nothing folds and no year is listed.
function workWithLeave(overrides: Record<string, unknown> = {}) {
  return {
    leave: {
      visible: true,
      configured: true,
      start_missing: false,
      periods: [],
      old_count: 0,
      fold_old: false,
      fold_show_label: "",
      fold_hide_label: "",
      no_year_started: false,
      nowhere: [],
      old_absences: [],
      can_record: true,
      can_manage_settings: true,
      settings_url: "/leave/settings/",
      all_leaves_url: "/leave/?employee=7&status=all",
      ...overrides,
    },
  } as unknown as EmployeeWorkOut;
}

afterEach(() => {
  cleanup();
});

describe("LeaveBlock «Чөлөө бүртгэх»", () => {
  it("opens the leave add form for this employee, in the page, with no browser navigation", () => {
    const href = window.location.href;
    render(
      <MemoryRouter>
        <EmployeePopups pk={7}>
          <LeaveBlock work={workWithLeave()} pk={7} />
        </EmployeePopups>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Чөлөө бүртгэх" }));
    const modal = screen.getByTestId("leave-add");
    expect(modal.getAttribute("data-pk")).toBe("7");
    expect(modal.getAttribute("data-settings")).toBe("true");
    expect(window.location.href).toBe(href);
  });

  it("does not show the button when the user cannot record leave", () => {
    render(
      <MemoryRouter>
        <EmployeePopups pk={7}>
          <LeaveBlock work={workWithLeave({ can_record: false })} pk={7} />
        </EmployeePopups>
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: "Чөлөө бүртгэх" })).toBeNull();
  });
});
