import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAiSuggestions } from "./useAiSuggestions";

const h = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../../api/client", () => ({
  api: { GET: (...args: unknown[]) => h.get(...args), POST: vi.fn() },
  setCsrf: vi.fn(),
  getCsrf: vi.fn(() => "tok"),
  redirectToLogin: vi.fn(),
  nav: { assign: vi.fn() },
}));

const ID = "3f1c2b7e-0a4d-4c8e-9b21-6d5e7a8f9012";

function ok(data: unknown) {
  return { data, error: undefined, response: { ok: true, status: 200 } };
}

function wrapperWith(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

describe("useAiSuggestions", () => {
  beforeEach(() => {
    h.get.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it("is idle and asks nothing when no guesses are pending", () => {
    const client = newClient();
    const { result } = renderHook(() => useAiSuggestions(ID, false), { wrapper: wrapperWith(client) });

    expect(result.current).toEqual({ status: "idle", guesses: null });
    expect(h.get).not.toHaveBeenCalled();
  });

  it("waits while the guesses load, then returns them as done", async () => {
    let answer: (value: unknown) => void = () => {};
    h.get.mockImplementation(() => new Promise((resolve) => (answer = resolve)));
    const client = newClient();
    const { result } = renderHook(() => useAiSuggestions(ID, true), { wrapper: wrapperWith(client) });

    expect(result.current.status).toBe("waiting");
    answer(ok({ failed: false, suggestions: { "2": "department" } }));

    await waitFor(() => expect(result.current.status).toBe("done"));
    expect(result.current.guesses).toEqual({ "2": "department" });
  });

  it("a failed answer is failed, with no guesses", async () => {
    h.get.mockResolvedValue(ok({ failed: true, suggestions: {} }));
    const client = newClient();
    const { result } = renderHook(() => useAiSuggestions(ID, true), { wrapper: wrapperWith(client) });

    await waitFor(() => expect(result.current.status).toBe("failed"));
    expect(result.current.guesses).toBeNull();
  });

  it("asks once, however often the page renders", async () => {
    h.get.mockResolvedValue(ok({ failed: false, suggestions: {} }));
    const client = newClient();
    const { result, rerender } = renderHook(() => useAiSuggestions(ID, true), { wrapper: wrapperWith(client) });

    await waitFor(() => expect(result.current.status).toBe("done"));
    rerender();
    rerender();
    expect(h.get).toHaveBeenCalledTimes(1);
  });

  it("guesses marked stale by a reread are not returned until the new answer comes", async () => {
    const client = newClient();
    client.setQueryData(["staff-import", ID, "ai"], { failed: false, suggestions: { "0": "family_name" } });
    await client.invalidateQueries({ queryKey: ["staff-import", ID, "ai"], refetchType: "none" });
    h.get.mockResolvedValue(ok({ failed: false, suggestions: { "1": "department" } }));

    const { result } = renderHook(() => useAiSuggestions(ID, true), { wrapper: wrapperWith(client) });

    expect(result.current.status).toBe("waiting");
    await waitFor(() => expect(result.current.status).toBe("done"));
    expect(result.current.guesses).toEqual({ "1": "department" });
    expect(h.get).toHaveBeenCalledTimes(1);
  });
});
