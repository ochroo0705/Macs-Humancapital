import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CompanyFormOut, CompanyValues } from "../../../api/adminCompany";
import { ModuleSwitches } from "./ModuleSwitches";

type CompanyModuleOut = CompanyFormOut["modules"][number];

const MODULES: CompanyModuleOut[] = [
  {
    key: "recruitment",
    label: "Ажилд авах",
    description: "Ажилд авах хэсгийг асаана.",
    effects: ["Ажилд авах цэс", "Анкетын холбоос"],
    on: true,
  },
];

afterEach(() => cleanup());

describe("ModuleSwitches", () => {
  it("hides the effects while the switch is on and shows them after it is turned off", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <ModuleSwitches modules={MODULES} values={{ module_recruitment: true }} onChange={onChange} />,
    );
    expect(screen.queryByText("Ажилд авах цэс")).toBeNull();

    fireEvent.click(screen.getByRole("switch", { name: /Ажилд авах/ }));
    expect(onChange).toHaveBeenCalledWith("recruitment", false);

    rerender(<ModuleSwitches modules={MODULES} values={{ module_recruitment: false }} onChange={onChange} />);
    expect(screen.getByText("Ажилд авах цэс")).toBeTruthy();
    expect(screen.getByText("Анкетын холбоос")).toBeTruthy();
  });

  it("shows the module description under its switch", () => {
    render(<ModuleSwitches modules={MODULES} values={{ module_recruitment: true }} onChange={() => {}} />);
    expect(screen.getByText("Ажилд авах хэсгийг асаана.")).toBeTruthy();
  });

  it("reads the switch state from the values and falls back to the stored state", () => {
    const values: CompanyValues = {};
    render(<ModuleSwitches modules={MODULES} values={values} onChange={() => {}} />);
    expect((screen.getByRole("switch", { name: /Ажилд авах/ }) as HTMLInputElement).checked).toBe(true);
  });

  it("disables every switch when disabled", () => {
    render(<ModuleSwitches modules={MODULES} values={{ module_recruitment: true }} disabled onChange={() => {}} />);
    expect((screen.getByRole("switch", { name: /Ажилд авах/ }) as HTMLInputElement).disabled).toBe(true);
  });
});
