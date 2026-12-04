// AnswerCard: one answer card of the assistant panel, drawn from the card the server builds (app/assistant/answer_card.py).
// The Mongolian texts are copied from the Django templates (assistant/templates/assistant/_answer.html and friends).
// Every string is text: a hostile headline or SQL cell is shown as text, never as markup.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, useLocation } from "react-router";
import type { AssistantCard, AssistantPickBody } from "../../api/assistant";
import type { PaletteOpenOut } from "../../api/palette";
import { WorkspaceWriteError } from "../../api/assistantWorkspace";
import { PalettePopupsContext, type PalettePopupsApi } from "../palette/PalettePopups";
import { AnswerCard } from "./AnswerCard";

// The hand-off hook: a stub whose pending state and mutate function each test sets (no query client in these tests).
const handOff = vi.hoisted(() => ({
  mutateAsync: vi.fn(),
  isPending: false,
}));

vi.mock("../../api/assistantWorkspace", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api/assistantWorkspace")>()),
  useOpenFromQuestion: () => handOff,
}));

beforeEach(() => {
  handOff.mutateAsync = vi.fn();
  handOff.isPending = false;
});

afterEach(() => {
  cleanup();
});

// Shows the router's current path, so a test can see where the hand-off went.
function LocationProbe() {
  const { pathname } = useLocation();
  return <output data-testid="loc">{pathname}</output>;
}

type Overrides = Partial<AssistantCard>;

// A full card with every field empty; a test overrides only what it draws.
function makeCard(overrides: Overrides = {}): AssistantCard {
  return {
    kind: "message",
    question_id: 0,
    context: null,
    headline: "",
    lead: "",
    lines: [],
    note: "",
    chips: [],
    people: [],
    people_more: false,
    links: [],
    choices: [],
    not_applied: [],
    sql: null,
    workspace_ok: false,
    can_verify: false,
    people_heading: "",
    hint: "",
    ask_note: "",
    ask_more: "",
    open_parts: [],
    more_note: "",
    ...overrides,
  };
}

const POPUP_OPEN: PaletteOpenOut = {
  employee: 7,
  event_type: null,
  kind: "popup",
  order: null,
  path: "",
  popup: "leave_request",
  year: null,
};

const PICK: AssistantPickBody = {
  query: "",
  param: "employee",
  id: 3,
  rest: [],
  want: "list",
  chart_kind: "",
  chart_by: "",
};

function renderCard(card: AssistantCard, extra: { followDisabled?: boolean; verified?: boolean } = {}) {
  const popups: PalettePopupsApi = { open: vi.fn() };
  const onFollow = vi.fn();
  const onVerify = vi.fn();
  const onNavigate = vi.fn();
  const utils = render(
    <MemoryRouter>
      <PalettePopupsContext.Provider value={popups}>
        <AnswerCard
          card={card}
          onFollow={onFollow}
          onVerify={onVerify}
          onNavigate={onNavigate}
          followDisabled={extra.followDisabled ?? false}
          verified={extra.verified ?? false}
        />
      </PalettePopupsContext.Provider>
      <LocationProbe />
    </MemoryRouter>,
  );
  return { ...utils, popups, onFollow, onVerify, onNavigate };
}

describe("AnswerCard root", () => {
  it("is a status region with the answer marker", () => {
    const { container } = renderCard(makeCard({ kind: "message", headline: "Энэ асуултад хариулт олдсонгүй. Асуултаа өөрөөр бичээд үзнэ үү." }));
    const root = container.querySelector("[data-assistant-answer]");
    expect(root).not.toBeNull();
    expect(root?.getAttribute("role")).toBe("status");
    expect(root?.className).toContain("bg-violet-50");
    expect(root?.className).not.toContain("dark:");
  });
});

