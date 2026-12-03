import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AdminFieldOut } from "../../api/adminPanel";
import { AdminField } from "./AdminField";

// One box of the admin form: each kind draws its own control, the label gets " *" when required, help and errors sit
// under the box, and a read-only box shows plain text.
function field(overrides: Partial<AdminFieldOut> = {}): AdminFieldOut {
  return {
    name: "name",
    label: "Нэр",
    kind: "text",
    required: false,
    help: "",
    choices: [],
    value: "",
    readonly: false,
    ...overrides,
  };
}

afterEach(() => cleanup());

describe("AdminField", () => {
  it("draws a text box that reports what is typed", () => {
    const onChange = vi.fn();
    render(<AdminField field={field()} value="Бат" onChange={onChange} />);
    const box = screen.getByLabelText("Нэр") as HTMLInputElement;
    expect(box.tagName).toBe("INPUT");
    expect(box.type).toBe("text");
    expect(box.value).toBe("Бат");
    fireEvent.change(box, { target: { value: "Болд" } });
    expect(onChange).toHaveBeenCalledWith("Болд");
  });

  it("draws an email box", () => {
    render(<AdminField field={field({ kind: "email", name: "mail", label: "Имэйл" })} value="" onChange={() => {}} />);
    expect((screen.getByLabelText("Имэйл") as HTMLInputElement).type).toBe("email");
  });

  it("draws a textarea", () => {
    render(<AdminField field={field({ kind: "textarea", label: "Тайлбар" })} value="" onChange={() => {}} />);
    expect(screen.getByLabelText("Тайлбар").tagName).toBe("TEXTAREA");
  });

  it("draws a number box with the numeric keypad", () => {
    render(<AdminField field={field({ kind: "number", label: "Тоо" })} value="" onChange={() => {}} />);
    expect(screen.getByLabelText("Тоо").getAttribute("inputmode")).toBe("numeric");
  });

  it("draws a date box through the date picker", () => {
    const onChange = vi.fn();
    render(<AdminField field={field({ kind: "date", label: "Огноо" })} value="2026-11-30" onChange={onChange} />);
    const box = screen.getByLabelText("Огноо") as HTMLInputElement;
    expect(box.value).toBe("2026-11-30");
  });

  it("shows a datetime as read-only text", () => {
    render(
      <AdminField field={field({ kind: "datetime", label: "Үүссэн", readonly: false })} value="2026-11-30T09:05:00" onChange={() => {}} />,
    );
    expect(screen.getByText("2026-11-30 09:05")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("draws a checkbox that reports true or false", () => {
    const onChange = vi.fn();
    render(<AdminField field={field({ kind: "checkbox", label: "Идэвхтэй" })} value="false" onChange={onChange} />);
    const box = screen.getByRole("checkbox", { name: "Идэвхтэй" }) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    expect(onChange).toHaveBeenCalledWith("true");
  });

  it("draws a choice box with its options", () => {
    const choices = [
      { value: "", label: "---------" },
      { value: "m", label: "Эрэгтэй" },
    ];
    render(<AdminField field={field({ kind: "choice", label: "Хүйс", choices })} value="m" onChange={() => {}} />);
    expect(screen.getByText("Эрэгтэй")).toBeTruthy();
  });

  it("draws a json box in a monospaced textarea", () => {
    render(<AdminField field={field({ kind: "json", label: "Дүрэм" })} value='{"a":1}' onChange={() => {}} />);
    const box = screen.getByLabelText("Дүрэм") as HTMLTextAreaElement;
    expect(box.tagName).toBe("TEXTAREA");
    expect(box.className).toContain("font-mono");
    expect(box.value).toBe('{"a":1}');
  });

  it("marks a required box with a star", () => {
    render(<AdminField field={field({ required: true })} value="" onChange={() => {}} />);
    expect(screen.getByText("Нэр *")).toBeTruthy();
  });

  it("shows the help text and the errors under the box", () => {
    render(
      <AdminField field={field({ help: "Товч нэр" })} value="" error={["Энэ талбар хоосон байна."]} onChange={() => {}} />,
    );
    expect(screen.getByText("Товч нэр")).toBeTruthy();
    expect(screen.getByText("Энэ талбар хоосон байна.")).toBeTruthy();
    expect(screen.getByLabelText("Нэр").getAttribute("aria-invalid")).toBe("true");
  });

  it("keeps a typed invalid JSON text and shows the server error on it", () => {
    render(
      <AdminField
        field={field({ kind: "json", name: "brackets", label: "Дүрэм" })}
        value="{oops"
        error={["JSON буруу байна."]}
        onChange={() => {}}
      />,
    );
    expect((screen.getByLabelText("Дүрэм") as HTMLTextAreaElement).value).toBe("{oops");
    expect(screen.getByText("JSON буруу байна.")).toBeTruthy();
  });

  it("draws a read-only box as plain text, not a control", () => {
    render(<AdminField field={field({ label: "Код", readonly: true })} value="A-7" onChange={() => {}} />);
    expect(screen.getByText("A-7")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});

// Touch targets: every control is at least 44 px high (min-h-11), and an error is linked to its control.
describe("AdminField touch targets and error links", () => {
  it.each([
    ["text", {}],
    ["email", { kind: "email" as const }],
    ["number", { kind: "number" as const }],
    ["textarea", { kind: "textarea" as const }],
    ["json", { kind: "json" as const }],
  ])("gives the %s box a 44 px minimum height", (_kind, extra) => {
    render(<AdminField field={field({ label: "Талбар", ...extra })} value="" onChange={() => {}} />);
    expect(screen.getByLabelText("Талбар").className).toContain("min-h-11");
  });

  it("gives the date box a 44 px minimum height", () => {
    render(<AdminField field={field({ kind: "date", label: "Огноо" })} value="" onChange={() => {}} />);
    expect(screen.getByLabelText("Огноо").className).toContain("min-h-11");
  });

  it("gives the choice box a 44 px minimum height", () => {
    const choices = [
      { value: "", label: "---------" },
      { value: "m", label: "Эрэгтэй" },
    ];
    const { container } = render(
      <AdminField field={field({ kind: "choice", label: "Хүйс", choices })} value="m" onChange={() => {}} />,
    );
    expect(container.querySelector("[name='name']")?.className ?? "").toContain("min-h-11");
  });

  it("links the error to the control with aria-describedby", () => {
    render(<AdminField field={field({ label: "Нэр" })} value="" error={["Алдаа 1.", "Алдаа 2."]} onChange={() => {}} />);
    const box = screen.getByLabelText("Нэр");
    const describedBy = box.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    const described = document.getElementById(describedBy!);
    expect(described?.textContent).toContain("Алдаа 1.");
    expect(described?.textContent).toContain("Алдаа 2.");
  });

  it("draws no describedby when there is no error", () => {
    render(<AdminField field={field({ label: "Нэр" })} value="" onChange={() => {}} />);
    expect(screen.getByLabelText("Нэр").getAttribute("aria-describedby")).toBeNull();
  });

  it("labels a read-only value without a label-for on a paragraph", () => {
    render(<AdminField field={field({ label: "Код", readonly: true })} value="A-7" onChange={() => {}} />);
    const value = screen.getByText("A-7");
    expect(value.tagName).toBe("P");
    expect(document.getElementById(value.getAttribute("aria-labelledby")!)?.textContent).toBe("Код");
  });
});
