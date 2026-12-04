import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CompanyField } from "../../../api/adminCompany";
import { CompanyFields } from "./CompanyFields";

// One box per field of a company settings section: the control follows the field's kind, the errors sit under it.
function field(overrides: Partial<CompanyField> = {}): CompanyField {
  return {
    name: "name",
    label: "Компанийн нэр",
    kind: "text",
    required: false,
    help: "",
    choices: [],
    min: null,
    max: null,
    value: "",
    ...overrides,
  };
}

afterEach(() => cleanup());

describe("CompanyFields", () => {
  it("draws a text box that reports a string", () => {
    const onChange = vi.fn();
    render(
      <CompanyFields fields={[field({ value: "Инфо" })]} values={{ name: "Инфо" }} errors={{}} onChange={onChange} />,
    );
    const box = screen.getByLabelText("Компанийн нэр") as HTMLInputElement;
    expect(box.value).toBe("Инфо");
    fireEvent.change(box, { target: { value: "Инфо Систем" } });
    expect(onChange).toHaveBeenCalledWith("name", "Инфо Систем");
  });

  it("draws a number box with the numeric keypad and shows the 1-365 range in its help line", () => {
    const onChange = vi.fn();
    const soon = field({ name: "soon_days", label: "Дөхсөн хоног", kind: "number", min: 1, max: 365, value: "30" });
    render(<CompanyFields fields={[soon]} values={{ soon_days: "30" }} errors={{}} onChange={onChange} />);
    const box = screen.getByLabelText("Дөхсөн хоног") as HTMLInputElement;
    expect(box.getAttribute("inputmode")).toBe("numeric");
    expect(screen.getByText(/1-365/)).toBeTruthy();
    fireEvent.change(box, { target: { value: "45" } });
    expect(onChange).toHaveBeenCalledWith("soon_days", "45");
  });

  it("draws a checkbox that reports a boolean", () => {
    const onChange = vi.fn();
    const mod = field({ name: "module_recruitment", label: "Ажилд авах", kind: "checkbox", value: true });
    render(<CompanyFields fields={[mod]} values={{ module_recruitment: true }} errors={{}} onChange={onChange} />);
    const box = screen.getByRole("checkbox", { name: "Ажилд авах" }) as HTMLInputElement;
    expect(box.checked).toBe(true);
    fireEvent.click(box);
    expect(onChange).toHaveBeenCalledWith("module_recruitment", false);
  });

  it("draws a choice box with its options and reports the chosen value as a string", () => {
    const onChange = vi.fn();
    const align = field({
      name: "letter_align",
      label: "Байрлал",
      kind: "choice",
      choices: [
        ["left", "Зүүн"],
        ["right", "Баруун"],
      ],
      value: "left",
    });
    const { container } = render(
      <CompanyFields fields={[align]} values={{ letter_align: "left" }} errors={{}} onChange={onChange} />,
    );
    expect(screen.getByText("Зүүн")).toBeTruthy();
    const select = container.querySelector("select[name='letter_align']") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "right" } });
    expect(onChange).toHaveBeenCalledWith("letter_align", "right");
  });

  it("shows an error under its box and links the box to it", () => {
    render(
      <CompanyFields
        fields={[field({ label: "Нэр" })]}
        values={{ name: "" }}
        errors={{ name: ["Нэр хоосон байж болохгүй."] }}
        onChange={() => {}}
      />,
    );
    const box = screen.getByLabelText("Нэр");
    expect(box.getAttribute("aria-invalid")).toBe("true");
    const describedBy = box.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy!)?.textContent).toContain("Нэр хоосон байж болохгүй.");
  });

  it("disables every box when disabled", () => {
    const fields = [
      field({ name: "name", label: "Нэр", kind: "text" }),
      field({ name: "soon_days", label: "Дөхсөн", kind: "number", min: 1, max: 365 }),
      field({ name: "module_recruitment", label: "Ажилд авах", kind: "checkbox", value: true }),
    ];
    render(
      <CompanyFields
        fields={fields}
        values={{ name: "", soon_days: "30", module_recruitment: true }}
        errors={{}}
        disabled
        onChange={() => {}}
      />,
    );
    expect((screen.getByLabelText("Нэр") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByLabelText("Дөхсөн") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("checkbox", { name: "Ажилд авах" }) as HTMLInputElement).disabled).toBe(true);
  });

  it("gives a text box a 44 px minimum height", () => {
    render(<CompanyFields fields={[field({ label: "Нэр" })]} values={{ name: "" }} errors={{}} onChange={() => {}} />);
    expect(screen.getByLabelText("Нэр").className).toContain("min-h-11");
  });
});