describe("AnswerCard entry", () => {
  it("draws the title, the numbered steps, the job line, the note and the primary link", () => {
    renderCard(
      makeCard({
        kind: "entry",
        headline: "Ээлжийн амралт авах",
        lines: ["Хүсэлтээ гаргана.", "Удирдлагад очно."],
        people: [{ name: "Бат Дорж", job: "Нярав · Санхүү", initials: "БД", left: false, link: null }],
        note: "Жилийн эрх шалгана.",
        links: [{ label: "Нээх →", path: "/leave/", open: null }],
      }),
    );
    expect(screen.getByText("Ээлжийн амралт авах").className).toContain("font-semibold");
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(["Хүсэлтээ гаргана.", "Удирдлагад очно."]);
    expect(screen.getByText("Нярав · Санхүү")).toBeTruthy();
    expect(screen.getByText("Жилийн эрх шалгана.")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Нээх →" });
    expect(link.getAttribute("href")).toBe("/leave/");
    expect(link.className).toContain("bg-violet-600");
  });

  it("a single-person entry shows the job line and the «Нээх: <name> →» primary link, with no people block", () => {
    renderCard(
      makeCard({
        kind: "entry",
        headline: "Ажилтны хугацаа",
        people: [{ name: "Бат Дорж", job: "Нярав · Санхүү", initials: "БД", left: false, link: null }],
        links: [{ label: "Нээх: Бат Дорж →", path: "/employees/1/", open: null }],
      }),
    );
    expect(screen.getByText("Нярав · Санхүү")).toBeTruthy();
    const link = screen.getByRole("link", { name: "Нээх: Бат Дорж →" });
    expect(link.getAttribute("href")).toBe("/employees/1/");
    expect(link.className).toContain("bg-violet-600");
    expect(screen.queryByText("Аль ажилтан бэ?")).toBeNull();
  });

  it("a card link with a protocol-relative or javascript: path renders its label as text, with no anchor", () => {
    const { container } = renderCard(
      makeCard({
        kind: "entry",
        headline: "Холбоос",
        people_heading: "Аль ажилтан бэ?",
        people: [
          {
            name: "Бат Дорж",
            job: "",
            initials: "БД",
            left: false,
            link: { label: "Бат Дорж", path: "//evil.example/x", open: null },
          },
        ],
        links: [{ label: "Нээх: javascript →", path: "javascript:alert(1)", open: null }],
      }),
    );
    expect(container.querySelector("a")).toBeNull();
    expect(screen.getByText("Бат Дорж")).toBeTruthy();
    expect(screen.getByText("Нээх: javascript →")).toBeTruthy();
  });

  it("draws the lead as a paragraph before the numbered steps, which are not inside the lead", () => {
    const { container } = renderCard(
      makeCard({
        kind: "entry",
        headline: "Ээлжийн амралт авах",
        lead: "Дараах алхмуудыг дагана уу.",
        lines: ["Хүсэлтээ гаргана.", "Удирдлагад очно."],
      }),
    );
    const lead = screen.getByText("Дараах алхмуудыг дагана уу.");
    expect(lead.tagName).toBe("P");
    expect(lead.className).toContain("mt-1");
    expect(lead.closest("ol")).toBeNull();
    const ol = container.querySelector("ol");
    expect(ol).not.toBeNull();
    expect(ol?.querySelectorAll("li")).toHaveLength(2);
    expect(ol?.querySelector("li")?.textContent).toBe("Хүсэлтээ гаргана.");
    expect(lead.compareDocumentPosition(ol as Element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Хүсэлтээ гаргана.",
      "Удирдлагад очно.",
    ]);
  });

  it("draws no lead paragraph when the card has no lead", () => {
    const { container } = renderCard(makeCard({ kind: "entry", headline: "Гарчиг", lines: ["Алхам нэг."] }));
    expect(container.querySelectorAll("p.mt-1")).toHaveLength(0);
    expect(screen.getByRole("listitem").textContent).toBe("Алхам нэг.");
  });

  it("lists several people with a Гарсан badge on a left person, then «… бусад» and the «Эсвэл:» link", () => {
    renderCard(
      makeCard({
        kind: "entry",
        headline: "Ажилтны мэдээлэл",
        people_heading: "Аль ажилтан бэ?",
        people: [
          {
            name: "Бат Дорж",
            job: "Нярав",
            initials: "БД",
            left: false,
            link: { label: "Бат Дорж", path: "/employees/1/", open: null },
          },
          {
            name: "Оюун Саран",
            job: "",
            initials: "ОС",
            left: true,
            link: { label: "Оюун Саран", path: "/employees/2/", open: null },
          },
        ],
        people_more: true,
        links: [
          { label: "… бусад", path: "/reports/staff-list/", open: null },
          { label: "Эсвэл: Тайлан →", path: "/reports/x/", open: null },
        ],
      }),
    );
    expect(screen.getByText("Аль ажилтан бэ?")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Бат Дорж/ }).getAttribute("href")).toBe("/employees/1/");
    expect(screen.getByRole("link", { name: /Оюун Саран/ }).getAttribute("href")).toBe("/employees/2/");
    expect(screen.getByText("Гарсан")).toBeTruthy();
    expect(screen.getByRole("link", { name: "… бусад" }).getAttribute("href")).toBe("/reports/staff-list/");
    const also = screen.getByRole("link", { name: "Эсвэл: Тайлан →" });
    expect(also.className).toContain("text-xs");
    expect(also.className).not.toContain("bg-violet-600");
  });

  it("shows the hint when a person-bound entry names nobody", () => {
    renderCard(
      makeCard({
        kind: "entry",
        headline: "Ажилтны хугацаа",
        hint: "Ажилтныг жагсаалтаас олж нээнэ үү.",
        links: [{ label: "Нээх →", path: "/employees/", open: null }],
      }),
    );
    expect(screen.getByText("Ажилтныг жагсаалтаас олж нээнэ үү.")).toBeTruthy();
  });
});

