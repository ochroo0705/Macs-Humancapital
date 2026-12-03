import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApplyApp } from "./ApplyApp";
import type { ApplyFieldOut, ApplyPageOut } from "./formState";

const TOKEN = "a".repeat(20);
const TICK_A = "Оруулсан мэдээлэл бодит, зөв гэдгийг баталж байна.";
const TICK_B = "Дээрх мэдээллийг боловсруулахыг зөвшөөрч байна.";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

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

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response>;

// Stubs every call to the API. The submit handlers are a queue: each send takes the next answer.
function stubApi(load: Handler, submits: Handler[] = []) {
  const queue = [...submits];
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (method === "GET") return load(url, init);
    if (url.endsWith("/draft")) return json(200, {});
    const next = queue.shift();
    if (!next) throw new Error("unexpected submit");
    return next(url, init);
  });
}

function openAt(path: string) {
  window.history.replaceState(null, "", path);
}

// Walks from step 1 to the last step and ticks both boxes.
function goToSendWithTicks() {
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getByRole("button", { name: "Дараах" }));
  fireEvent.click(screen.getByLabelText(TICK_A));
  fireEvent.click(screen.getByLabelText(TICK_B));
}

beforeEach(() => {
  openAt(`/apply/${TOKEN}/`);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  openAt("/");
});

