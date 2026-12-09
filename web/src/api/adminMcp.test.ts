// The harness is imported first: it stubs fetch before ./client (and so ./adminMcp) load.
import { fetchMock, jsonResponse, newClient, resetFetch, resetObservers, wrapperFor } from "./testSupport";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setCsrf } from "./client";
import { isNotInPlan, useAdminMcpPlan, useIssueToken, useTokenForm } from "./adminMcp";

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

describe("MCP token api", () => {
  it("reads the issue form from /api/v1/admin-mcp/tokens/form", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { can_add: true, users: [{ value: "3", label: "anna.b" }] }));
    const { result } = renderHook(() => useTokenForm(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(new URL(requestOf(0).url).pathname).toBe("/api/v1/admin-mcp/tokens/form");
    expect(result.current.data?.users[0].label).toBe("anna.b");
  });

  it("issues a token with user_id as a number and returns the raw token in the answer", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, {
        ok: true,
        id: 7,
        prefix: "mhc_abcd",
        token: "mhc_abcdRAW1234567",
        field_errors: {},
        form_errors: [],
      }),
    );
    const { result } = renderHook(() => useIssueToken(), { wrapper: wrapperFor(newClient()) });
    let answer: { token: string | null } | undefined;
    await act(async () => {
      answer = await result.current.mutateAsync({ userId: 3, name: "Claude Desktop" });
    });
    const request = requestOf(0);
    expect(request.method).toBe("POST");
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-mcp/tokens");
    expect(JSON.parse(await request.text())).toEqual({ user_id: 3, name: "Claude Desktop" });
    expect(answer?.token).toBe("mhc_abcdRAW1234567");
  });
});

describe("the issue mutation keeps nothing after the answer", () => {
  it("the issue mutation has gcTime 0 (the raw token is only its answer)", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: true, id: 7, prefix: "mhc_abcd", token: "mhc_x", field_errors: {}, form_errors: [] }),
    );
    const client = newClient();
    const { result } = renderHook(() => useIssueToken(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ userId: 3, name: "Claude Desktop" });
    });
    const mutations = client.getMutationCache().getAll();
    expect(mutations.length).toBe(1);
    expect(mutations[0].options.gcTime).toBe(0);
  });
});

describe("MCP plan api", () => {
  it("reads whether the plan includes AI холболт from /api/v1/admin-mcp/plan", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { in_plan: false }));
    const { result } = renderHook(() => useAdminMcpPlan(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(new URL(requestOf(0).url).pathname).toBe("/api/v1/admin-mcp/plan");
    expect(result.current.data?.in_plan).toBe(false);
  });

  // A 403 is used because retryMe does not retry it (a 500 would be retried with back-off and slow the test).
  it("a plan read that fails is an error query, not an answer", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { field_errors: {}, form_errors: [] }));
    const { result } = renderHook(() => useAdminMcpPlan(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.data).toBeUndefined();
  });
});

describe("the plan refusal of an issue", () => {
  it("an issue refused as not_in_plan rejects with that code and writes nothing else", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(403, {
        field_errors: {},
        form_errors: ["Таны багцад AI холболт багтаагүй."],
        code: "not_in_plan",
      }),
    );
    const { result } = renderHook(() => useIssueToken(), { wrapper: wrapperFor(newClient()) });
    let caught: unknown;
    await act(async () => {
      try {
        await result.current.mutateAsync({ userId: 3, name: "Claude Desktop" });
      } catch (error) {
        caught = error;
      }
    });
    expect(isNotInPlan(caught)).toBe(true);
    expect((caught as { status?: number }).status).toBe(403);
  });

  it("isNotInPlan is false for another refusal", () => {
    expect(isNotInPlan(Object.assign(new Error("x"), { code: "forbidden" }))).toBe(false);
    expect(isNotInPlan(new Error("x"))).toBe(false);
    expect(isNotInPlan(null)).toBe(false);
  });
});
