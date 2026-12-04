// The assistant's answers (POST /api/v1/assistant/ask, pick, verify). Plain requests through the api client, no TanStack
// cache: each answer depends on the question and on who asks. A CSRF refusal refetches meta and retries once
// (postWithCsrfRetry); any other failure carries the server's `code` (for example "assistant_off" when the assistant is
// switched off), read from the same error shape as the other clients.
import type { QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { postWithCsrfRetry, type Settled } from "./mutate";
import type { components } from "./schema";

export type AssistantCard = components["schemas"]["AssistantCardOut"];
export type AssistantCardLink = components["schemas"]["AssistantLinkOut"];
export type AssistantPickBody = components["schemas"]["AssistantPickBodyOut"];
type AssistantVerifyOut = components["schemas"]["AssistantVerifyOut"];

// The generated types give a card's pick `rest` as string[][] on the request side and as [string, string] tuples on the
// answer side. The JSON on the wire is the same, so the answer of ask and pick is read as a card with this one cast.
async function cardAnswer(send: ReturnType<typeof api.POST>): Promise<Settled<AssistantCard>> {
  return (await send) as Settled<AssistantCard>;
}

// Asks a question. `prev` is the thread's remembered query string (sent as "" when there is none).
export async function askAssistant(
  queryClient: QueryClient,
  q: string,
  prev: string | null,
  signal?: AbortSignal,
): Promise<AssistantCard> {
  return postWithCsrfRetry<AssistantCard>(queryClient, () =>
    cardAnswer(api.POST("/api/v1/assistant/ask", { body: { q, prev: prev ?? "" }, signal })),
  );
}

// Follows a choice or a follow-up. The body is the pick body of the card, sent as given.
export async function pickAssistant(
  queryClient: QueryClient,
  body: AssistantPickBody,
  signal?: AbortSignal,
): Promise<AssistantCard> {
  return postWithCsrfRetry<AssistantCard>(queryClient, () =>
    cardAnswer(api.POST("/api/v1/assistant/pick", { body, signal })),
  );
}

// Marks question `questionId` as verified. Resolves to the server's ok flag.
export async function verifyAssistant(queryClient: QueryClient, questionId: number): Promise<boolean> {
  const out = await postWithCsrfRetry<AssistantVerifyOut>(queryClient, () =>
    api.POST("/api/v1/assistant/verify", { body: { question_id: String(questionId) } }),
  );
  return out.ok;
}
