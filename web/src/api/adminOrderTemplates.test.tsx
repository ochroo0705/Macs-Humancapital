// The harness is imported first: it stubs fetch before ./client (and so ./adminOrderTemplates) load.
import {
  fetchMock,
  invalidatedKeys,
  jsonResponse,
  newClient,
  rejectionOf,
  resetFetch,
  resetObservers,
  urlOf,
  wrapperFor,
} from "./testSupport";
import type { QueryClient } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import { adminKeys } from "./adminPanel";
import {
  downloadUrl,
  orderTemplateKeys,
  previewOrderTemplate,
  PreviewError,
  useOrderTemplateList,
  useOrderTemplatePage,
  useResetOrderTemplate,
  useSaveOrderTemplate,
  useUploadOrderTemplate,
  type OrderTemplateListOut,
  type OrderTemplatePageOut,
} from "./adminOrderTemplates";
import type { EditorDoc } from "../screens/admin/ordertemplates/editorDoc";

const LIST: OrderTemplateListOut = {
  can_change: true,
  rows: [
    {
      id: 3,
      order_type: 1,
      label: "Ажилд авах",
      source: "Анхдагч (стандарт)",
      needed: true,
      letterhead: true,
      updated_at: "2026-12-01T10:00:00+08:00",
    },
  ],
};

const DOC: EditorDoc = {
  paragraphs: [
    {
      align: "center",
      bold: true,
      italic: false,
      size: 14,
      show_if: null,
      numbered: false,
      parts: [{ text: "ТУШААЛ" }],
    },
  ],
};

const PAGE: OrderTemplatePageOut = {
  id: 3,
  label: "Ажилд авах",
  doc: DOC,
  fields: [{ name: "employee_full_name", label: "Ажилтны нэр", meaning: "Ажилтны бүтэн нэр", for_this_type: true }],
  panel_groups: [],
  other_fields: [],
  updated_at: "2026-12-01T10:00:00+08:00",
  can_change: true,
  show_letterhead: true,
  uses_starter: true,
  letterhead: {},
  employee_choices: [{ pk: 7, label: "IS-007 Бат Одоо" }],
};

const OK_SAVE = { ok: true, updated_at: "2026-12-03T09:00:00+08:00", errors: [], stale: false };

// The JSON body of the request sent at call `index` of fetchMock.
async function bodyOf(index: number): Promise<unknown> {
  return JSON.parse(await (fetchMock.mock.calls[index][0] as Request).text());
}

