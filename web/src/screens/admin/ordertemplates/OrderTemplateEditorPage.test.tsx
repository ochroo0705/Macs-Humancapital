// The order template editor page (/admin-app/order-templates/:pk/). The Tiptap editor is replaced by a stand-in
// (OrderDocEditor.test.tsx covers the real one), so these tests drive the page's own rules: save, stale reload, reset,
// upload, read-only and view-only states, preview, the unsaved guard and the house pages. Server answers come from
// the fetch stub of api/testSupport.
import { fetchMock, jsonResponse, resetFetch, resetObservers, urlOf } from "../../../api/testSupport";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { isUnsaved, LEAVE_MESSAGE, LEAVE_OK, setUnsaved } from "../../../lib/unsaved";
import type { EditorDoc } from "./editorDoc";
import { OrderTemplateEditorPage } from "./OrderTemplateEditorPage";
import {
  DOC,
  EDITED_DOC,
  NEW_UPDATED_AT,
  UPDATED_AT,
  jsonBody,
  pageAnswer,
  pdfResponse,
  saveAnswer,
} from "./testFixtures";

// The stand-in editor: the page reads its document through onChange, and the test edits it with one button.
// `inserted` records the field names the page passed to insertField.
const h = vi.hoisted(() => ({
  inserted: [] as string[],
  confirm: vi.fn(),
}));

vi.mock("./OrderDocEditor", async () => {
  const React = await import("react");
  const EDIT: EditorDoc = {
    paragraphs: [
      {
        align: "right",
        bold: false,
        italic: false,
        size: null,
        show_if: null,
        numbered: false,
        parts: [{ text: "Шинэ мөр" }],
      },
    ],
  };
  const OrderDocEditor = React.forwardRef(function FakeEditor(
    props: { doc: EditorDoc | null; canChange: boolean; onChange: (doc: EditorDoc) => void },
    ref: React.Ref<{ insertField: (name: string) => void; getDoc: () => EditorDoc }>,
  ) {
    // Like the real editor, it keeps its own document: an edit shows here and is reported through onChange.
    const [current, setCurrent] = React.useState<EditorDoc | null>(props.doc);
    React.useImperativeHandle(ref, () => ({
      insertField: (name: string) => {
        h.inserted.push(name);
      },
      getDoc: () => current ?? { paragraphs: [] },
    }));
    return (
      <div data-testid="fake-editor">
        <pre data-testid="editor-doc">{current === null ? "no-doc" : JSON.stringify(current)}</pre>
        {props.canChange ? (
          <button
            type="button"
            onClick={() => {
              setCurrent(EDIT);
              props.onChange(EDIT);
            }}
          >
            Текст засах
          </button>
        ) : null}
      </div>
    );
  });
  return { OrderDocEditor };
});

vi.mock("../../../widgets/confirm", () => ({ confirm: (...args: unknown[]) => h.confirm(...args) }));
vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

// The stub server: each handler answers one route; the defaults are the normal, editable template.
type Handlers = {
  page?: () => Response;
  save?: () => Response;
  reset?: () => Response;
  upload?: () => Response;
  preview?: () => Response;
};

const PATH = "/api/v1/admin-order-templates/3";

function serve(handlers: Handlers) {
  fetchMock.mockImplementation(async (input: Request) => {
    const { pathname } = new URL(input.url);
    const method = input.method;
    if (method === "GET" && pathname === PATH) {
      return (handlers.page ?? (() => jsonResponse(200, pageAnswer())))();
    }
    if (method === "POST" && pathname === `${PATH}/save`) {
      return (handlers.save ?? (() => jsonResponse(200, saveAnswer())))();
    }
    if (method === "POST" && pathname === `${PATH}/reset`) {
      return (handlers.reset ?? (() => jsonResponse(200, saveAnswer())))();
    }
    if (method === "POST" && pathname === `${PATH}/upload`) {
      return (handlers.upload ?? (() => jsonResponse(200, saveAnswer())))();
    }
    if (method === "POST" && pathname === `${PATH}/preview`) {
      return (handlers.preview ?? (() => pdfResponse()))();
    }
    return jsonResponse(500, { form_errors: ["unexpected"] });
  });
}

// The requests made so far, as "METHOD path", in order.
function calls(): string[] {
  return fetchMock.mock.calls.map((call) => {
    const request = call[0] as Request;
    return `${request.method} ${new URL(request.url).pathname}`;
  });
}

