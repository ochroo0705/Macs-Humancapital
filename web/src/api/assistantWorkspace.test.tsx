// The harness is imported first: it stubs fetch before ./client (and so ./assistantWorkspace) load.
import {
  csrfFailure,
  fetchMock,
  jsonResponse,
  metaBody,
  newClient,
  observe,
  rejectionOf,
  resetFetch,
  resetObservers,
  urlOf,
  wrapperFor,
} from "./testSupport";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { QueryClient } from "@tanstack/react-query";
import { focusManager } from "@tanstack/react-query";
import { nav, setCsrf } from "./client";
import {
  downloadExcel,
  fetchCopy,
  fetchSavedList,
  type WorkspaceCopyOut,
  useWorkspacePrint,
  fetchSavedPane,
  fetchSavedTable,
  fetchWorkspaceList,
  fetchWorkspacePane,
  fetchWorkspaceTab,
  savedKeys,
  useAskTab,
  useCloseTab,
  useDeleteSaved,
  useNewTab,
  useOpenFromQuestion,
  useRenameTab,
  useSaveTable,
  useUndoTab,
  useWorkspaceChart,
  useWorkspacePane,
  WorkspaceOffError,
  WorkspaceWriteError,
  workspaceKeys,
} from "./assistantWorkspace";
import { searchOf, type PaneSpec } from "../screens/workspace/address";

const OFF = { field_errors: {}, form_errors: ["Workspace is off"], code: "workspace_off" };

const SPEC: PaneSpec = {
  columns: ["NAME", "DEPT"],
  filters: [{ column: "NAME", op: "contains", value: "a|b&c#d Бат" }],
  sort: [{ column: "NAME", dir: "asc" }],
  group: "",
};

let client: QueryClient;

describe("workspace reads", () => {
  beforeEach(() => {
    resetFetch();
    client = newClient();
    // A fresh answer per call: a Response body can be read only once.
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { tabs: [], chat: {} })));
  });
  afterEach(() => resetFetch());

  it("fetchWorkspaceList reads the workspace list", async () => {
    await fetchWorkspaceList();
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace");
  });

  it("fetchWorkspaceTab reads the tab by id", async () => {
    await fetchWorkspaceTab(7);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7");
  });

  it("fetchWorkspacePane sends the address verbatim, in the order searchOf writes it", async () => {
    const search = searchOf(SPEC, 0);
    await fetchWorkspacePane(7, search);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/table");
    expect(urlOf(0).search).toBe(
      "?sort=NAME%3Aasc&f=NAME%7Ccontains%7Ca%7Cb%26c%23d+%D0%91%D0%B0%D1%82&cols=NAME%2CDEPT&page=0",
    );
  });

  it("fetchWorkspacePane drops a leading ? and sends the rest as given", async () => {
    await fetchWorkspacePane(7, "?page=2&group=DEPT");
    expect(urlOf(0).search).toBe("?page=2&group=DEPT");
  });

  it("fetchSavedList sends q and visibility", async () => {
    await fetchSavedList("отчёт", "all");
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/saved");
    expect(urlOf(0).searchParams.get("q")).toBe("отчёт");
    expect(urlOf(0).searchParams.get("visibility")).toBe("all");
  });

  it("fetchSavedTable and fetchSavedPane read the saved table by id and send the address verbatim", async () => {
    await fetchSavedTable(4);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/saved/4");
    await fetchSavedPane(4, "page=0&sort=DEPT%3Adesc");
    expect(urlOf(1).pathname).toBe("/api/v1/assistant/saved/4/table");
    expect(urlOf(1).search).toBe("?page=0&sort=DEPT%3Adesc");
  });

  it("the query keys carry the id and the address", () => {
    expect(workspaceKeys.pane(7, "page=0")).toEqual(["assistant", "workspace", "pane", 7, "page=0"]);
    expect(savedKeys.list("a", "")).toEqual(["assistant", "saved", "list", "a", ""]);
  });

  it("a workspace-off 404 rejects with WorkspaceOffError", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(404, OFF)));
    const error = (await rejectionOf(() => fetchWorkspacePane(7, "page=0"))) as WorkspaceOffError;
    expect(error).toBeInstanceOf(WorkspaceOffError);
    expect(error.status).toBe(404);
    expect(error.code).toBe("workspace_off");
    expect(error.formErrors).toEqual(["Workspace is off"]);
    expect(error.fieldErrors).toEqual({});
  });

  it("a workspace-off 404 on the list rejects with WorkspaceOffError too", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(404, OFF)));
    expect(await rejectionOf(() => fetchWorkspaceList())).toBeInstanceOf(WorkspaceOffError);
  });

  it("a 404 without the workspace_off code is not a WorkspaceOffError", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(404, { field_errors: {}, form_errors: [], code: "" })),
    );
    const error = (await rejectionOf(() => fetchSavedTable(99))) as { status?: number };
    expect(error).not.toBeInstanceOf(WorkspaceOffError);
    expect(error.status).toBe(404);
  });

  it("useWorkspacePane keeps its query only while open (gcTime 0)", async () => {
    const { result, unmount } = renderHook(() => useWorkspacePane(7, "page=0"), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const query = client.getQueryCache().find({ queryKey: workspaceKeys.pane(7, "page=0") });
    expect(query?.options.gcTime).toBe(0);
    unmount();
  });
});

