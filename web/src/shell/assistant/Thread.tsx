// The assistant panel's thread: one item per question, each with its answer slot (palette.js threadItem, drawThread and
// the waiting, failed, retried and unanswered lines). A question is text only, right-aligned. An answered item draws its
// card (AnswerCard). The Mongolian lines are copied from palette.js: ASK_WAIT, ASK_FAIL, RETRIED_HTML, RETRY_TEXT,
// UNANSWERED. Thread draws nothing for an empty thread.
import type { AssistantCard } from "../../api/assistant";
import { AnswerCard } from "./AnswerCard";
import type { ThreadItem } from "./threadStore";

type AssistantChoice = AssistantCard["choices"][number];

type ThreadProps = {
  items: ThreadItem[];
  pendingIds: Set<string>;
  failedIds: Set<string>;
  busyIds: Set<string>;
  verified: Set<number>;
  onFollow(choice: AssistantChoice, originId: string): void;
  onRetry(id: string): void;
  onVerify(questionId: number): void;
  onNavigate?: () => void;
};

// The palette.js classes of a thread item (the question is a bubble on the right).
const ITEM = "mt-4 first:mt-0";
const QUESTION = "ml-auto w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-violet-600 px-3.5 py-2 text-white";
const WAITING = "mt-2 flex items-center gap-2 px-1 py-2 text-sm text-slate-500";
const DOT = "h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400";
const STATUS = "px-3 py-2 text-sm text-slate-500";
const RETRY_BUTTON = "mt-1 rounded-lg px-2.5 py-1.5 text-sm text-violet-700 hover:bg-violet-50 max-sm:min-h-11";
const RETRIED = "px-1 text-sm text-slate-500";

const WAIT_TEXT = "Хариулт хайж байна…";
const FAIL_TEXT = "Хариулт авч чадсангүй. Дахин оролдоно уу.";
const RETRIED_TEXT = "Дахин асуулаа.";
const RETRY_TEXT = "Дахин асуух";
const UNANSWERED_TEXT = "Хариулт ирсэнгүй.";

export function Thread({
  items,
  pendingIds,
  failedIds,
  busyIds,
  verified,
  onFollow,
  onRetry,
  onVerify,
  onNavigate,
}: ThreadProps) {
  if (items.length === 0) return null;
  return (
    <ul data-assistant-thread>
      {items.map((item) => {
        const answered = item.card !== null && !item.retried && !pendingIds.has(item.id) && !failedIds.has(item.id);
        return (
          <li
            key={item.id}
            data-assistant-item
            data-id={item.id}
            data-answered={answered ? "" : undefined}
            className={ITEM}
          >
            <p data-assistant-question className={QUESTION}>
              {item.q}
            </p>
            <div data-assistant-slot>
              {slotOf(item, {
                pendingIds,
                failedIds,
                busyIds,
                verified,
                onFollow,
                onRetry,
                onVerify,
                onNavigate,
              })}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

type SlotProps = Omit<ThreadProps, "items">;

// The answer slot of one item. Pending comes first, then failed, then retried, then the card, and an item with none of
// these (a question stored before the reload, never answered) gets the unanswered line with the retry button.
function slotOf(item: ThreadItem, props: SlotProps) {
  if (props.pendingIds.has(item.id)) {
    return (
      <p role="status" className={WAITING}>
        <span className="flex gap-1" aria-hidden="true">
          <span className={DOT} style={{ animationDelay: "0ms" }} />
          <span className={DOT} style={{ animationDelay: "150ms" }} />
          <span className={DOT} style={{ animationDelay: "300ms" }} />
        </span>
        {WAIT_TEXT}
      </p>
    );
  }
  if (props.failedIds.has(item.id)) {
    // A failed follow-up without a usable pick cannot be asked again as a typed question: plain text, no button.
    if (item.followed && !item.pick) return <p role="status" className={STATUS}>{FAIL_TEXT}</p>;
    return <RetryLine id={item.id} text={FAIL_TEXT} onRetry={props.onRetry} />;
  }
  if (item.retried) {
    return <p className={RETRIED}>{RETRIED_TEXT}</p>;
  }
  if (item.card) {
    const card = item.card;
    return (
      <AnswerCard
        card={card}
        onFollow={(choice) => props.onFollow(choice, item.id)}
        onVerify={props.onVerify}
        onNavigate={props.onNavigate}
        followDisabled={props.busyIds.has(item.id)}
        verified={card.question_id !== 0 && props.verified.has(card.question_id)}
      />
    );
  }
  // A follow-up whose pick is missing or invalid cannot be asked again: plain text, no button. A typed question keeps the button.
  if (item.followed && !item.pick) {
    return <p role="status" className={STATUS}>{UNANSWERED_TEXT}</p>;
  }
  return <RetryLine id={item.id} text={UNANSWERED_TEXT} onRetry={props.onRetry} />;
}

// A line of text and the «Дахин асуух» button, which asks the item's question again.
function RetryLine({ id, text, onRetry }: { id: string; text: string; onRetry(id: string): void }) {
  return (
    <>
      <p role="status" className={STATUS}>
        {text}
      </p>
      <button type="button" data-assistant-retry className={RETRY_BUTTON} onClick={() => onRetry(id)}>
        {RETRY_TEXT}
      </button>
    </>
  );
}
