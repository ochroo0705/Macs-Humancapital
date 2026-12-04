// The preview panel: the PDF of the unsaved document for one person, in an iframe fed by a blob URL.
import { fetchMock, jsonResponse, resetFetch, resetObservers, urlOf } from "../../../api/testSupport";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PreviewPanel } from "./PreviewPanel";
import { DOC, jsonBody, pdfResponse } from "./testFixtures";

const CHOICES = [
  { pk: 7, label: "Бат Оюун" },
  { pk: 9, label: "Сараа Болд" },
];

const createObjectURL = vi.fn();
const revokeObjectURL = vi.fn();

function renderPanel(overrides: Partial<Parameters<typeof PreviewPanel>[0]> = {}) {
  const onClose = vi.fn();
  const props = { pk: 3, doc: DOC, showLetterhead: true, employeeChoices: CHOICES, onClose, ...overrides };
  const view = render(<PreviewPanel {...props} />);
  return { ...view, onClose, props };
}

describe("PreviewPanel", () => {
  beforeEach(() => {
    resetFetch();
    createObjectURL.mockReset();
    revokeObjectURL.mockReset();
    let n = 0;
    createObjectURL.mockImplementation(() => `blob:preview-${++n}`);
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revokeObjectURL });
  });

  afterEach(() => {
    cleanup();
    resetObservers();
  });

  it("previews on open: posts the unsaved document with the automatic employee and shows the PDF in the iframe", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    renderPanel();
    await waitFor(() => expect(document.querySelector("iframe")?.getAttribute("src")).toBe("blob:preview-1"));
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3/preview");
    expect(await jsonBody(request)).toEqual({ doc: DOC, employee_id: null, show_letterhead: true });
  });

  it("the first choice of the picker is the automatic employee", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    renderPanel();
    const select = screen.getByLabelText("Жишээ ажилтан") as HTMLSelectElement;
    expect(select.options[0].textContent).toBe("Автомат: эхний ажилтан");
    expect(select.options[0].value).toBe("");
    expect(select.options[1].textContent).toBe("Бат Оюун");
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  });

  it("choosing a person previews for that employee id", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    renderPanel();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("Жишээ ажилтан"), { target: { value: "9" } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(await jsonBody(fetchMock.mock.calls[1][0] as Request)).toMatchObject({ employee_id: 9 });
  });

  it("a second preview revokes the blob URL of the first", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    renderPanel();
    await waitFor(() => expect(document.querySelector("iframe")?.getAttribute("src")).toBe("blob:preview-1"));
    fireEvent.change(screen.getByLabelText("Жишээ ажилтан"), { target: { value: "7" } });
    await waitFor(() => expect(document.querySelector("iframe")?.getAttribute("src")).toBe("blob:preview-2"));
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:preview-1");
  });

  it("closing the panel revokes its blob URL and calls onClose", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    const { onClose, unmount } = renderPanel();
    await waitFor(() => expect(document.querySelector("iframe")?.getAttribute("src")).toBe("blob:preview-1"));
    fireEvent.click(screen.getByRole("button", { name: "Хаах" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    unmount();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:preview-1");
  });

  it("shows the server's messages when the document cannot be drawn (400) and no PDF", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(400, { ok: false, errors: ["Текст дотор хориглосон тэмдэгт байна."] }),
    );
    renderPanel();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Текст дотор хориглосон тэмдэгт байна.");
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("sends a null document when the page is read-only (the stored file is drawn)", async () => {
    fetchMock.mockImplementation(async () => pdfResponse());
    renderPanel({ doc: null });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(await jsonBody(fetchMock.mock.calls[0][0] as Request)).toMatchObject({ doc: null });
  });
});