const TAB_ROW = { id: 7, title: "Тест" };
const CHAT = { can_undo: false, messages: [], sql: "", verified: false, verify_id: null, version_count: 1 };
const CHAT_AFTER = { ...CHAT, sql: "SELECT 1", version_count: 2, can_undo: true };
const LIMIT = "Хүснэгтийн тоо хязгаарт хүрлээ.";
const EMPTY_TITLE = "Хүснэгтийн гарчгийг бичнэ үү.";
const SAVE_BODY = {
  name: "Отчёт",
  visibility: "shared",
  page: "0",
  sort: ["NAME:asc"],
  f: ["NAME|contains|a"],
  cols: ["NAME", "DEPT"],
  group: null,
};

// The JSON body of the request sent at call `index` of fetchMock.
async function bodyOf(index: number): Promise<unknown> {
  const text = await (fetchMock.mock.calls[index][0] as Request).text();
  return text === "" ? undefined : JSON.parse(text);
}

function methodOf(index: number): string {
  return (fetchMock.mock.calls[index][0] as Request).method;
}

// Waits until the observer has fetched `count` times (the initial fetch counts as 1).
async function fetchedTimes(spy: ReturnType<typeof observe>, count: number) {
  await vi.waitFor(() => expect(spy).toHaveBeenCalledTimes(count));
}

// An observer on a key (the keys are readonly tuples; the harness takes a mutable array).
function watch(client: QueryClient, key: readonly unknown[]) {
  return observe(client, [...key]);
}