describe("admin order templates API", () => {
  let client: QueryClient;

  beforeEach(() => {
    resetFetch();
    setCsrf("");
    client = newClient();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    resetObservers();
  });

  it("orderTemplateKeys prefix every key with admin and order-templates, and a page key carries its pk", () => {
    expect(orderTemplateKeys.list()).toEqual(["admin", "order-templates", "list"]);
    expect(orderTemplateKeys.page(3)).toEqual(["admin", "order-templates", "page", 3]);
  });

  it("useOrderTemplateList gets /api/v1/admin-order-templates", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, LIST));
    const { result } = renderHook(() => useOrderTemplateList(), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates");
    expect(result.current.data?.rows[0].order_type).toBe(1);
  });

  it("useOrderTemplatePage gets the page of template 3 and is always refetched (staleTime 0)", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, PAGE));
    const { result } = renderHook(() => useOrderTemplatePage(3), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3");
    const options = client.getQueryCache().find({ queryKey: orderTemplateKeys.page(3) })?.options as { staleTime?: number };
    expect(options.staleTime).toBe(0);
  });

  it("useOrderTemplatePage rethrows a 403 with its status for the house forbidden page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: ["Хандах эрх байхгүй."] }));
    const { result } = renderHook(() => useOrderTemplatePage(3), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status: number }).status).toBe(403);
  });

  it("useOrderTemplatePage rethrows a 404 with its status for the house not-found page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(404, { code: "not_found", form_errors: ["Хуудас олдсонгүй"] }));
    const { result } = renderHook(() => useOrderTemplatePage(99), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status: number }).status).toBe(404);
  });

  it("useSaveOrderTemplate posts ONE JSON body {updated_at, doc, show_letterhead} and refreshes the list, page and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, OK_SAVE));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveOrderTemplate(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({
        pk: 3,
        updatedAt: "2026-12-01T10:00:00+08:00",
        doc: DOC,
        showLetterhead: false,
      });
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3/save");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual({
      updated_at: "2026-12-01T10:00:00+08:00",
      doc: DOC,
      show_letterhead: false,
    });
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: orderTemplateKeys.list() });
    expect(keys).toContainEqual({ queryKey: orderTemplateKeys.page(3) });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });

  it("useSaveOrderTemplate refreshes nothing when the save is refused (ok false)", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, updated_at: null, errors: ["Өөр хүн засварласан."], stale: true }),
    );
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveOrderTemplate(), { wrapper: wrapperFor(client) });
    let answer: unknown;
    await act(async () => {
      answer = await result.current.mutateAsync({ pk: 3, updatedAt: "x", doc: DOC, showLetterhead: true });
    });
    expect((answer as { stale: boolean }).stale).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });

  it("useResetOrderTemplate posts to /reset with no body and refreshes the list, page and home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, updated_at: "2026-12-03T09:00:00+08:00", errors: [], stale: false }));
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useResetOrderTemplate(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync(3);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3/reset");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    const keys = invalidatedKeys(spy);
    expect(keys).toContainEqual({ queryKey: orderTemplateKeys.list() });
    expect(keys).toContainEqual({ queryKey: orderTemplateKeys.page(3) });
    expect(keys).toContainEqual({ queryKey: adminKeys.home() });
  });

  it("useUploadOrderTemplate sends multipart with the file and show_letterhead as the text true or false", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, updated_at: "2026-12-03T09:00:00+08:00", errors: [], stale: false }));
    const append = vi.spyOn(FormData.prototype, "append");
    const { result } = renderHook(() => useUploadOrderTemplate(), { wrapper: wrapperFor(client) });
    const file = new File(["docx-bytes"], "tushaal.docx", {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    await act(async () => {
      await result.current.mutateAsync({ pk: 3, file, showLetterhead: false });
    });
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3/upload");
    expect(request.headers.get("content-type") ?? "").toContain("multipart/form-data");
    // The parts are checked where they are appended (reading the body back in jsdom does not work).
    expect(append.mock.calls.map((call) => call[0])).toEqual(["file", "show_letterhead"]);
    expect(append.mock.calls[0][1]).toBe(file);
    expect(append.mock.calls[1][1]).toBe("false");
  });

  it("useUploadOrderTemplate refuses nothing client-side and answers the server ok false unchanged", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, updated_at: null, errors: ["Зөвхөн .docx файл."], stale: false }),
    );
    const { result } = renderHook(() => useUploadOrderTemplate(), { wrapper: wrapperFor(client) });
    let answer: unknown;
    await act(async () => {
      answer = await result.current.mutateAsync({ pk: 3, file: null, showLetterhead: true });
    });
    expect((answer as { errors: string[] }).errors).toEqual(["Зөвхөн .docx файл."]);
  });

  it("previewOrderTemplate posts the unsaved document and resolves a Blob of type application/pdf", async () => {
    fetchMock.mockResolvedValue(
      new Response(new Uint8Array([37, 80, 68, 70]), { status: 200, headers: { "Content-Type": "application/pdf" } }),
    );
    const blob = await previewOrderTemplate(3, { doc: DOC, employee_id: 7, show_letterhead: true });
    expect(blob).toBeInstanceOf(Blob);
    expect(blob.type).toBe("application/pdf");
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates/3/preview");
    expect((fetchMock.mock.calls[0][0] as Request).method).toBe("POST");
    expect(await bodyOf(0)).toEqual({ doc: DOC, employee_id: 7, show_letterhead: true });
  });

  it("previewOrderTemplate rejects with PreviewError carrying the server messages on 400", async () => {
    fetchMock.mockResolvedValue(jsonResponse(400, { ok: false, errors: ["Текст хэт урт байна."] }));
    const caught = await rejectionOf(() =>
      previewOrderTemplate(3, { doc: DOC, employee_id: null, show_letterhead: true }),
    );
    expect(caught).toBeInstanceOf(PreviewError);
    expect((caught as PreviewError).messages).toEqual(["Текст хэт урт байна."]);
    expect((caught as PreviewError).status).toBe(400);
  });

  it("downloadUrl builds the .docx link for the current or the starter file", () => {
    expect(downloadUrl(3, "current")).toBe("/api/v1/admin-order-templates/3/download?which=current");
    expect(downloadUrl(3, "starter")).toBe("/api/v1/admin-order-templates/3/download?which=starter");
  });
});