describe("ApplyApp", () => {
  it("a bad path shows not found and makes no request", async () => {
    openAt("/apply/short/");
    const spy = vi.spyOn(globalThis, "fetch");
    render(<ApplyApp />);
    expect(await screen.findByRole("heading", { name: "Холбоос олдсонгүй" })).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it("404 shows not found and 429 shows the too-many page", async () => {
    stubApi(() => json(404, { detail: "x" }));
    const first = render(<ApplyApp />);
    expect(await screen.findByRole("heading", { name: "Холбоос олдсонгүй" })).toBeTruthy();
    first.unmount();
    vi.restoreAllMocks();

    stubApi(() => json(429, { detail: "x" }));
    render(<ApplyApp />);
    expect(await screen.findByRole("heading", { name: "Хэт олон оролдлого хийлээ" })).toBeTruthy();
    expect(screen.getByText("Хэсэг хугацааны дараа дахин оролдоно уу.")).toBeTruthy();
  });

  it("open link shows step 1 with the HR note", async () => {
    stubApi(() => json(200, { state: "open", page: pageOut({ hr_note: "Шинэ ажилтан" }) }));
    render(<ApplyApp />);
    expect(await screen.findByRole("heading", { name: "Ажилтны мэдээллийн маягт" })).toBeTruthy();
    expect(screen.getByText("HR-ийн тэмдэглэл")).toBeTruthy();
    expect(screen.getByText("Шинэ ажилтан")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Хувийн мэдээлэл" })).toBeTruthy();
    expect(screen.getByText("1 / 4")).toBeTruthy();
  });

  it("closed link shows the closed page", async () => {
    stubApi(() => json(200, { state: "closed" }));
    render(<ApplyApp />);
    expect(await screen.findByRole("heading", { name: "Энэ холбоос хаагдсан байна" })).toBeTruthy();
    expect(document.title).toBe("Холбоос хаагдсан");
  });

  it("send success shows the done page", async () => {
    stubApi(() => json(200, { state: "open", page: pageOut() }), [() => json(200, { state: "done" })]);
    render(<ApplyApp />);
    await screen.findByRole("heading", { name: "Хувийн мэдээлэл" });
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    expect(await screen.findByRole("heading", { name: "Баярлалаа" })).toBeTruthy();
    expect(screen.getByText("Энэ хуудсыг хаж болно.")).toBeTruthy();
  });

  it("a refused send keeps every typed value, opens the first error step and shows the line", async () => {
    stubApi(
      () => json(200, { state: "open", page: pageOut() }),
      [
        () =>
          json(200, {
            state: "open",
            ok: false,
            errors: { "person.family_name": ["Овог заавал бөглөнө."] },
            whole: ["Мэдээллээ дахин шалгана уу."],
            page: pageOut({
              person_fields: [
                fieldOut("person.family_name", "Овог", { required: true, errors: ["Овог заавал бөглөнө."] }),
                fieldOut("person.given_name", "Нэр", { required: true }),
              ],
            }),
          }),
      ],
    );
    render(<ApplyApp />);
    const family = (await screen.findByLabelText("Овог", { exact: false })) as HTMLInputElement;
    fireEvent.change(family, { target: { value: "Бат" } });
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));

    // Wait for the field itself: the summary card on the send step also reads "Хувийн мэдээлэл", so a heading query
    // can match before the refusal has moved the form back to step 1.
    const back = (await screen.findByLabelText("Овог", { exact: false })) as HTMLInputElement;
    expect(back.value).toBe("Бат");
    expect(screen.getByRole("heading", { level: 2, name: "Хувийн мэдээлэл" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Мэдээллээ дахин шалгана уу.");
  });

  it("a refusal with the notice unchanged keeps both ticks", async () => {
    stubApi(
      () => json(200, { state: "open", page: pageOut() }),
      [
        () =>
          json(200, {
            state: "open",
            ok: false,
            errors: {},
            whole: ["Нэг талбарыг дахин шалгана уу."],
            page: pageOut({ agreed_correct: true, consent: true }),
          }),
      ],
    );
    render(<ApplyApp />);
    await screen.findByRole("heading", { level: 2, name: "Хувийн мэдээлэл" });
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    await screen.findByText("Нэг талбарыг дахин шалгана уу.");

    for (let i = 0; i < 3; i++) fireEvent.click(screen.getByRole("button", { name: "Дараах" }));
    expect((screen.getByLabelText(TICK_A) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText(TICK_B) as HTMLInputElement).checked).toBe(true);
  });

  it("a second send answered done shows the done page", async () => {
    stubApi(
      () => json(200, { state: "open", page: pageOut() }),
      [() => Promise.reject(new TypeError("network down")), () => json(200, { state: "done" })],
    );
    render(<ApplyApp />);
    await screen.findByRole("heading", { name: "Хувийн мэдээлэл" });
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    expect(await screen.findByText("Хадгалагдсангүй, дахин оролдоно")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    expect(await screen.findByRole("heading", { name: "Баярлалаа" })).toBeTruthy();
  });

  it("a notice change clears both ticks", async () => {
    stubApi(
      () => json(200, { state: "open", page: pageOut() }),
      [
        () =>
          json(200, {
            state: "open",
            ok: false,
            errors: {},
            whole: ["Танай мэдээлэл өөрчлөгдсөн байна."],
            page: pageOut({ notice: "Шинэ текст", agreed_correct: false, consent: false }),
          }),
      ],
    );
    render(<ApplyApp />);
    await screen.findByRole("heading", { name: "Хувийн мэдээлэл" });
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    await screen.findByText("Танай мэдээлэл өөрчлөгдсөн байна.");

    for (let i = 0; i < 3; i++) fireEvent.click(screen.getByRole("button", { name: "Дараах" }));
    expect((screen.getByLabelText(TICK_A) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByLabelText(TICK_B) as HTMLInputElement).checked).toBe(false);
  });

  it("title follows the page", async () => {
    stubApi(() => json(200, { state: "open", page: pageOut() }), [() => json(200, { state: "done" })]);
    render(<ApplyApp />);
    await screen.findByRole("heading", { name: "Хувийн мэдээлэл" });
    expect(document.title).toBe("Ажилтны мэдээллийн маягт");
    goToSendWithTicks();
    fireEvent.click(screen.getByRole("button", { name: "Илгээх" }));
    await screen.findByRole("heading", { name: "Баярлалаа" });
    expect(document.title).toBe("Баярлалаа");
  });

  it("a failed load shows the red line and a retry that loads again", async () => {
    let calls = 0;
    stubApi(() => {
      calls += 1;
      if (calls === 1) throw new TypeError("offline");
      return json(200, { state: "closed" });
    });
    render(<ApplyApp />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Дахин оролдох" }));
    expect(await screen.findByRole("heading", { name: "Энэ холбоос хаагдсан байна" })).toBeTruthy();
    expect(calls).toBe(2);
  });
});
