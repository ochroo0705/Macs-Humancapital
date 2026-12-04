import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FamilyStep } from "./FamilyStep";
import type { ApplyFieldOut } from "./formState";

afterEach(cleanup);

function field(path: string, label: string): ApplyFieldOut {
  return {
    answers_path: path,
    choices: null,
    errors: [],
    input_type: "text",
    label,
    max_length: 100,
    name: path.split(".").pop() ?? "",
    required: false,
    value: "",
  };
}

type Props = Parameters<typeof FamilyStep>[0];

function renderStep(over: Partial<Props> = {}) {
  const props: Props = {
    rows: [{ name: "Бат" }],
    template: [field("family.__i__.name", "Нэр")],
    max: 20,
    contactFields: [field("contact.name", "Холбогдох хүний нэр")],
    values: { name: "Сараа" },
    errors: {},
    onSet: vi.fn(),
    onAdd: vi.fn(),
    onRemove: vi.fn(),
    ...over,
  };
  render(<FamilyStep {...props} />);
  return props;
}

describe("FamilyStep", () => {
  it("shows the family rows and the emergency-contact block", () => {
    renderStep();
    expect(screen.getByRole("heading", { level: 2, name: "Гэр бүл" })).toBeTruthy();
    expect(screen.getByText("Гэр бүлийн гишүүн 1")).toBeTruthy();
    expect(screen.getByRole("button", { name: "+ Гэр бүлийн гишүүн нэмэх" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "Яаралтай үед холбогдох хүн" })).toBeTruthy();
    expect(screen.getByText(/Заавал биш\. Бөглөсөн бол/)).toBeTruthy();
    expect((screen.getByLabelText(/Холбогдох хүний нэр/) as HTMLInputElement).value).toBe("Сараа");
  });

  it("shows the family add button below the cap of 20 and hides it at 20 rows", () => {
    const { unmount } = render(
      <FamilyStep
        rows={Array.from({ length: 19 }, () => ({ name: "" }))}
        template={[field("family.__i__.name", "Нэр")]}
        max={20}
        contactFields={[]}
        values={{}}
        errors={{}}
        onSet={() => {}}
        onAdd={() => {}}
        onRemove={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "+ Гэр бүлийн гишүүн нэмэх" })).toBeTruthy();
    unmount();
    render(
      <FamilyStep
        rows={Array.from({ length: 20 }, () => ({ name: "" }))}
        template={[field("family.__i__.name", "Нэр")]}
        max={20}
        contactFields={[]}
        values={{}}
        errors={{}}
        onSet={() => {}}
        onAdd={() => {}}
        onRemove={() => {}}
      />,
    );
    expect(screen.queryByRole("button", { name: "+ Гэр бүлийн гишүүн нэмэх" })).toBeNull();
  });

  it("passes family and contact edits up by their answers paths", () => {
    const props = renderStep();
    fireEvent.change(screen.getByLabelText(/^Нэр/), { target: { value: "Дорж" } });
    expect(props.onSet).toHaveBeenCalledWith("family.0.name", "Дорж");
    fireEvent.change(screen.getByLabelText(/Холбогдох хүний нэр/), { target: { value: "Ганаа" } });
    expect(props.onSet).toHaveBeenCalledWith("contact.name", "Ганаа");
  });
});
