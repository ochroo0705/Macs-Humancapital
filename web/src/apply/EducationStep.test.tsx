import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EducationStep } from "./EducationStep";
import type { ApplyFieldOut } from "./formState";

afterEach(cleanup);

const TEMPLATE: ApplyFieldOut[] = [
  {
    answers_path: "education.__i__.org_name",
    choices: null,
    errors: [],
    input_type: "text",
    label: "Сургууль",
    max_length: 200,
    name: "org_name",
    required: true,
    value: "",
  },
];

type Props = Parameters<typeof EducationStep>[0];

function renderStep(over: Partial<Props> = {}) {
  const props: Props = {
    rows: [{ org_name: "Их сургууль" }],
    template: TEMPLATE,
    max: 10,
    errors: {},
    onSet: vi.fn(),
    onAdd: vi.fn(),
    onRemove: vi.fn(),
    ...over,
  };
  render(<EducationStep {...props} />);
  return props;
}

describe("EducationStep", () => {
  it("shows the heading, one numbered row and the add button", () => {
    const props = renderStep();
    expect(screen.getByRole("heading", { level: 2, name: "Боловсрол" })).toBeTruthy();
    expect(screen.getByText("Боловсрол 1")).toBeTruthy();
    expect((screen.getByLabelText(/Сургууль/) as HTMLInputElement).value).toBe("Их сургууль");
    fireEvent.click(screen.getByRole("button", { name: "+ Боловсрол нэмэх" }));
    expect(props.onAdd).toHaveBeenCalledTimes(1);
  });

  it("passes an edit up with the row index and the answers path", () => {
    const props = renderStep();
    fireEvent.change(screen.getByLabelText(/Сургууль/), { target: { value: "Шинэ" } });
    expect(props.onSet).toHaveBeenCalledWith("education.0.org_name", "Шинэ");
  });

  it("hides the add button at the cap", () => {
    renderStep({ max: 1 });
    expect(screen.queryByRole("button", { name: "+ Боловсрол нэмэх" })).toBeNull();
  });
});
