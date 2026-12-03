import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CompanyField } from "../../../api/adminCompany";
import { ApprovalPicker } from "./ApprovalPicker";

// Eligible approval names: the field's choices are [value, label] pairs, the value is what gets saved.
const FIELD: CompanyField = {
  name: "approval_fields",
  label: "Батлах талбарууд",
  kind: "multichoice",
  required: false,
  help: "Сонгосон талбарыг ажилтан засахад HR батлах хүсэлт болно.",
  choices: [
    ["name", "Регистр"],
    ["address", "Хаяг"],
    ["bank", "Дансны мэдээлэл"],
    ["regnum", "Регистрийн дугаар"],
  ],
  min: null,
  max: null,
  value: [],
};

afterEach(() => cleanup());

describe("ApprovalPicker", () => {
  it("narrows the list when the search matches a label in any letter case", () => {
    render(<ApprovalPicker field={FIELD} value={[]} onChange={() => {}} />);
    fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "РЕГИСТР" } });
    expect(screen.getByText("Регистр")).toBeTruthy();
    expect(screen.getByText("Регистрийн дугаар")).toBeTruthy();
    expect(screen.queryByText("Хаяг")).toBeNull();
    expect(screen.queryByText("Дансны мэдээлэл")).toBeNull();
  });

  it("select-all while searching ticks only the shown items and keeps the others as they were", () => {
    const onChange = vi.fn();
    render(<ApprovalPicker field={FIELD} value={["bank"]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "регистр" } });
    fireEvent.click(screen.getByRole("button", { name: "Бүгдийг сонгох" }));
    expect(onChange).toHaveBeenCalledWith(["name", "bank", "regnum"]);
  });

  it("clear while searching unticks only the shown items", () => {
    const onChange = vi.fn();
    render(<ApprovalPicker field={FIELD} value={["name", "regnum", "bank"]} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Хайх"), { target: { value: "регистр" } });
    fireEvent.click(screen.getByRole("button", { name: "Цэвэрлэх" }));
    expect(onChange).toHaveBeenCalledWith(["bank"]);
  });

  it("shows the checked/total counter over all the choices and updates when a box is ticked", () => {
    const onChange = vi.fn();
    const { rerender } = render(<ApprovalPicker field={FIELD} value={["name"]} onChange={onChange} />);
    expect(screen.getByText("1/4")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Хаяг" }));
    expect(onChange).toHaveBeenCalledWith(["name", "address"]);
    rerender(<ApprovalPicker field={FIELD} value={["name", "address"]} onChange={onChange} />);
    expect(screen.getByText("2/4")).toBeTruthy();
  });

  it("shows an error message under the list", () => {
    render(<ApprovalPicker field={FIELD} value={[]} error={["Ийм талбар батлах жагсаалтад байхгүй."]} onChange={() => {}} />);
    expect(screen.getByText("Ийм талбар батлах жагсаалтад байхгүй.")).toBeTruthy();
  });

  it("disables the search, the select-all and the boxes when disabled", () => {
    render(<ApprovalPicker field={FIELD} value={[]} disabled onChange={() => {}} />);
    expect((screen.getByLabelText("Хайх") as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Бүгдийг сонгох" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("checkbox", { name: "Регистр" }) as HTMLInputElement).disabled).toBe(true);
  });
});
