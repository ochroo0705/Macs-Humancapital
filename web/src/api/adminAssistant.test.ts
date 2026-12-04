// The harness is imported first: it stubs fetch before ./client (and so ./adminAssistant) load.
import { fetchMock, jsonResponse, newClient, resetFetch, resetObservers, wrapperFor } from "./testSupport";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setCsrf } from "./client";
import {
  useAssistantSettings,
  useExampleForm,
  useSaveAssistantSettings,
  useSaveExample,
  useTestAssistantConnection,
} from "./adminAssistant";

function requestOf(index: number): Request {
  return fetchMock.mock.calls[index][0] as Request;
}

beforeEach(() => {
  setCsrf("tok");
});

afterEach(() => {
  cleanup();
  resetObservers();
  resetFetch();
});

describe("assistant settings api", () => {
  it("reads the settings page from /api/v1/admin-assistant/settings and carries has_key, never a key", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { can_change: true, fields: [], has_key: true, is_new: false, providers: [] }),
    );
    const { result } = renderHook(() => useAssistantSettings(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(new URL(requestOf(0).url).pathname).toBe("/api/v1/admin-assistant/settings");
    expect(result.current.data?.has_key).toBe(true);
  });

  it("the connection test posts the typed values to /settings/test and never to /settings", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, message: "Холбогдлоо (12 мс)." }));
    const { result } = renderHook(() => useTestAssistantConnection(), { wrapper: wrapperFor(newClient()) });
    await act(async () => {
      await result.current.mutateAsync({ provider: "openai", api_key: "", model: "gpt-b", timeout: "20" });
    });
    const request = requestOf(0);
    expect(request.method).toBe("POST");
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-assistant/settings/test");
    expect(JSON.parse(await request.text())).toEqual({
      values: { provider: "openai", api_key: "", model: "gpt-b", timeout: "20" },
    });
    expect(fetchMock.mock.calls.length).toBe(1);
  });

  it("the save posts to /settings with the values", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, id: 1, field_errors: {}, form_errors: [] }));
    const { result } = renderHook(() => useSaveAssistantSettings(), { wrapper: wrapperFor(newClient()) });
    await act(async () => {
      await result.current.mutateAsync({ provider: "", api_key: "", model: "", timeout: "20" });
    });
    expect(new URL(requestOf(0).url).pathname).toBe("/api/v1/admin-assistant/settings");
  });
});

describe("correction form api", () => {
  it("the load asks the form route with source in the query and no pk for an add", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, {
        can_change: true,
        fields: [],
        id: null,
        is_new: true,
        title: "Сурсан жишээ, тест",
        readonly: {},
      }),
    );
    renderHook(() => useExampleForm(undefined, "4"), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const url = new URL(requestOf(0).url);
    expect(url.pathname).toBe("/api/v1/admin-assistant/examples/form");
    expect(url.searchParams.get("source")).toBe("4");
    expect(url.searchParams.has("pk")).toBe(false);
  });

  it("the save of an add posts pk null with the values as typed, source included", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true, id: 9, field_errors: {}, form_errors: [], warning: "" }));
    const { result } = renderHook(() => useSaveExample(undefined), { wrapper: wrapperFor(newClient()) });
    await act(async () => {
      await result.current.mutateAsync({ question: "Сайн уу?", source: "4", active: true });
    });
    const request = requestOf(0);
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-assistant/examples/save");
    expect(JSON.parse(await request.text())).toEqual({
      pk: null,
      values: { question: "Сайн уу?", source: "4", active: true },
    });
  });
});

describe("secret-carrying mutations keep nothing after the answer", () => {
  it("the save and the connection test both have gcTime 0 (the typed key is their variable)", async () => {
    // A fresh answer per call: one Response body can be read only once.
    fetchMock.mockImplementation(async () => jsonResponse(200, { ok: true, id: 1, field_errors: {}, form_errors: [] }));
    const client = newClient();
    const save = renderHook(() => useSaveAssistantSettings(), { wrapper: wrapperFor(client) });
    const test = renderHook(() => useTestAssistantConnection(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await save.result.current.mutateAsync({ provider: "openai", api_key: "k", model: "m", timeout: "20" });
    });
    await act(async () => {
      await test.result.current.mutateAsync({ provider: "openai", api_key: "k", model: "m", timeout: "20" });
    });
    const mutations = client.getMutationCache().getAll();
    expect(mutations.length).toBe(2);
    for (const mutation of mutations) expect(mutation.options.gcTime).toBe(0);
  });
});
