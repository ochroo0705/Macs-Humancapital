// The harness is imported first: it stubs fetch before ./client (and so ./assistant) load.
import { csrfFailure, fetchMock, jsonResponse, metaBody, newClient, rejectionOf, resetFetch, urlOf } from "./testSupport";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { QueryClient } from "@tanstack/react-query";
import { setCsrf } from "./client";
import { askAssistant, pickAssistant, verifyAssistant, type AssistantCard, type AssistantPickBody } from "./assistant";

const CARD: AssistantCard = {
  ask_more: "",
  ask_note: "",
  can_verify: false,
  lead: "",
  chips: [],
  choices: [],
  context: null,
  headline: "Тест",
  hint: "",
  kind: "text",
  lines: ["Нэг мөр"],
  links: [],
  more_note: "",
  not_applied: [],
  note: "",
  open_parts: [],
  people: [],
  people_heading: "",
  people_more: false,
  question_id: 7,
  sql: null,
  workspace_ok: true,
};

const PICK: AssistantPickBody = {
  chart_by: "",
  chart_kind: "bar",
  id: 3,
  param: "dept",
  query: "a=1",
  rest: [["b", "2"]],
  want: "count",
};

// The request sent at call `index`, read as JSON.
async function bodyOf(index: number): Promise<unknown> {
  return (fetchMock.mock.calls[index][0] as Request).clone().json();
}

let client: QueryClient;

describe("askAssistant", () => {
  beforeEach(() => {
    resetFetch();
    client = newClient();
    fetchMock.mockResolvedValue(jsonResponse(200, CARD));
  });
  afterEach(() => resetFetch());

  it("posts q with an empty prev when there is no thread yet", async () => {
    await askAssistant(client, "q", null);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/ask");
    expect(await bodyOf(0)).toEqual({ q: "q", prev: "" });
  });

  it("posts the given prev", async () => {
    await askAssistant(client, "q", "a=1&b=2");
    expect(await bodyOf(0)).toEqual({ q: "q", prev: "a=1&b=2" });
  });

  it("returns the card as sent", async () => {
    await expect(askAssistant(client, "q", null)).resolves.toEqual(CARD);
  });

  it("rejects a 404 assistant_off with that code and does not retry", async () => {
    fetchMock.mockResolvedValue(jsonResponse(404, { field_errors: {}, form_errors: [], code: "assistant_off" }));
    const error = (await rejectionOf(() => askAssistant(client, "q", null))) as { code?: string; status?: number };
    expect(error.code).toBe("assistant_off");
    expect(error.status).toBe(404);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("a CSRF 403 refetches meta and retries once", async () => {
    setCsrf("stale");
    fetchMock
      .mockResolvedValueOnce(csrfFailure())
      .mockResolvedValueOnce(jsonResponse(200, metaBody("fresh")))
      .mockResolvedValueOnce(jsonResponse(200, CARD));
    await expect(askAssistant(client, "q", null)).resolves.toEqual(CARD);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(urlOf(1).pathname).toBe("/api/v1/meta");
    expect((fetchMock.mock.calls[2][0] as Request).headers.get("X-CSRFToken")).toBe("fresh");
  });
});

describe("pickAssistant", () => {
  beforeEach(() => {
    resetFetch();
    client = newClient();
    fetchMock.mockResolvedValue(jsonResponse(200, CARD));
  });
  afterEach(() => resetFetch());

  it("posts the pick body as given", async () => {
    await pickAssistant(client, PICK);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/pick");
    expect(await bodyOf(0)).toEqual(PICK);
  });

  it("a CSRF 403 refetches meta and retries once", async () => {
    setCsrf("stale");
    fetchMock
      .mockResolvedValueOnce(csrfFailure())
      .mockResolvedValueOnce(jsonResponse(200, metaBody("fresh")))
      .mockResolvedValueOnce(jsonResponse(200, CARD));
    await expect(pickAssistant(client, PICK)).resolves.toEqual(CARD);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(urlOf(1).pathname).toBe("/api/v1/meta");
  });
});

describe("verifyAssistant", () => {
  beforeEach(() => {
    resetFetch();
    client = newClient();
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));
  });
  afterEach(() => resetFetch());

  it("posts the question id as a string and returns ok", async () => {
    await expect(verifyAssistant(client, 7)).resolves.toBe(true);
    expect(urlOf(0).pathname).toBe("/api/v1/assistant/verify");
    expect(await bodyOf(0)).toEqual({ question_id: "7" });
  });

  it("a CSRF 403 refetches meta and retries once", async () => {
    setCsrf("stale");
    fetchMock
      .mockResolvedValueOnce(csrfFailure())
      .mockResolvedValueOnce(jsonResponse(200, metaBody("fresh")))
      .mockResolvedValueOnce(jsonResponse(200, { ok: false }));
    await expect(verifyAssistant(client, 7)).resolves.toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(urlOf(1).pathname).toBe("/api/v1/meta");
  });
});
