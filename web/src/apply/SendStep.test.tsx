import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SendStep } from "./SendStep";
import { summaryOf, type ApplyFieldOut, type FormValues } from "./formState";

afterEach(cleanup);

function field(path: string, label: string, choices: ApplyFieldOut["choices"] = null): ApplyFieldOut {
  return {
    answers_path: path,
    choices,
    errors: [],
    input_type: "text",
    label,
    max_length: 100,
    name: path.split(".").pop() ?? "",
    required: false,
    value: "",
  };
}

const FIELDS = {
  person: [
    field("person.family_name", "Овог"),
    field("person.gender", "Хүйс", [
      { value: "M", label: "Эрэгтэй" },
      { value: "F", label: "Эмэгтэй" },
    ]),
  ],
  education: [field("education.__i__.org_name", "Сургууль")],
  family: [field("family.__i__.name", "Нэр")],
  contact: [field("contact.name", "Холбогдох хүний нэр")],
};

const TICK_A = "Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна.";
const TICK_B = "Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна.";

type Props = Parameters<typeof SendStep>[0];

function renderStep(over: Partial<Props> = {}) {
  const props: Props = {
    groups: [],
    notice: "Мэдээлэл\nБоловсруулна.",
    agreed: false,
    consent: false,
    submitting: false,
    onAgreed: vi.fn(),
    onConsent: vi.fn(),
    ...over,
  };
  render(<SendStep {...props} />);
  return props;
}

const send = () => screen.getByRole("button", { name: "Илгээх" }) as HTMLButtonElement;

describe("SendStep", () => {
  it("SendStep keeps send off until both ticks and off after the first press", () => {
    const first = renderStep();
    expect(send().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(TICK_A));
    expect(first.onAgreed).toHaveBeenCalledWith(true);
    expect(send().disabled).toBe(true);
    cleanup();

    const both = renderStep({ agreed: true, consent: true });
    expect(send().disabled).toBe(false);
    fireEvent.click(screen.getByLabelText(TICK_B));
    expect(both.onConsent).toHaveBeenCalledWith(false);
    cleanup();

    renderStep({ agreed: true, consent: true, submitting: true });
    expect(send().disabled).toBe(true);
  });

  it("summary lists only filled values and says «Мэдээлэл бөглөөгүй байна.» when empty", () => {
    const values: FormValues = {
      person: { family_name: "Бат", gender: "F" },
      contact: {},
      education: [{ org_name: "" }, { org_name: "Их сургууль" }],
      family: [],
    };
    renderStep({ groups: summaryOf(values, FIELDS) });
    expect(screen.getByText("Овог")).toBeTruthy();
    expect(screen.getByText("Бат")).toBeTruthy();
    // A choice is shown by its label; an empty box is left out; rows keep their place in the list.
    expect(screen.getByText("Эмэгтэй")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 4, name: "Боловсрол 2" })).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 4, name: "Боловсрол 1" })).toBeNull();
    expect(screen.queryByText("Холбогдох хүний нэр")).toBeNull();
    expect(screen.queryByText("Мэдээлэл бөглөөгүй байна.")).toBeNull();
    cleanup();

    renderStep({ groups: summaryOf({ person: {}, contact: {}, education: [], family: [] }, FIELDS) });
    expect(screen.getByText("Мэдээлэл бөглөөгүй байна.")).toBeTruthy();
  });

  it("shows the notice with its line breaks kept and the two ticks", () => {
    const { container } = render(<SendStep groups={[]} notice={"Эхний мөр\nХоёр дахь мөр"} agreed={false} consent={false} submitting={false} onAgreed={() => {}} onConsent={() => {}} />);
    const notice = container.querySelector("div.whitespace-pre-line") as HTMLElement;
    expect(notice.textContent).toBe("Эхний мөр\nХоёр дахь мөр");
    expect(screen.getByRole("heading", { level: 3, name: "Оруулсан мэдээлэл" })).toBeTruthy();
    expect(screen.getByLabelText(TICK_A)).toBeTruthy();
    expect(screen.getByLabelText(TICK_B)).toBeTruthy();
  });
});