describe("workspace writes", () => {
  let client: QueryClient;

  beforeEach(() => {
    resetFetch();
    setCsrf("tok");
    client = newClient();
  });

  afterEach(() => {
    cleanup();
    resetObservers();
    resetFetch();
  });

  it("useNewTab posts to the tabs route with no body and returns the new row", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(201, TAB_ROW)));
    const { result } = renderHook(() => useNewTab(), { wrapper: wrapperFor(client) });
    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync();
    });
    expect(methodOf(0)).toBe("POST");
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs");
    expect(out).toEqual(TAB_ROW);
  });

  it("useNewTab refetches the workspace list", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(201, TAB_ROW)));
    const list = watch(client, workspaceKeys.list);
    await fetchedTimes(list, 1);
    const { result } = renderHook(() => useNewTab(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync();
    });
    await fetchedTimes(list, 2);
  });

  it("useOpenFromQuestion posts to the from-question route of the question", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, TAB_ROW)));
    const { result } = renderHook(() => useOpenFromQuestion(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync(5);
    });
    expect(methodOf(0)).toBe("POST");
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/from-question/5");
  });

  it("useRenameTab posts the title as the body and refetches the list and the tab", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { id: 7, title: "Шинэ" })));
    const list = watch(client, workspaceKeys.list);
    const tab = watch(client, workspaceKeys.tab(7));
    await fetchedTimes(list, 1);
    await fetchedTimes(tab, 1);
    const { result } = renderHook(() => useRenameTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync("Шинэ");
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/rename");
    expect(await bodyOf(0)).toEqual({ title: "Шинэ" });
    await fetchedTimes(list, 2);
    await fetchedTimes(tab, 2);
  });

  it("useCloseTab posts the current tab id, returns the close text and drops the tab's cached data", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(200, { text: "«Тест» хүснэгт хаагдлаа.", next_id: 2 })),
    );
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    client.setQueryData(workspaceKeys.pane(7, "page=0"), { rows: [] });
    const list = watch(client, workspaceKeys.list);
    await fetchedTimes(list, 1);
    const { result } = renderHook(() => useCloseTab(7), { wrapper: wrapperFor(client) });
    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync(3);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/close");
    expect(await bodyOf(0)).toEqual({ current: 3 });
    expect(out).toEqual({ text: "«Тест» хүснэгт хаагдлаа.", next_id: 2 });
    expect(client.getQueryData(workspaceKeys.tab(7))).toBeUndefined();
    expect(client.getQueryData(workspaceKeys.pane(7, "page=0"))).toBeUndefined();
    await fetchedTimes(list, 2);
  });

  it("useCloseTab runs onClosed before the closed tab's cache is dropped, so the caller moves away first", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { text: "x", next_id: 2 })));
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    let seenBeforeDrop: unknown;
    const { result } = renderHook(
      () =>
        useCloseTab(7, {
          onClosed: () => {
            seenBeforeDrop = client.getQueryData(workspaceKeys.tab(7));
          },
        }),
      { wrapper: wrapperFor(client) },
    );
    await act(async () => {
      await result.current.mutateAsync(7);
    });
    expect(seenBeforeDrop).toEqual({ ...TAB_ROW, chat: CHAT });
    expect(client.getQueryData(workspaceKeys.tab(7))).toBeUndefined();
  });

  it("useCloseTab of the last tab drops its row from the list, and nothing reads the closed id", async () => {
    fetchMock.mockImplementation((request: Request) =>
      Promise.resolve(
        request.method === "POST"
          ? jsonResponse(200, { text: "x", next_id: null })
          : jsonResponse(200, { tabs: [], newest_id: null, max_tabs: 20 }),
      ),
    );
    client.setQueryData(workspaceKeys.list, { tabs: [TAB_ROW], newest_id: 7, max_tabs: 20 });
    const { result } = renderHook(() => useCloseTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync(7);
    });
    expect(client.getQueryData(workspaceKeys.list)).toEqual({ tabs: [], newest_id: null, max_tabs: 20 });
    const reads = fetchMock.mock.calls
      .map((call) => call[0] as Request)
      .filter((request) => request.method === "GET")
      .map((request) => new URL(request.url).pathname);
    expect(reads.some((path) => path.includes("/tabs/7"))).toBe(false);
  });

  it("useDeleteSaved runs onDeleted before the deleted table's cache is dropped", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { text: "Устгалаа." })));
    client.setQueryData(savedKeys.table(4), { id: 4 });
    let seenBeforeDrop: unknown;
    const { result } = renderHook(
      () =>
        useDeleteSaved(4, {
          onDeleted: () => {
            seenBeforeDrop = client.getQueryData(savedKeys.table(4));
          },
        }),
      { wrapper: wrapperFor(client) },
    );
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(seenBeforeDrop).toEqual({ id: 4 });
    expect(client.getQueryData(savedKeys.table(4))).toBeUndefined();
  });

  it("useAskTab posts the question, writes the returned chat into the tab cache and refetches neither when nothing changed", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(200, { chat: CHAT_AFTER, table_changed: false, title_changed: false, zero_rows: false })),
    );
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    const pane = watch(client, workspaceKeys.pane(7, "page=0"));
    const list = watch(client, workspaceKeys.list);
    await fetchedTimes(pane, 1);
    await fetchedTimes(list, 1);
    const { result } = renderHook(() => useAskTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync("Жил бүрийн тоо");
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/ask");
    expect(await bodyOf(0)).toEqual({ q: "Жил бүрийн тоо" });
    expect(client.getQueryData(workspaceKeys.tab(7))).toEqual({ ...TAB_ROW, chat: CHAT_AFTER });
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(pane).toHaveBeenCalledTimes(1);
    expect(list).toHaveBeenCalledTimes(1);
  });

  it("useAskTab refetches the pane when the table changed", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(200, { chat: CHAT_AFTER, table_changed: true, title_changed: false, zero_rows: false })),
    );
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    const pane = watch(client, workspaceKeys.pane(7, "page=0"));
    const list = watch(client, workspaceKeys.list);
    await fetchedTimes(pane, 1);
    await fetchedTimes(list, 1);
    const { result } = renderHook(() => useAskTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync("q");
    });
    await fetchedTimes(pane, 2);
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(list).toHaveBeenCalledTimes(1);
  });

  it("useAskTab refetches the list when the title changed", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(200, { chat: CHAT_AFTER, table_changed: false, title_changed: true, zero_rows: false })),
    );
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    const pane = watch(client, workspaceKeys.pane(7, "page=0"));
    const list = watch(client, workspaceKeys.list);
    await fetchedTimes(pane, 1);
    await fetchedTimes(list, 1);
    const { result } = renderHook(() => useAskTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync("q");
    });
    await fetchedTimes(list, 2);
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(pane).toHaveBeenCalledTimes(1);
  });

  it("useAskTab: a late answer to an earlier question does not overwrite the newer chat", async () => {
    let releaseFirst!: (value: Response) => void;
    fetchMock
      .mockImplementationOnce(() => new Promise<Response>((resolve) => (releaseFirst = resolve)))
      .mockImplementationOnce(() =>
        Promise.resolve(jsonResponse(200, { chat: CHAT_AFTER, table_changed: false, title_changed: false, zero_rows: false })),
      );
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT });
    const { result } = renderHook(() => useAskTab(7), { wrapper: wrapperFor(client) });
    const first = result.current.mutateAsync("first").catch(() => undefined);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    await act(async () => {
      await result.current.mutateAsync("second");
    });
    expect(client.getQueryData(workspaceKeys.tab(7))).toEqual({ ...TAB_ROW, chat: CHAT_AFTER });
    await act(async () => {
      releaseFirst(jsonResponse(200, { chat: { ...CHAT, sql: "SELECT 'stale'" }, table_changed: false, title_changed: false, zero_rows: false }));
      await first;
    });
    expect(client.getQueryData(workspaceKeys.tab(7))).toEqual({ ...TAB_ROW, chat: CHAT_AFTER });
  });

  it("useUndoTab posts to the undo route, writes the chat and refetches the pane only when the table changed", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { chat: CHAT, table_changed: false })));
    client.setQueryData(workspaceKeys.tab(7), { ...TAB_ROW, chat: CHAT_AFTER });
    const pane = watch(client, workspaceKeys.pane(7, "page=0"));
    await fetchedTimes(pane, 1);
    const { result } = renderHook(() => useUndoTab(7), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/undo");
    expect(client.getQueryData(workspaceKeys.tab(7))).toEqual({ ...TAB_ROW, chat: CHAT });
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(pane).toHaveBeenCalledTimes(1);
  });

  it("useSaveTable posts the pane's address fields and refetches the saved lists", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(201, { id: 3, name: "Отчёт" })));
    const saved = watch(client, savedKeys.list("", ""));
    await fetchedTimes(saved, 1);
    const { result } = renderHook(() => useSaveTable(7), { wrapper: wrapperFor(client) });
    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync(SAVE_BODY);
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/save");
    expect(await bodyOf(0)).toEqual(SAVE_BODY);
    expect(out).toEqual({ id: 3, name: "Отчёт" });
    await fetchedTimes(saved, 2);
  });

  it("useDeleteSaved posts to the saved delete route and refetches the saved lists", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, { text: "Устгалаа." })));
    const saved = watch(client, savedKeys.list("", ""));
    await fetchedTimes(saved, 1);
    const { result } = renderHook(() => useDeleteSaved(4), { wrapper: wrapperFor(client) });
    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync();
    });
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/saved/4/delete");
    expect(methodOf(0)).toBe("POST");
    expect(out).toEqual({ text: "Устгалаа." });
    await fetchedTimes(saved, 2);
  });

  it("a 409 refusal rejects with WorkspaceWriteError carrying the code and the detail text verbatim", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(409, { code: "limit", detail: LIMIT })));
    const { result } = renderHook(() => useNewTab(), { wrapper: wrapperFor(client) });
    const error = (await rejectionOf(() => result.current.mutateAsync())) as WorkspaceWriteError;
    expect(error).toBeInstanceOf(WorkspaceWriteError);
    expect(error.status).toBe(409);
    expect(error.code).toBe("limit");
    expect(error.text).toBe(LIMIT);
  });

  it("a 400 refusal of a blank rename surfaces the Django line as text", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(400, { code: "bad_input", detail: EMPTY_TITLE })),
    );
    const { result } = renderHook(() => useRenameTab(7), { wrapper: wrapperFor(client) });
    const error = (await rejectionOf(() => result.current.mutateAsync(" "))) as WorkspaceWriteError;
    expect(error).toBeInstanceOf(WorkspaceWriteError);
    expect(error.status).toBe(400);
    expect(error.code).toBe("bad_input");
    expect(error.text).toBe(EMPTY_TITLE);
  });

  it("a 404 refusal in the read-route shape takes its text from the first form error", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(404, { field_errors: {}, form_errors: ["Олдсонгүй."], code: "not_found" })),
    );
    const { result } = renderHook(() => useCloseTab(99), { wrapper: wrapperFor(client) });
    const error = (await rejectionOf(() => result.current.mutateAsync(null))) as WorkspaceWriteError;
    expect(error).toBeInstanceOf(WorkspaceWriteError);
    expect(error.status).toBe(404);
    expect(error.code).toBe("not_found");
    expect(error.text).toBe("Олдсонгүй.");
  });

  it("a workspace-off 404 on a write rejects with WorkspaceOffError", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(404, { field_errors: {}, form_errors: ["Workspace is off"], code: "workspace_off" })),
    );
    const { result } = renderHook(() => useNewTab(), { wrapper: wrapperFor(client) });
    expect(await rejectionOf(() => result.current.mutateAsync())).toBeInstanceOf(WorkspaceOffError);
  });

  it("a CSRF refusal refetches meta and retries the write once", async () => {
    fetchMock
      .mockResolvedValueOnce(csrfFailure())
      .mockResolvedValueOnce(jsonResponse(200, metaBody("new")))
      .mockResolvedValueOnce(jsonResponse(201, TAB_ROW));
    const { result } = renderHook(() => useNewTab(), { wrapper: wrapperFor(client) });
    let out: unknown;
    await act(async () => {
      out = await result.current.mutateAsync();
    });
    expect(urlOf(1).pathname).toBe("/api/v1/meta");
    expect(urlOf(2).pathname).toBe("/api/v1/assistant/workspace/tabs");
    expect(out).toEqual(TAB_ROW);
  });
});

