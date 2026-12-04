import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CompanyField, CompanyValues } from "../../../api/adminCompany";
import { LetterheadBlock, type LetterheadBlockProps } from "./LetterheadBlock";

// The seven letterhead fields and the logo box of the letterhead section. The logo is the file field, which
// CompanyFields does not draw; LetterheadBlock draws it itself.
function field(overrides: Partial<CompanyField>): CompanyField {
  return {
    name: "x",
    label: "x",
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

const FIELDS: CompanyField[] = [
  field({ name: "letterhead_logo", kind: "file", label: "Лого" }),
  field({ name: "letterhead_lines", kind: "textarea", label: "Бланкны мөр", value: "{company_name}" }),
  field({ name: "letterhead_logo_place", kind: "choice", label: "Лого байрлал", choices: [["left", "Зүүн"], ["logo_only", "Зөвхөн лого"]] }),
  field({ name: "letterhead_text_align", kind: "choice", label: "Текстийн зохиралт", choices: [["left", "Зүүн"], ["center", "Төв"]] }),
  field({ name: "letterhead_logo_size", kind: "choice", label: "Логын хэмжээ", choices: [["small", "Жижиг"], ["medium", "Дунд"]] }),
  field({ name: "letterhead_rule", kind: "checkbox", label: "Доод шугам" }),
  field({ name: "letterhead_every_page", kind: "checkbox", label: "Хуудас бүрт" }),
];

const VALUES: CompanyValues = {
  name: "Инфо ХХК",
  director_name: "Б. Болд",
  letterhead_lines: "{company_name}",
  letterhead_logo_place: "left",
  letterhead_text_align: "left",
  letterhead_logo_size: "medium",
  letterhead_rule: false,
  letterhead_every_page: false,
};

const MB = 1024 * 1024;

function makeFile(name: string, bytes: number, type = "image/png"): File {
  const file = new File(["x"], name, { type });
  Object.defineProperty(file, "size", { value: bytes });
  return file;
}

function props(overrides: Partial<LetterheadBlockProps> = {}): LetterheadBlockProps {
  return {
    fields: FIELDS,
    values: VALUES,
    errors: {},
    disabled: false,
    form: { has_logo: false, logo_name: "" },
    logo: null,
    logoClear: false,
    onChange: vi.fn(),
    onLogo: vi.fn(),
    onLogoClear: vi.fn(),
    ...overrides,
  };
}

afterEach(() => cleanup());

describe("LetterheadBlock", () => {
  it("redraws the preview in the same render as a typed line", () => {
    // A small holder keeps the values, as the page does, so the preview is drawn from what the page now holds.
    function Holder() {
      const [values, setValues] = useState<CompanyValues>(VALUES);
      return (
        <LetterheadBlock
          {...props({
            values,
            onChange: (name, value) => setValues((prev) => ({ ...prev, [name]: value })),
          })}
        />
      );
    }
    render(<Holder />);
    fireEvent.change(screen.getByLabelText("Бланкны мөр"), { target: { value: "Шинэ мөр" } });
    const paper = screen.getByRole("img", { name: "Тушаалын дээд хэсгийн урьдчилсан харагдац" });
    expect(paper.textContent).toContain("Шинэ мөр");
  });

  it("shows the Django help line under the preview", () => {
    render(<LetterheadBlock {...props()} />);
    expect(
      screen.getByText(
        "Лого зурагт харагдахгүй, оронд нь «Лого» гэж харагдана. Тохиргоо өөрчлөгдөх бүрт урьдчилсан харагдах хэсэг шинэчлэгдэнэ.",
      ),
    ).toBeTruthy();
  });

  it("shows the stored logo name, or that no logo is stored", () => {
    const { rerender } = render(<LetterheadBlock {...props({ form: { has_logo: true, logo_name: "blank.png" } })} />);
    expect(screen.getByText("Лого оруулсан: blank.png")).toBeTruthy();
    rerender(<LetterheadBlock {...props({ form: { has_logo: false, logo_name: "" } })} />);
    expect(screen.getByText("Лого оруулаагүй")).toBeTruthy();
  });

  it("refuses a file over 2 MB with the Django text and does not pass it on", () => {
    const onLogo = vi.fn();
    render(<LetterheadBlock {...props({ onLogo })} />);
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [makeFile("big.png", 3 * MB)] } });
    expect(screen.getByText("Лого 2 МБ-аас ихгүй байх ёстой.")).toBeTruthy();
    expect(onLogo).not.toHaveBeenCalled();
  });

  it("passes a file of 2 MB or less on and unticks clear", () => {
    const onLogo = vi.fn();
    const onLogoClear = vi.fn();
    const file = makeFile("ok.png", 2 * MB);
    render(<LetterheadBlock {...props({ onLogo, onLogoClear, logoClear: true, form: { has_logo: true, logo_name: "old.png" } })} />);
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [file] } });
    expect(onLogo).toHaveBeenCalledWith(file);
    expect(onLogoClear).toHaveBeenCalledWith(false);
  });

  it("disables clear when there is no stored logo", () => {
    render(<LetterheadBlock {...props({ form: { has_logo: false, logo_name: "" } })} />);
    expect((screen.getByLabelText("Лого устгах") as HTMLInputElement).disabled).toBe(true);
  });

  it("disables clear once a file is chosen, so a new file and a clear cannot be sent together", () => {
    const { rerender } = render(<LetterheadBlock {...props({ form: { has_logo: true, logo_name: "old.png" } })} />);
    expect((screen.getByLabelText("Лого устгах") as HTMLInputElement).disabled).toBe(false);
    rerender(
      <LetterheadBlock
        {...props({ form: { has_logo: true, logo_name: "old.png" }, logo: makeFile("new.png", 1000), logoClear: false })}
      />,
    );
    expect((screen.getByLabelText("Лого устгах") as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText("new.png")).toBeTruthy();
  });

  it("disables the file button with the whole block", () => {
    render(<LetterheadBlock {...props({ disabled: true })} />);
    expect((screen.getByLabelText("Файл сонгох") as HTMLInputElement).disabled).toBe(true);
  });

  it("shows the server's error for the logo under the logo box", () => {
    render(<LetterheadBlock {...props({ errors: { letterhead_logo: ["Лого зөвхөн PNG эсвэл JPG форматтай байх ёстой."] } })} />);
    expect(screen.getByText("Лого зөвхөн PNG эсвэл JPG форматтай байх ёстой.")).toBeTruthy();
  });

  it("passes a tick of clear on as onLogoClear(true) when a stored logo can be cleared", () => {
    const onLogoClear = vi.fn();
    render(<LetterheadBlock {...props({ onLogoClear, form: { has_logo: true, logo_name: "old.png" } })} />);
    fireEvent.click(screen.getByLabelText("Лого устгах"));
    expect(onLogoClear).toHaveBeenCalledWith(true);
  });

  it("does not pass a clear on with no stored logo, even when the box is clicked", () => {
    const onLogoClear = vi.fn();
    render(<LetterheadBlock {...props({ onLogoClear, form: { has_logo: false, logo_name: "" } })} />);
    fireEvent.click(screen.getByLabelText("Лого устгах"));
    expect(onLogoClear).not.toHaveBeenCalledWith(true);
  });

  it("does not pass a clear on while a file is chosen", () => {
    const onLogoClear = vi.fn();
    render(
      <LetterheadBlock
        {...props({ onLogoClear, form: { has_logo: true, logo_name: "old.png" }, logo: makeFile("new.png", 1000) })}
      />,
    );
    fireEvent.click(screen.getByLabelText("Лого устгах"));
    expect(onLogoClear).not.toHaveBeenCalledWith(true);
  });

  it("refuses a file of 2 MB + 1 byte and accepts exactly 2 MB", () => {
    const onLogo = vi.fn();
    const { unmount } = render(<LetterheadBlock {...props({ onLogo })} />);
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [makeFile("edge.png", 2 * MB + 1)] } });
    expect(screen.getByText("Лого 2 МБ-аас ихгүй байх ёстой.")).toBeTruthy();
    expect(onLogo).not.toHaveBeenCalled();
    unmount();

    const onLogoExact = vi.fn();
    render(<LetterheadBlock {...props({ onLogo: onLogoExact })} />);
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [makeFile("exact.png", 2 * MB)] } });
    expect(onLogoExact).toHaveBeenCalledTimes(1);
  });

  it("keeps the previously chosen file and the clear state when an oversize file is refused", () => {
    const onLogo = vi.fn();
    const onLogoClear = vi.fn();
    const previous = makeFile("kept.png", 1000);
    render(
      <LetterheadBlock
        {...props({ onLogo, onLogoClear, logo: previous, logoClear: false, form: { has_logo: true, logo_name: "old.png" } })}
      />,
    );
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [makeFile("big.png", 3 * MB)] } });
    expect(screen.getByText("Лого 2 МБ-аас ихгүй байх ёстой.")).toBeTruthy();
    expect(onLogo).not.toHaveBeenCalled();
    expect(onLogoClear).not.toHaveBeenCalled();
    expect(screen.getByText("kept.png")).toBeTruthy();
    expect(screen.getByLabelText("Лого устгах")).toHaveProperty("disabled", true);
  });

  it("shows the stored state without a name when the logo name is empty", () => {
    render(<LetterheadBlock {...props({ form: { has_logo: true, logo_name: "" } })} />);
    expect(screen.getByText("Лого оруулсан")).toBeTruthy();
  });

  it("gives the preview the page's measured header offset, not a fixed class", () => {
    render(<LetterheadBlock {...props()} />);
    const preview = screen.getByRole("img", { name: "Тушаалын дээд хэсгийн урьдчилсан харагдац" }).closest("[style*='company-nav-top']");
    expect(preview).not.toBeNull();
    expect(preview?.className).not.toMatch(/\blg:top-4\b/);
  });

  it("empties the file input after an oversize file is refused, so the same file can be chosen again", () => {
    const { container } = render(<LetterheadBlock {...props()} />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const setValue = vi.fn();
    Object.defineProperty(input, "value", { configurable: true, get: () => "", set: setValue });
    fireEvent.change(input, { target: { files: [makeFile("big.png", 2 * MB + 1)] } });
    expect(setValue).toHaveBeenCalledWith("");
  });
});
