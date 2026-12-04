import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApplyForm } from "./ApplyForm";
import { saveDraft, submitForm } from "./api";
import type { ApplyFieldOut, ApplyPageOut } from "./formState";
import { MSG_FAILED } from "./messages";

const TICK_A = "Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна.";
const TICK_B = "Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна.";

function tickBoth() {
  fireEvent.click(screen.getByLabelText(TICK_A));
  fireEvent.click(screen.getByLabelText(TICK_B));
}

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return { ...actual, saveDraft: vi.fn(), submitForm: vi.fn() };
});

const TOKEN = "a".repeat(20);

function fieldOut(path: string, label: string, over: Partial<ApplyFieldOut> = {}): ApplyFieldOut {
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
    ...over,
  };
}

function pageOut(over: Partial<ApplyPageOut> = {}): ApplyPageOut {
  return {
    person_fields: [
      fieldOut("person.family_name", "Овог", { required: true }),
      fieldOut("person.given_name", "Нэр", { required: true }),
    ],
    education_rows: [],
    family_rows: [],
    contact_fields: [fieldOut("contact.name", "Холбогдох хүний нэр")],
    education_template: { index: "__i__", fields: [fieldOut("education.__i__.org_name", "Сургууль")] },
    family_template: { index: "__i__", fields: [fieldOut("family.__i__.name", "Гэр бүлийн нэр")] },
    notice: "Танай мэдээлэл боловсруулагдана.",
    notice_digest: "digest",
    hr_note: "",
    has_photo: false,
    errors: [],
    agreed_correct: false,
    consent: false,
    max_education: 10,
    max_family: 20,
    ...over,
  };
}

function heading(name: string): HTMLElement {
  return screen.getByRole("heading", { level: 2, name });
}

function next() {
  fireEvent.click(screen.getByRole("button", { name: "Дараах" }));
}