function requestAt(label: string): Request {
  const index = calls().indexOf(label);
  if (index < 0) throw new Error(`no request ${label}`);
  return fetchMock.mock.calls[index][0] as Request;
}

function pageGets(): number {
  return calls().filter((c) => c === `GET ${PATH}`).length;
}

// Shows where the router is, so a test can see a navigation.
function Where() {
  const location = useLocation();
  return <div data-testid="where">{location.pathname}</div>;
}

function renderPage(path = "/admin-app/order-templates/3/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin-app/order-templates/:pk/" element={<OrderTemplateEditorPage />} />
          <Route path="/admin-app/order-templates/" element={<p>list opened</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function loaded() {
  await screen.findByRole("heading", { name: "Ажилд авах" });
}

function editText() {
  fireEvent.click(screen.getByRole("button", { name: "Текст засах" }));
}

function saveButton() {
  return screen.queryByRole("button", { name: "Хадгалах" });
}

describe("OrderTemplateEditorPage", () => {
  beforeEach(() => {
    resetFetch();
    h.inserted.length = 0;
    h.confirm.mockReset();
    h.confirm.mockResolvedValue(true);
    setUnsaved("order-template-editor", false);
    serve({});
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: vi.fn(() => "blob:page") });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: vi.fn() });
  });

  afterEach(() => {
    cleanup();
    resetObservers();
    setUnsaved("order-template-editor", false);
  });

  it("shows the title, back link, toolbar buttons, download link and the field groups", async () => {
    renderPage();
    await loaded();
    expect(screen.getByRole("link", { name: "Загварын жагсаалт руу буцах" }).getAttribute("href")).toBe(
      "/admin-app/order-templates/",
    );
    expect(screen.getByLabelText("Бланк харуулах")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Урьдчилан харах" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Хадгалах" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Word болгон татах" }).getAttribute("href")).toBe(
      "/api/v1/admin-order-templates/3/download?which=current",
    );
    expect(screen.getByRole("button", { name: "Овог нэр" })).toBeTruthy();
    expect(screen.getByText("Бусад төрлийн талбар")).toBeTruthy();
  });

  it("a field button passes that field to the editor's insertField", async () => {
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: "Овог нэр" }));
    expect(h.inserted).toEqual(["full_name"]);
  });

  it("save sends updated_at, the document and the letterhead switch; the next save uses the new updated_at", async () => {
    renderPage();
    await loaded();
    editText();
    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(calls()).toContain(`POST ${PATH}/save`));
    const first = await jsonBody(requestAt(`POST ${PATH}/save`));
    expect(first).toEqual({ updated_at: UPDATED_AT, doc: EDITED_DOC, show_letterhead: true });
    await waitFor(() => expect(isUnsaved("order-template-editor")).toBe(false));

    editText();
    fireEvent.click(saveButton() as HTMLElement);
    await waitFor(() => expect(calls().filter((c) => c === `POST ${PATH}/save`).length).toBe(2));
    const saves = fetchMock.mock.calls.filter((call) => (call[0] as Request).url.endsWith("/save"));
    const second = await jsonBody(saves[1][0] as Request);
    expect(second.updated_at).toBe(NEW_UPDATED_AT);
    expect(await screen.findByText("Хадгалагдлаа.")).toBeTruthy();
  });

  it("a refused save (ok false) lists the server's errors and keeps the draft", async () => {
    serve({
      save: () =>
        jsonResponse(200, saveAnswer({ ok: false, updated_at: null, errors: ["Абзац 5 000 тэмдэгтээс урт байна."] })),
    });
    renderPage();
    await loaded();
    editText();
    fireEvent.click(saveButton() as HTMLElement);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Абзац 5 000 тэмдэгтээс урт байна.")).toBeTruthy();
    expect(isUnsaved("order-template-editor")).toBe(true);
    expect(screen.getByTestId("editor-doc").textContent).toContain("Шинэ мөр");
    expect(screen.queryByRole("button", { name: "Дахин ачаалах" })).toBeNull();
  });

  it("a stale save keeps the draft and offers Дахин ачаалах; a click loads the server document into the editor", async () => {
    const serverDoc = {
      paragraphs: [
        {
          align: "center",
          bold: false,
          italic: false,
          size: null,
          show_if: null,
          numbered: false,
          parts: [{ text: "Серверийн текст" }],
        },
      ],
    };
    let pageHits = 0;
    serve({
      save: () =>
        jsonResponse(
          200,
          saveAnswer({ ok: false, stale: true, updated_at: null, errors: ["Өөр хүн энэ загварыг өөрчилсөн байна."] }),
        ),
      page: () => {
        pageHits += 1;
        return jsonResponse(200, pageAnswer(pageHits === 1 ? {} : { doc: serverDoc, updated_at: NEW_UPDATED_AT }));
      },
    });
    renderPage();
    await loaded();
    editText();
    fireEvent.click(saveButton() as HTMLElement);
    expect(await screen.findByText("Өөр хүн энэ загварыг өөрчилсөн байна.")).toBeTruthy();
    expect(isUnsaved("order-template-editor")).toBe(true);
    expect(screen.getByTestId("editor-doc").textContent).toContain("Шинэ мөр");
    expect(pageGets()).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "Дахин ачаалах" }));
    await waitFor(() => expect(screen.getByTestId("editor-doc").textContent).toContain("Серверийн текст"));
    expect(pageGets()).toBe(2);
    expect(screen.queryByRole("button", { name: "Дахин ачаалах" })).toBeNull();
  });

  it("a failing reload after a stale save keeps the typed draft and shows the error line", async () => {
    let pageHits = 0;
    serve({
      save: () =>
        jsonResponse(
          200,
          saveAnswer({ ok: false, stale: true, updated_at: null, errors: ["Өөр хүн энэ загварыг өөрчилсөн байна."] }),
        ),
      page: () => {
        pageHits += 1;
        return pageHits === 1 ? jsonResponse(200, pageAnswer()) : jsonResponse(500, { form_errors: ["unexpected"] });
      },
    });
    renderPage();
    await loaded();
    editText();
    fireEvent.click(saveButton() as HTMLElement);
    await screen.findByText("Өөр хүн энэ загварыг өөрчилсөн байна.");

    fireEvent.click(screen.getByRole("button", { name: "Дахин ачаалах" }));

    expect(await screen.findByText("Хүсэлт амжилтгүй боллоо. Дахин оролдоно уу.")).toBeTruthy();
    expect(pageGets()).toBe(2);
    expect(screen.getByTestId("editor-doc").textContent).toContain("Шинэ мөр");
    expect(isUnsaved("order-template-editor")).toBe(true);
    expect(screen.getByRole("button", { name: "Хадгалах" })).toBeTruthy();
  });

  it("reset asks first; a yes calls the reset route and reloads the page from the server", async () => {
    serve({ page: () => jsonResponse(200, pageAnswer({ uses_starter: false })) });
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: "Анхдагч загварт буцаах" }));
    expect(h.confirm).toHaveBeenCalledWith("Одоогийн загварын текст алдагдана. Стандарт загвар руу буцаах уу?", {
      ok: "Буцаах",
    });
    await waitFor(() => expect(calls()).toContain(`POST ${PATH}/reset`));
    await waitFor(() => expect(pageGets()).toBe(2));
  });

  it("the reset button is not offered on a template that already uses the starter file", async () => {
    renderPage();
    await loaded();
    expect(screen.queryByRole("button", { name: "Анхдагч загварт буцаах" })).toBeNull();
  });

  it("reset sends nothing when the user says no", async () => {
    serve({ page: () => jsonResponse(200, pageAnswer({ uses_starter: false })) });
    h.confirm.mockResolvedValue(false);
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: "Анхдагч загварт буцаах" }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalled());
    expect(calls().some((c) => c.endsWith("/reset"))).toBe(false);
  });

  it("upload posts the file as multipart with the letterhead switch and shows the server's problems", async () => {
    serve({
      upload: () => jsonResponse(200, saveAnswer({ ok: false, updated_at: null, errors: ["Файлд хүснэгт байна."] })),
    });
    const append = vi.spyOn(FormData.prototype, "append");
    renderPage();
    await loaded();
    const file = new File(["x"], "order.docx", {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    fireEvent.change(screen.getByLabelText("Word файл оруулах"), { target: { files: [file] } });
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Файлд хүснэгт байна.")).toBeTruthy();
    expect(calls()).toContain(`POST ${PATH}/upload`);
    expect(append.mock.calls.map((c) => c[0])).toEqual(["file", "show_letterhead"]);
    expect(append.mock.calls[0][1]).toBe(file);
    expect(append.mock.calls[1][1]).toBe("true");
    append.mockRestore();
  });

  it("a read-only template has no Save, shows the banner, still previews and offers the upload", async () => {
    serve({ page: () => jsonResponse(200, pageAnswer({ doc: null, uses_starter: false })) });
    renderPage();
    await loaded();
    expect(saveButton()).toBeNull();
    expect(screen.getByRole("note").textContent).toContain("Энэ загварыг хуудсан дээр засах боломжгүй.");
    expect(screen.getByTestId("editor-doc").textContent).toBe("no-doc");
    expect(screen.getByRole("button", { name: "Урьдчилан харах" })).toBeTruthy();
    expect(screen.getByLabelText("Word файл оруулах")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Анхдагчаар солих" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Овог нэр" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Урьдчилан харах" }));
    await waitFor(() => expect(calls()).toContain(`POST ${PATH}/preview`));
    expect(await jsonBody(requestAt(`POST ${PATH}/preview`))).toMatchObject({ doc: null });
  });

  it("a view-only user sees no Save, no reset and no upload, but can preview and download", async () => {
    serve({ page: () => jsonResponse(200, pageAnswer({ can_change: false })) });
    renderPage();
    await loaded();
    expect(saveButton()).toBeNull();
    expect(screen.queryByRole("button", { name: "Анхдагч загварт буцаах" })).toBeNull();
    expect(screen.queryByLabelText("Word файл оруулах")).toBeNull();
    expect(screen.queryByLabelText("Бланк харуулах")).toBeNull();
    expect(screen.getByRole("button", { name: "Урьдчилан харах" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Word болгон татах" })).toBeTruthy();
  });

  it("the preview sends the unsaved document, not the stored one", async () => {
    renderPage();
    await loaded();
    editText();
    fireEvent.click(screen.getByRole("button", { name: "Урьдчилан харах" }));
    await waitFor(() => expect(calls()).toContain(`POST ${PATH}/preview`));
    expect(await jsonBody(requestAt(`POST ${PATH}/preview`))).toMatchObject({ doc: EDITED_DOC });
    await waitFor(() => expect(document.querySelector("iframe")?.getAttribute("src")).toBe("blob:page"));
    expect(urlOf(calls().indexOf(`POST ${PATH}/preview`)).pathname).toBe(`${PATH}/preview`);
  });

  it("leaving with unsaved edits asks first: a no keeps the page, a yes leaves", async () => {
    renderPage();
    await loaded();
    editText();
    expect(isUnsaved("order-template-editor")).toBe(true);
    h.confirm.mockResolvedValueOnce(false);
    fireEvent.click(screen.getByRole("link", { name: "Загварын жагсаалт руу буцах" }));
    await waitFor(() => expect(h.confirm).toHaveBeenCalledWith(LEAVE_MESSAGE, { ok: LEAVE_OK }));
    expect(screen.getByTestId("where").textContent).toBe("/admin-app/order-templates/3/");

    h.confirm.mockResolvedValueOnce(true);
    fireEvent.click(screen.getByRole("link", { name: "Загварын жагсаалт руу буцах" }));
    await waitFor(() => expect(screen.getByText("list opened")).toBeTruthy());
  });

  it("an unchanged page leaves without asking", async () => {
    renderPage();
    await loaded();
    fireEvent.click(screen.getByRole("link", { name: "Загварын жагсаалт руу буцах" }));
    await waitFor(() => expect(screen.getByText("list opened")).toBeTruthy());
    expect(h.confirm).not.toHaveBeenCalled();
  });

  it("a 403 answer shows the house forbidden page", async () => {
    serve({ page: () => jsonResponse(403, { code: "forbidden", form_errors: [] }) });
    renderPage();
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("a 404 answer shows the house not-found page", async () => {
    serve({ page: () => jsonResponse(404, { form_errors: [] }) });
    renderPage();
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("at 375 px every button of the page is at least 44 px high", async () => {
    const { container } = renderPage();
    await loaded();
    // The stand-in editor's own button is not part of the page's layout, so it is skipped.
    for (const button of container.querySelectorAll("button")) {
      if (button.closest("[data-testid=fake-editor]")) continue;
      expect(button.className).toContain("min-h-11");
    }
  });

  it("the doc fixture is the one the stand-in starts with", async () => {
    renderPage();
    await loaded();
    expect(JSON.parse(screen.getByTestId("editor-doc").textContent ?? "null")).toEqual(DOC);
  });
});