const PRINT = {
  title: "Тест",
  today: "2026-12-01",
  lines: ["Нийт: 2"],
  headers: ["NAME"],
  rows: [[{ text: "Бат", numeric: false }]],
  cut: false,
  count: 2,
};
const PRINT_LINE = "Экспорт хийх боломжгүй.";

describe("workspace outputs", () => {
  let client: QueryClient;

  beforeEach(() => {
    resetFetch();
    client = newClient();
  });

  afterEach(() => {
    cleanup();
    resetObservers();
    resetFetch();
    focusManager.setFocused(undefined);
    vi.restoreAllMocks();
  });

  it("test_print_query_does_not_refetch_on_focus", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, PRINT)));
    const { result } = renderHook(() => useWorkspacePrint(7, "page=0"), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/print");
  });

  it("test_print_query_409_exposes_the_detail_line", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(409, { code: "refused", detail: PRINT_LINE })));
    const { result } = renderHook(() => useWorkspacePrint(7, "page=0"), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    const error = result.current.error as WorkspaceWriteError;
    expect(error).toBeInstanceOf(WorkspaceWriteError);
    expect(error.status).toBe(409);
    expect(error.text).toBe(PRINT_LINE);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("test_download_excel_saves_with_the_server_file_name", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response("xlsx-bytes", {
        status: 200,
        headers: { "Content-Disposition": "attachment; filename*=UTF-8''%D0%91%D0%B0%D1%82.xlsx" },
      }),
    );
    URL.createObjectURL = vi.fn(() => "blob:ws");
    URL.revokeObjectURL = vi.fn();
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    await downloadExcel("ws", 7, "?page=0&sort=NAME%3Aasc");
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/excel");
    expect(urlOf(0).search).toBe("?page=0&sort=NAME%3Aasc");
    expect(names).toEqual(["Бат.xlsx"]);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
  });

  it("test_download_excel_409_throws_the_line_and_saves_nothing", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(409, { code: "refused", detail: PRINT_LINE })));
    URL.createObjectURL = vi.fn(() => "blob:ws");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const caught = (await rejectionOf(() => downloadExcel("saved", 4, "page=0"))) as Error;
    expect(caught.message).toBe(PRINT_LINE);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/saved/4/excel");
    expect(click).not.toHaveBeenCalled();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("test_fetch_copy_returns_text_rows_and_cut", async () => {
    const copy = { text: "NAME\nБат\n", rows: 1, cut: false };
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, copy)));
    const out: WorkspaceCopyOut = await fetchCopy("saved", 4, "page=0&sort=DEPT%3Adesc");
    expect(out).toEqual(copy);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/saved/4/copy");
    expect(urlOf(0).search).toBe("?page=0&sort=DEPT%3Adesc");
  });

  it("test_fetch_copy_401_redirects_to_login", async () => {
    window.history.pushState({}, "", "/assistant/workspace");
    const assign = vi.spyOn(nav, "assign").mockImplementation(() => undefined);
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(401, { field_errors: {}, form_errors: [], code: "not_authenticated" })),
    );
    await rejectionOf(() => fetchCopy("ws", 7, "page=0"));
    expect(assign).toHaveBeenCalledWith("/login?next=%2Fassistant%2Fworkspace");
  });
});

