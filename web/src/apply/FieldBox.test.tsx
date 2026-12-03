import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FieldBox } from "./FieldBox";
import type { ApplyFieldOut } from "./formState";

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

afterEach(cleanup);

describe("FieldBox", () => {
  it("shows the star, the error and aria-invalid", () => {
    const { container } = render(
      <FieldBox field={field({ errors: ["Заавал бөглөнө."] })} value="" onChange={() => {}} />,
    );
    const star = screen.getByText("*");
    expect(star.className).toContain("text-red-600");
    const input = screen.getByLabelText(/Овог/) as HTMLInputElement;
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("maxlength")).toBe("100");
    expect(screen.getByText("Заавал бөглөнө.").className).toContain("text-xs");
    const wrapper = container.firstElementChild as HTMLElement;
    expect(wrapper.hasAttribute("data-has-error")).toBe(true);
  });

  it("ties each error line to its input with aria-describedby", () => {
    render(<FieldBox field={field({ errors: ["Заавал бөглөнө."] })} value="" onChange={() => {}} />);
    const input = screen.getByLabelText(/Овог/) as HTMLInputElement;
    const described = input.getAttribute("aria-describedby") ?? "";
    expect(described).not.toBe("");
    const text = described.split(" ").map((id) => document.getElementById(id)?.textContent ?? "");
    expect(text).toEqual(["Заавал бөглөнө."]);
  });

  it("has no star, error or aria-invalid when the field is fine", () => {
    const { container } = render(
      <FieldBox field={field({ required: false })} value="Бат" onChange={() => {}} />,
    );
    expect(screen.queryByText("*")).toBeNull();
    const input = screen.getByLabelText("Овог") as HTMLInputElement;
    expect(input.hasAttribute("aria-invalid")).toBe(false);
    expect((container.firstElementChild as HTMLElement).hasAttribute("data-has-error")).toBe(false);
    expect(input.value).toBe("Бат");
  });

  it("uses a native date box for a date and reports typing", () => {
    const onChange = vi.fn();
    render(
      <FieldBox field={field({ input_type: "date", label: "Төрсөн огноо", name: "birth_date" })} value="" onChange={onChange} />,
    );
    const input = screen.getByLabelText(/Төрсөн огноо/) as HTMLInputElement;
    expect(input.type).toBe("date");
    fireEvent.change(input, { target: { value: "1990-02-03" } });
    expect(onChange).toHaveBeenCalledWith("1990-02-03");
  });
});

describe("choice field", () => {
  it("choice field renders its options with the blank first", () => {
    const onChange = vi.fn();
    const choices = [
      { value: "M", label: "Эрэгтэй" },
      { value: "F", label: "Эмэгтэй" },
    ];
    const { unmount } = render(
      <FieldBox field={field({ choices, label: "Хүйс", name: "gender" })} value="F" onChange={onChange} />,
    );
    const select = screen.getByLabelText(/Хүйс/) as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["", "M", "F"]);
    expect(select.value).toBe("F");
    fireEvent.change(select, { target: { value: "M" } });
    expect(onChange).toHaveBeenCalledWith("M");
    unmount();

    // The server already sends a blank entry first: it is not added twice.
    render(
      <FieldBox
        field={field({ choices: [{ value: "", label: "" }, ...choices], label: "Хүйс", name: "gender" })}
        value=""
        onChange={onChange}
      />,
    );
    const again = screen.getByLabelText(/Хүйс/) as HTMLSelectElement;
    expect(Array.from(again.options).map((o) => o.value)).toEqual(["", "M", "F"]);
  });
});