describe("AnswerCard table", () => {
  it("a list shows the count line, the chips and the chart and table links", () => {
    renderCard(
      makeCard({
        kind: "table",
        headline: "График нээхэд бэлэн: 12 хүн · Хэлтэс · багана.",
        chips: ["Хэлтэс: Санхүү", "Байрлал: Нярав"],
        links: [
          { label: "График нээх →", path: "/reports/staff-list/?layout=chart", open: null },
          { label: "Хүснэгт нээх →", path: "/reports/staff-list/", open: null },
        ],
      }),
    );
    expect(screen.getByText("График нээхэд бэлэн: 12 хүн · Хэлтэс · багана.")).toBeTruthy();
    const chips = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(chips).toEqual(["Хэлтэс: Санхүү", "Байрлал: Нярав"]);
    const chart = screen.getByRole("link", { name: "График нээх →" });
    const table = screen.getByRole("link", { name: "Хүснэгт нээх →" });
    expect(chart.className).toContain("bg-violet-600");
    expect(table.className).toContain("border-violet-200");
    expect(table.getAttribute("href")).toBe("/reports/staff-list/");
  });

  it("a list without a chart shows only the table link as the primary button", () => {
    renderCard(
      makeCard({
        kind: "table",
        headline: "Ажилтны хүснэгт шүүлтүүртэй нээхэд бэлэн: 3 хүн.",
        links: [{ label: "Хүснэгт нээх →", path: "/reports/staff-list/", open: null }],
      }),
    );
    expect(screen.getByRole("link", { name: "Хүснэгт нээх →" }).className).toContain("bg-violet-600");
    expect(screen.queryByRole("link", { name: "График нээх →" })).toBeNull();
  });

  it("an ask shows one button per choice that calls onFollow with the choice, and the ask lines", () => {
    const choices = [
      { name: "Бат Дорж", pick: PICK },
      { name: "Бат Эрдэнэ", pick: { ...PICK, id: 4 } },
    ];
    const { onFollow } = renderCard(
      makeCard({
        kind: "table",
        headline: "Аль ажилтан вэ?",
        choices,
        ask_note: "Сонгосны дараа хүснэгт нээгдэнэ.",
        ask_more: "Өөр нэр бол асуултаа дэлгэрэнгүй бичнэ үү.",
      }),
    );
    expect(screen.getByText("Аль ажилтан вэ?").className).toContain("font-semibold");
    fireEvent.click(screen.getByRole("button", { name: "Бат Эрдэнэ" }));
    expect(onFollow).toHaveBeenCalledWith(choices[1]);
    expect(screen.getByText("Сонгосны дараа хүснэгт нээгдэнэ.")).toBeTruthy();
    expect(screen.getByText("Өөр нэр бол асуултаа дэлгэрэнгүй бичнэ үү.")).toBeTruthy();
  });

  it("disables every choice button when followDisabled", () => {
    renderCard(
      makeCard({
        kind: "table",
        headline: "Аль ажилтан вэ?",
        choices: [
          { name: "Бат Дорж", pick: PICK },
          { name: "Бат Эрдэнэ", pick: PICK },
        ],
        ask_note: "Сонгосны дараа хүснэгт нээгдэнэ.",
      }),
      { followDisabled: true },
    );
    expect((screen.getByRole("button", { name: "Бат Дорж" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Бат Эрдэнэ" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows the not-applied lines under the note heading", () => {
    const { container } = renderCard(
      makeCard({
        kind: "table",
        headline: "Ажилтны хүснэгт шүүлтүүртэй нээхэд бэлэн: 3 хүн.",
        not_applied: ["Цалингийн шүүлтүүр"],
      }),
    );
    const note = container.querySelector('[role="note"]');
    expect(note).not.toBeNull();
    expect(note?.textContent).toContain("Хэрэглэж чадаагүй:");
    expect(note?.textContent).toContain("Цалингийн шүүлтүүр");
  });

  it("a denied table with only not-applied lines is never blank", () => {
    const { container } = renderCard(
      makeCard({ kind: "table", not_applied: ["Цалингийн шүүлтүүр"] }),
    );
    expect(container.querySelector('[role="note"]')).not.toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("AnswerCard field", () => {
  it("a value names its person, shows the field line and the open link", () => {
    renderCard(
      makeCard({
        kind: "field",
        headline: "Утасны дугаар: 99112233",
        people: [{ name: "Бат Дорж", job: "Нярав", initials: "БД", left: false, link: null }],
        links: [{ label: "Нээх →", path: "/employees/1/", open: null }],
      }),
    );
    expect(screen.getByText("Бат Дорж").className).toContain("font-semibold");
    expect(screen.getByText("Нярав")).toBeTruthy();
    expect(screen.getByText("Утасны дугаар: 99112233")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Нээх →" }).getAttribute("href")).toBe("/employees/1/");
  });

  it("a who question shows only the question line", () => {
    renderCard(makeCard({ kind: "field", headline: "Хэний мэдээллийг?" }));
    const line = screen.getByText("Хэний мэдээллийг?");
    expect(line.className).toContain("font-medium");
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("a pick lists its people as links with the heading and the narrow-down note", () => {
    renderCard(
      makeCard({
        kind: "field",
        people_heading: "Аль ажилтан бэ?",
        people: [
          { name: "Бат Дорж", job: "", initials: "БД", left: false, link: { label: "Бат Дорж", path: "/employees/1/utas/", open: null } },
        ],
        people_more: true,
        more_note: "Хайлтаа нарийсгаад үзнэ үү.",
      }),
    );
    expect(screen.getByText("Аль ажилтан бэ?")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Бат Дорж/ }).getAttribute("href")).toBe("/employees/1/utas/");
    expect(screen.getByText("Хайлтаа нарийсгаад үзнэ үү.")).toBeTruthy();
  });
});

describe("AnswerCard leave", () => {
  it("a form names its person, lists the filled lines and the parts to fill by hand, and opens the form in a pop-up", () => {
    const { popups } = renderCard(
      makeCard({
        kind: "leave",
        people: [{ name: "Бат Дорж", job: "Нярав", initials: "БД", left: false, link: null }],
        lines: ["Төрөл: Ээлжийн амралт", "Эхлэх: 2026-12-01"],
        note: "Дараахыг формд өөрөө бөглөнө үү:",
        open_parts: ["Дуусах огноо", "Тайлбар"],
        links: [{ label: "Нээх →", path: "/leave/new/", open: POPUP_OPEN }],
      }),
    );
    expect(screen.getByText("Бат Дорж")).toBeTruthy();
    const filled = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(filled).toEqual([
      "Төрөл: Ээлжийн амралт",
      "Эхлэх: 2026-12-01",
      "Дуусах огноо",
      "Тайлбар",
    ]);
    expect(screen.getByText("Дараахыг формд өөрөө бөглөнө үү:")).toBeTruthy();
    const open = screen.getByRole("button", { name: "Нээх →" });
    fireEvent.click(open);
    expect(popups.open).toHaveBeenCalledWith(POPUP_OPEN);
  });

  it("a pick lists its people as pop-up buttons under the heading", () => {
    const { popups } = renderCard(
      makeCard({
        kind: "leave",
        people_heading: "Аль ажилтан бэ?",
        people: [
          { name: "Бат Дорж", job: "", initials: "БД", left: false, link: { label: "Бат Дорж", path: "/leave/new/", open: POPUP_OPEN } },
        ],
      }),
    );
    expect(screen.getByText("Аль ажилтан бэ?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Бат Дорж/ }));
    expect(popups.open).toHaveBeenCalledWith(POPUP_OPEN);
  });
});

describe("AnswerCard sql", () => {
  const SQL_TEXT = "SELECT name, salary FROM staff";

  function plainSql(overrides: Overrides = {}) {
    return makeCard({
      kind: "sql",
      headline: "Өгөгдлөөс гарсан хариулт",
      lines: ["Эх сурвалж: цалингийн хүснэгт"],
      note: "Анхааруулга: тоо өөрчлөгдөж болно.",
      question_id: 42,
      can_verify: true,
      sql: {
        salary: false,
        columns: [
          ["Нэр", false],
          ["Цалин", true],
        ],
        rows: [[["Бат Дорж", false], ["1,200,000", true]]],
        shown: 1,
        total: 1,
        sql: SQL_TEXT,
        caution: "Анхааруулга: тоо өөрчлөгдөж болно.",
      },
      ...overrides,
    });
  }

  it("draws the headline, the source lines, the table with right-aligned numbers and the folded SQL", () => {
    const { container } = renderCard(plainSql());
    expect(screen.getByText("Өгөгдлөөс гарсан хариулт").className).toContain("font-semibold");
    expect(screen.getByText("Эх сурвалж: цалингийн хүснэгт")).toBeTruthy();
    const salaryHead = screen.getByRole("columnheader", { name: "Цалин" });
    expect(salaryHead.className).toContain("text-right");
    expect(screen.getByRole("columnheader", { name: "Нэр" }).className).toContain("text-left");
    const salaryCell = screen.getByRole("cell", { name: "1,200,000" });
    expect(salaryCell.className).toContain("text-right");
    expect(screen.getByRole("cell", { name: "Бат Дорж" }).className).not.toContain("text-right");
    expect(screen.getByText("SQL харах").tagName).toBe("SUMMARY");
    expect(container.querySelector("details pre")?.textContent).toBe(SQL_TEXT);
    expect(screen.getAllByText("Анхааруулга: тоо өөрчлөгдөж болно.").length).toBeGreaterThan(0);
  });

  it("shows «Зөв гэж тэмдэглэх» only with can_verify and calls onVerify with the question id", () => {
    const { onVerify } = renderCard(plainSql());
    fireEvent.click(screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" }));
    expect(onVerify).toHaveBeenCalledWith(42);
  });

  it("hides the verify button when the card cannot be verified", () => {
    renderCard(plainSql({ can_verify: false }));
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
  });

  it("disables the verify button while a follow-up is in flight", () => {
    renderCard(plainSql(), { followDisabled: true });
    expect((screen.getByRole("button", { name: "Зөв гэж тэмдэглэх" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("replaces the verify button with «Шалгагчид илгээлээ» when verified", () => {
    renderCard(plainSql(), { verified: true });
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
    expect(screen.getByText("Шалгагчид илгээлээ")).toBeTruthy();
  });

  it("shows the salary chip when the answer has salary figures", () => {
    renderCard(
      plainSql({
        sql: { ...plainSql().sql!, salary: true },
      }),
    );
    expect(screen.getByText("Цалингийн мэдээлэл")).toBeTruthy();
  });

  it("says how many rows are shown when the query returned more", () => {
    renderCard(
      plainSql({
        sql: { ...plainSql().sql!, shown: 100, total: 250 },
      }),
    );
    expect(screen.getByText("Эхний 100 мөрийг харуулав.")).toBeTruthy();
  });

  it("shows the empty row when the query returned no rows", () => {
    renderCard(plainSql({ sql: { ...plainSql().sql!, rows: [], shown: 0, total: 0 } }));
    expect(screen.getByText("Олдсонгүй")).toBeTruthy();
  });

  it("the workspace branch shows the hand-off headline, the note, and the hand-off button; no table", () => {
    const { container } = renderCard(
      plainSql({
        headline: "Хүснэгт бэлэн боллоо",
        workspace_ok: true,
        ask_note: "Хүснэгт энд багтахгүй тул тусдаа хуудсанд нээж харна уу. Тэнд эрэмбэлэх, шүүх, Excel-ээр татах боломжтой.",
      }),
    );
    expect(screen.getByText("Хүснэгт бэлэн боллоо")).toBeTruthy();
    expect(screen.getByText(/Хүснэгт энд багтахгүй тул/)).toBeTruthy();
    expect(container.querySelector("table")).toBeNull();
    expect(screen.queryByRole("button", { name: "Зөв гэж тэмдэглэх" })).toBeNull();
    expect(screen.getByRole("button", { name: "Хүснэгт болгон нээх →" })).toBeTruthy();
  });

  it("the hand-off creates or reuses the tab of the question, closes the panel and opens the tab's page", async () => {
    handOff.mutateAsync.mockResolvedValueOnce({ id: 77, title: "Тайлан" });
    const { onNavigate } = renderCard(plainSql({ workspace_ok: true }));
    fireEvent.click(screen.getByRole("button", { name: "Хүснэгт болгон нээх →" }));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/assistant/workspace/77/"));
    expect(handOff.mutateAsync).toHaveBeenCalledWith(42);
    expect(onNavigate).toHaveBeenCalledTimes(1);
  });

  it("a refused hand-off (the tab limit) shows its line in an alert, stays here and does not close the panel", async () => {
    const line = "Хүснэгтийн хязгаарт хүрлээ.";
    handOff.mutateAsync.mockRejectedValueOnce(new WorkspaceWriteError(409, "limit", line));
    const { onNavigate } = renderCard(plainSql({ workspace_ok: true }));
    fireEvent.click(screen.getByRole("button", { name: "Хүснэгт болгон нээх →" }));
    expect((await screen.findByRole("alert")).textContent).toBe(line);
    expect(screen.getByTestId("loc").textContent).toBe("/");
    expect(onNavigate).not.toHaveBeenCalled();
  });

  it("a double click while the hand-off runs creates one tab only, and the button is disabled meanwhile", () => {
    handOff.mutateAsync.mockReturnValue(new Promise(() => {}));
    renderCard(plainSql({ workspace_ok: true }));
    const button = screen.getByRole("button", { name: "Хүснэгт болгон нээх →" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(handOff.mutateAsync).toHaveBeenCalledTimes(1);
  });

  it("the hand-off button is disabled while the hand-off is pending", () => {
    handOff.isPending = true;
    renderCard(plainSql({ workspace_ok: true }));
    expect((screen.getByRole("button", { name: "Хүснэгт болгон нээх →" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("AnswerCard message and fallbacks", () => {
  it("a message card shows its one line", () => {
    renderCard(makeCard({ kind: "message", headline: "Нэг цагт 20-оос олон асуулт асуух боломжгүй. Түр хүлээгээд дахин оролдоно уу." }));
    expect(screen.getByText("Нэг цагт 20-оос олон асуулт асуух боломжгүй. Түр хүлээгээд дахин оролдоно уу.")).toBeTruthy();
  });

  it("an unknown kind renders the failure line, never a blank card", () => {
    const { container } = renderCard(makeCard({ kind: "mystery" }));
    expect(screen.getByText("Хариулт авч чадсангүй. Дахин оролдоно уу.")).toBeTruthy();
    expect(container.querySelector("[data-assistant-answer]")?.textContent).toBe("Хариулт авч чадсангүй. Дахин оролдоно уу.");
  });
});

describe("AnswerCard hostile text", () => {
  it("a headline with markup is shown as text, with no img element", () => {
    const { container } = renderCard(makeCard({ kind: "entry", headline: "<img src=x onerror=alert(1)>" }));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
  });

  it("a SQL cell with markup is shown as text, with no b element", () => {
    const { container } = renderCard(
      makeCard({
        kind: "sql",
        headline: "Өгөгдлөөс гарсан хариулт",
        question_id: 1,
        sql: {
          salary: false,
          columns: [["Нэр", false]],
          rows: [[["<b>x</b>", false]]],
          shown: 1,
          total: 1,
          sql: "SELECT 1",
          caution: "",
        },
      }),
    );
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByRole("cell", { name: "<b>x</b>" })).toBeTruthy();
  });
});
