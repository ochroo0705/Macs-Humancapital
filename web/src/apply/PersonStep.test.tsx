import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PersonStep } from "./PersonStep";
import type { ApplyFieldOut } from "./formState";

afterEach(cleanup);

function field(over: Partial<ApplyFieldOut> = {}): ApplyFieldOut {
  return {
    answers_path: "person.family_name",
    choices: null,
    errors: [],
    input_type: "text",
    label: "Овог",
    max_length: 100,
    name: "family_name",
    required: true,
    value: "",
    ...over,
  };
}

const FIELDS = [field(), field({ answers_path: "person.given_name", name: "given_name", label: "Нэр" })];

type Props = Parameters<typeof PersonStep>[0];

function renderStep(over: Partial<Props> = {}) {
  const props: Props = {
    fields: FIELDS,
    values: {},
    errors: {},
    hasPhoto: false,
    photo: null,
    onSet: vi.fn(),
    onPhoto: vi.fn(),
    ...over,
  };
  render(<PersonStep {...props} />);
  return props;
}

describe("PersonStep", () => {
  it("shows the heading, the fields and an empty photo box", () => {
    renderStep();
    expect(screen.getByRole("heading", { level: 2, name: "Хувийн мэдээлэл" })).toBeTruthy();
    expect(screen.getByLabelText(/Овог/)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "Зураг" })).toBeTruthy();
    expect(screen.getByText("Файл сонгоогүй")).toBeTruthy();
    expect(screen.getByLabelText("Файл сонгох")).toBeTruthy();
    expect(screen.queryByText(/Одоогийн зураг хадгалагдсан байна/)).toBeNull();
  });

  it("photo box shows the chosen name", () => {
    const photo = new File(["x"], "me.jpg", { type: "image/jpeg" });
    renderStep({ photo });
    expect(screen.getByText("me.jpg")).toBeTruthy();
    expect(screen.queryByText("Файл сонгоогүй")).toBeNull();
  });

  it("shows the saved-photo line when a photo is stored", () => {
    renderStep({ hasPhoto: true });
    expect(screen.getByText(/Одоогийн зураг хадгалагдсан байна/)).toBeTruthy();
  });

  it("passes the chosen file up and a field edit up by its answers path", () => {
    const props = renderStep();
    const file = new File(["x"], "me.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [file] } });
    expect(props.onPhoto).toHaveBeenCalledWith(file);
    fireEvent.change(screen.getByLabelText(/Нэр/), { target: { value: "Сараа" } });
    expect(props.onSet).toHaveBeenCalledWith("person.given_name", "Сараа");
  });
});