beforeEach(() => {
  vi.mocked(saveDraft).mockResolvedValue({ kind: "saved" });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ApplyForm", () => {
  it("step change focuses the heading and flushes the draft", () => {
    render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    fireEvent.change(screen.getByLabelText(/Овог/), { target: { value: "Бат" } });
    expect(saveDraft).not.toHaveBeenCalled();

    next();

    expect(saveDraft).toHaveBeenCalledTimes(1);
    expect(saveDraft).toHaveBeenCalledWith(
      TOKEN,
      expect.objectContaining({ person: expect.objectContaining({ family_name: "Бат" }) }),
    );
    expect(document.activeElement).toBe(heading("Боловсрол"));
    expect(screen.getByText("2 / 4")).toBeTruthy();
  });

  it("Enter moves to the next step but not on the last step", () => {
    render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    fireEvent.keyDown(screen.getByLabelText(/Овог/), { key: "Enter" });
    expect(heading("Боловсрол")).toBeTruthy();

    next();
    next();
    expect(heading("Шалгах ба илгээх")).toBeTruthy();
    expect(screen.getByText("4 / 4")).toBeTruthy();

    // The last step: Enter in a tick box does nothing (the Send button is the only submit).
    fireEvent.keyDown(screen.getByLabelText("Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна."), { key: "Enter" });
    expect(heading("Шалгах ба илгээх")).toBeTruthy();
    expect(screen.getByText("4 / 4")).toBeTruthy();
  });

  it("a double press sends once", async () => {
    vi.mocked(submitForm).mockReturnValue(new Promise(() => {}));
    const { container } = render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    next();
    next();
    next();
    fireEvent.click(screen.getByLabelText("Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна."));
    fireEvent.click(screen.getByLabelText("Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна."));

    const form = container.querySelector("form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);

    expect(submitForm).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("button", { name: "Илгээх" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a refused result keeps typed values and opens the first error step", async () => {
    vi.mocked(submitForm).mockResolvedValue({
      kind: "refused",
      errors: { "person.family_name": ["Овгоо бөглөнө үү."] },
      whole: ["Шалгаад дахин илгээнэ үү."],
      page: pageOut({ agreed_correct: false, consent: false }),
    });
    const { container } = render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    fireEvent.change(screen.getByLabelText(/Овог/), { target: { value: "Бат" } });
    next();
    next();
    next();
    fireEvent.click(screen.getByLabelText("Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна."));
    fireEvent.click(screen.getByLabelText("Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна."));
    fireEvent.submit(container.querySelector("form") as HTMLFormElement);

    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Шалгаад дахин илгээнэ үү."));
    expect(heading("Хувийн мэдээлэл")).toBeTruthy();
    expect((screen.getByLabelText(/Овог/) as HTMLInputElement).value).toBe("Бат");
    expect(screen.getByText("Овгоо бөглөнө үү.")).toBeTruthy();
    expect(screen.getByText("1 / 4")).toBeTruthy();
  });

  it("hostile text in a value and the HR note stays text", () => {
    const hostile = "<img src=x onerror=alert(1)>";
    const { container } = render(
      <ApplyForm
        token={TOKEN}
        page={pageOut({
          hr_note: hostile,
          person_fields: [fieldOut("person.family_name", "Овог", { value: hostile })],
        })}
        onSubmitted={() => {}}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect((screen.getByLabelText(/Овог/) as HTMLInputElement).value).toBe(hostile);
    expect(screen.getByText(hostile)).toBeTruthy();
  });

  it("the photo never goes in the autosaved draft", () => {
    render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    const file = new File(["x"], "secret-photo.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText("Файл сонгох"), { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText(/Овог/), { target: { value: "Бат" } });
    next();

    expect(saveDraft).toHaveBeenCalledTimes(1);
    const answers = vi.mocked(saveDraft).mock.calls[0][1];
    expect(JSON.stringify(answers)).not.toContain("secret-photo");
    expect(JSON.stringify(answers)).not.toContain("agreed");
    expect(answers.person.family_name).toBe("Бат");
  });

  it("the chosen photo is listed in the summary by its file name", () => {
    render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    fireEvent.change(screen.getByLabelText("Файл сонгох"), {
      target: { files: [new File(["x"], "me.jpg", { type: "image/jpeg" })] },
    });
    next();
    next();
    next();
    expect(heading("Шалгах ба илгээх")).toBeTruthy();
    expect(screen.getByText("Зураг")).toBeTruthy();
    expect(screen.getByText("me.jpg")).toBeTruthy();
  });

  it("after a refusal the ticks come back as the page has them, and Send turns on once both are ticked", async () => {
    vi.mocked(submitForm).mockResolvedValue({
      kind: "refused",
      errors: { "person.family_name": ["Овгоо бөглөнө үү."] },
      whole: [],
      page: pageOut({ agreed_correct: true, consent: false }),
    });
    const { container } = render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    next();
    next();
    next();
    tickBoth();
    fireEvent.submit(container.querySelector("form") as HTMLFormElement);

    await waitFor(() => expect(screen.getByText("1 / 4")).toBeTruthy());
    next();
    next();
    next();
    const send = () => screen.getByRole("button", { name: "Илгээх" }) as HTMLButtonElement;
    expect((screen.getByLabelText(TICK_A) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText(TICK_B) as HTMLInputElement).checked).toBe(false);
    expect(send().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(TICK_B));
    expect(send().disabled).toBe(false);
  });

  it("a failed send keeps the form and the typed values, shows the failed line and allows another send", async () => {
    vi.mocked(submitForm).mockResolvedValue({ kind: "failed", lines: [] });
    const { container } = render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    fireEvent.change(screen.getByLabelText(/Овог/), { target: { value: "Бат" } });
    next();
    next();
    next();
    tickBoth();
    fireEvent.submit(container.querySelector("form") as HTMLFormElement);

    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe(MSG_FAILED));
    expect(heading("Шалгах ба илгээх")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Илгээх" }) as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByLabelText(TICK_A) as HTMLInputElement).checked).toBe(true);
    expect(submitForm).toHaveBeenCalledTimes(1);
    fireEvent.submit(container.querySelector("form") as HTMLFormElement);
    expect(submitForm).toHaveBeenCalledTimes(2);
  });

  it("a refused row error lands on the row it was typed in, past a blank row", async () => {
    vi.mocked(submitForm).mockResolvedValue({
      kind: "refused",
      errors: { "education.0.org_name": ["Сургуулийн нэр урт байна."] },
      whole: [],
      page: pageOut(),
    });
    const { container } = render(<ApplyForm token={TOKEN} page={pageOut()} onSubmitted={() => {}} />);
    next();
    // Row 1 stays blank (dropped from the send); row 2 holds the value the server refuses.
    fireEvent.click(screen.getByRole("button", { name: "+ Боловсрол нэмэх" }));
    fireEvent.click(screen.getByRole("button", { name: "+ Боловсрол нэмэх" }));
    fireEvent.change(screen.getAllByLabelText(/Сургууль/)[1], { target: { value: "Их сургууль" } });
    next();
    next();
    tickBoth();
    fireEvent.submit(container.querySelector("form") as HTMLFormElement);

    await waitFor(() => expect(screen.getByText("Сургуулийн нэр урт байна.")).toBeTruthy());
    expect(heading("Боловсрол")).toBeTruthy();
    const row1 = container.querySelector('[data-row][data-index="0"]') as HTMLElement;
    const row2 = container.querySelector('[data-row][data-index="1"]') as HTMLElement;
    expect(row1.textContent).not.toContain("Сургуулийн нэр урт байна.");
    expect(row2.textContent).toContain("Сургуулийн нэр урт байна.");
  });
});