const CHART_OUT = { category: "Алба", chart: null, has_chart: false, heads: [], lines: [], status_line: "" };

describe("workspace chart", () => {
  let client: QueryClient;

  beforeEach(() => {
    resetFetch();
    client = newClient();
  });

  afterEach(() => {
    cleanup();
    resetObservers();
    resetFetch();
  });

  it("test_chart_query_key_is_under_the_pane_prefix", async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, CHART_OUT)));
    const { result } = renderHook(() => useWorkspaceChart(7, true), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/workspace/tabs/7/chart");
    expect(workspaceKeys.chart(7)).toEqual(["assistant", "workspace", "pane", 7, "chart"]);
    expect(workspaceKeys.chart(7).slice(0, 4)).toEqual(workspaceKeys.panes(7));
    const query = client.getQueryCache().find({ queryKey: workspaceKeys.chart(7) });
    expect(query?.options.gcTime).toBe(0);
    // An ask or an undo invalidates the pane prefix, and the chart is refetched with it.
    await client.invalidateQueries({ queryKey: workspaceKeys.panes(7) });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it("test_chart_query_does_not_run_when_disabled", async () => {
    const { result } = renderHook(() => useWorkspaceChart(7, false), { wrapper: wrapperFor(client) });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(result.current.fetchStatus).toBe("idle");
  });

  it("test_chart_query_404_surfaces_status", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(jsonResponse(404, { field_errors: {}, form_errors: [], code: "not_found" })),
    );
    const { result } = renderHook(() => useWorkspaceChart(7, true), { wrapper: wrapperFor(client) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status?: number }).status).toBe(404);
  });
});
