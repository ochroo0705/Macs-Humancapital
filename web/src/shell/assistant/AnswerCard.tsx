// One answer card of the assistant panel. The server builds the card (app/assistant/answer_card.py); this file only draws it,
// following the Django templates (assistant/templates/assistant/_answer.html, _table_answer.html, _action_answer.html,
// _action_rows.html, _sql_answer.html). Every string is a React text child: nothing here is HTML. The literals below are
// the ones the React side owns verbatim; all other text comes from the card.
import { useRef, useState, type ReactNode } from "react";
import type { AssistantCard, AssistantCardLink } from "../../api/assistant";
import { useOpenFromQuestion } from "../../api/assistantWorkspace";
import { useTransitionNavigate } from "../../lib/viewTransition";
import { errorText, tabAddress } from "../../screens/workspace/TabMenu";
import { CardLinkView } from "./CardLinkView";

type AssistantChoice = AssistantCard["choices"][number];
type AssistantPersonOut = AssistantCard["people"][number];

type AnswerCardProps = {
  card: AssistantCard;
  onFollow(choice: AssistantChoice): void;
  onVerify(questionId: number): void;
  onNavigate?: () => void;
  followDisabled: boolean;
  verified: boolean;
};

// The Django templates' classes. The dark theme inverts the slate scale, so there are no dark: variants.
const ROOT = "m-2 rounded-xl border border-violet-200 bg-violet-50 p-3 text-sm";
const PRIMARY_LINK = "inline-flex items-center rounded-lg bg-violet-600 px-3 py-1.5 text-white hover:bg-violet-700 max-sm:min-h-11";
const SECONDARY_LINK =
  "inline-flex items-center rounded-lg border border-violet-200 bg-surface px-3 py-1.5 text-violet-800 hover:bg-violet-100 max-sm:min-h-11";
const ALSO_LINK = "inline-flex items-center rounded-lg px-2 py-1 text-xs text-violet-700 hover:bg-violet-100 max-sm:min-h-11";
const MORE_LINK = "block rounded-lg px-2 py-1.5 text-xs text-violet-700 hover:bg-violet-100 max-sm:min-h-11";
const PERSON_ROW = "flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-violet-100 max-sm:min-h-11";
const CHOICE_BUTTON =
  "max-w-full break-words rounded-lg border border-violet-200 bg-surface px-3 py-1.5 text-left text-violet-800 hover:bg-violet-100 max-sm:min-h-11";
const CHIP = "rounded-full border border-violet-200 bg-surface px-2 py-0.5 text-xs text-slate-700";

// Owned by the React side (verbatim from the templates).
const FAILED = "Хариулт авч чадсангүй. Дахин оролдоно уу.";
const CHOOSE_PERSON = "Аль ажилтан бэ?";
const LEFT = "Гарсан";
const NOT_APPLIED = "Хэрэглэж чадаагүй:";
const FORM_OPEN_NOTE = "Дараахыг формд өөрөө бөглөнө үү:";
const SQL_HAND_OFF_BUTTON = "Хүснэгт болгон нээх →";
const SQL_VERIFY = "Зөв гэж тэмдэглэх";
const SQL_VERIFIED = "Шалгагчид илгээлээ";
const SQL_SALARY = "Цалингийн мэдээлэл";
const SQL_EMPTY = "Олдсонгүй";
const SQL_SHOW_SQL = "SQL харах";
const ALSO_PREFIX = "Эсвэл:";

export function AnswerCard(props: AnswerCardProps) {
  const { card } = props;
  return (
    <div data-assistant-answer role="status" className={ROOT}>
      {body(props, card)}
    </div>
  );
}

function body(props: AnswerCardProps, card: AssistantCard): ReactNode {
  switch (card.kind) {
    case "entry":
      return <EntryBody card={card} onNavigate={props.onNavigate} />;
    case "table":
      return <TableBody {...props} card={card} />;
    case "field":
      return <FieldBody card={card} onNavigate={props.onNavigate} />;
    case "leave":
      return <LeaveBody card={card} onNavigate={props.onNavigate} />;
    case "sql":
      return <SqlBody {...props} card={card} />;
    case "message":
      return <p>{card.headline || FAILED}</p>;
    default:
      // An unknown kind (a server newer than this page) is never a blank card.
      return <p>{FAILED}</p>;
  }
}

type NavProps = { onNavigate?: () => void };

function EntryBody({ card, onNavigate }: { card: AssistantCard } & NavProps) {
  const several = card.people_heading !== "";
  // With several people the server puts «… бусад» first, and only when there are more than were listed.
  const moreLink = several && card.people_more ? card.links[0] : undefined;
  const actionLinks = moreLink ? card.links.slice(1) : card.links;
  const person = several ? undefined : card.people[0];
  return (
    <>
      <p className="font-semibold">{card.headline}</p>
      {card.lead ? <p className="mt-1">{card.lead}</p> : null}
      {card.lines.length > 0 ? (
        <ol className="mt-1 list-decimal pl-5">
          {card.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      ) : null}
      {person?.job ? <p className="mt-1 text-xs text-slate-500">{person.job}</p> : null}
      {card.note ? <p className="mt-2 text-slate-600">{card.note}</p> : null}
      {several ? (
        <PeopleBlock
          heading={card.people_heading}
          people={card.people}
          onNavigate={onNavigate}
          extra={
            moreLink ? (
              <CardLinkView link={moreLink} className={MORE_LINK} onNavigate={onNavigate} />
            ) : null
          }
        />
      ) : null}
      {card.hint ? <p className="mt-3 text-slate-600">{card.hint}</p> : null}
      {actionLinks.length > 0 ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {actionLinks.map((link, i) => (
            <CardLinkView
              key={i}
              link={link}
              className={isAlso(link) ? ALSO_LINK : PRIMARY_LINK}
              onNavigate={onNavigate}
            />
          ))}
        </div>
      ) : null}
    </>
  );
}

function isAlso(link: AssistantCardLink): boolean {
  return link.label.startsWith(ALSO_PREFIX);
}

function TableBody({
  card,
  onFollow,
  followDisabled,
  onNavigate,
}: { card: AssistantCard } & Pick<AnswerCardProps, "onFollow" | "followDisabled"> & NavProps) {
  const asking = card.ask_note !== "" || card.choices.length > 0;
  return (
    <div className="space-y-2">
      {card.headline ? <p className="font-semibold">{card.headline}</p> : null}
      {card.chips.length > 0 ? (
        <ul className="flex flex-wrap gap-1">
          {card.chips.map((chip, i) => (
            <li key={i} className={`max-w-full break-words ${CHIP}`}>
              {chip}
            </li>
          ))}
        </ul>
      ) : null}
      {asking ? (
        <>
          <div className="flex flex-col gap-1">
            {card.choices.map((choice, i) => (
              <button
                key={i}
                type="button"
                disabled={followDisabled}
                className={CHOICE_BUTTON}
                onClick={() => onFollow(choice)}
              >
                {choice.name}
              </button>
            ))}
          </div>
          {card.ask_note ? <p className="text-xs text-slate-500">{card.ask_note}</p> : null}
          {card.ask_more ? <p className="text-xs text-slate-500">{card.ask_more}</p> : null}
        </>
      ) : null}
      {card.not_applied.length > 0 ? <NotApplied lines={card.not_applied} /> : null}
      {card.links.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {card.links.map((link, i) => (
            <CardLinkView key={i} link={link} className={i === 0 ? PRIMARY_LINK : SECONDARY_LINK} onNavigate={onNavigate} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function NotApplied({ lines }: { lines: string[] }) {
  return (
    <div role="note" className="rounded-lg bg-amber-50 p-2 text-amber-800">
      <p className="font-medium">{NOT_APPLIED}</p>
      <ul className="list-disc pl-5">
        {lines.map((line, i) => (
          <li key={i} className="break-words">
            {line}
          </li>
        ))}
      </ul>
    </div>
  );
}

function FieldBody({ card, onNavigate }: { card: AssistantCard } & NavProps) {
  if (card.people_heading !== "") {
    return (
      <PeopleBlock
        heading={card.people_heading}
        people={card.people}
        onNavigate={onNavigate}
        extra={card.more_note ? <p className="px-2 py-1.5 text-xs text-slate-500">{card.more_note}</p> : null}
      />
    );
  }
  // A who question has only its line; a value has its person, the field line and the open link.
  if (card.links.length === 0 && card.people.length === 0) {
    return <p className="font-medium">{card.headline}</p>;
  }
  return <PersonValue card={card} onNavigate={onNavigate} />;
}

function PersonValue({ card, onNavigate }: { card: AssistantCard } & NavProps) {
  const person = card.people[0];
  return (
    <>
      {person ? <PersonLine person={person} /> : null}
      {card.headline ? <p className="mt-2">{card.headline}</p> : null}
      {card.links.length > 0 ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {card.links.map((link, i) => (
            <CardLinkView key={i} link={link} className={PRIMARY_LINK} onNavigate={onNavigate} />
          ))}
        </div>
      ) : null}
    </>
  );
}

function PersonLine({ person }: { person: AssistantPersonOut }) {
  return (
    <>
      <p className="font-semibold">{person.name}</p>
      {person.job ? <p className="text-xs text-slate-500">{person.job}</p> : null}
    </>
  );
}

function LeaveBody({ card, onNavigate }: { card: AssistantCard } & NavProps) {
  if (card.people_heading !== "") {
    return (
      <PeopleBlock
        heading={card.people_heading}
        people={card.people}
        onNavigate={onNavigate}
        extra={card.more_note ? <p className="px-2 py-1.5 text-xs text-slate-500">{card.more_note}</p> : null}
      />
    );
  }
  const person = card.people[0];
  return (
    <>
      {person ? <PersonLine person={person} /> : null}
      {card.lines.length > 0 ? (
        <ul className="mt-2 flex flex-col gap-0.5">
          {card.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      ) : null}
      {card.open_parts.length > 0 ? (
        <>
          <p className="mt-2 text-slate-600">{card.note || FORM_OPEN_NOTE}</p>
          <ul className="mt-1 flex flex-col gap-0.5 text-slate-600">
            {card.open_parts.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </>
      ) : null}
      {card.links.length > 0 ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {card.links.map((link, i) => (
            <CardLinkView key={i} link={link} className={PRIMARY_LINK} onNavigate={onNavigate} />
          ))}
        </div>
      ) : null}
    </>
  );
}

// The people of a pick: a heading and one link row per person (_action_rows.html; _answer.html's person rows).
function PeopleBlock({
  heading,
  people,
  onNavigate,
  extra,
}: {
  heading: string;
  people: AssistantPersonOut[];
  onNavigate?: () => void;
  extra: ReactNode;
}) {
  return (
    <div className="mt-3">
      <p className="font-medium">{heading || CHOOSE_PERSON}</p>
      <div className="mt-1 flex flex-col gap-1">
        {people.map((person, i) => (
          <PersonRow key={i} person={person} onNavigate={onNavigate} />
        ))}
        {extra}
      </div>
    </div>
  );
}

function PersonRow({ person, onNavigate }: { person: AssistantPersonOut; onNavigate?: () => void }) {
  const content = (
    <>
      <span
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
          person.left ? "bg-slate-200 text-slate-600" : "bg-violet-100 text-violet-700"
        }`}
        aria-hidden="true"
      >
        {person.initials}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{person.name}</span>
        {person.job ? <span className="block truncate text-xs text-slate-500">{person.job}</span> : null}
      </span>
      {person.left ? <span className="shrink-0 rounded-full bg-slate-200 px-2 py-0.5 text-xs text-slate-700">{LEFT}</span> : null}
    </>
  );
  if (person.link) {
    return (
      <CardLinkView link={person.link} className={PERSON_ROW} onNavigate={onNavigate}>
        {content}
      </CardLinkView>
    );
  }
  return <div className={PERSON_ROW}>{content}</div>;
}

function SqlBody({
  card,
  onVerify,
  onNavigate,
  followDisabled,
  verified,
}: { card: AssistantCard } & Pick<AnswerCardProps, "onVerify" | "onNavigate" | "followDisabled" | "verified">) {
  const sql = card.sql;
  if (card.workspace_ok) {
    // Hand-off: the panel is too narrow for the table, so the table opens on its own page.
    return (
      <div className="space-y-2">
        <p className="font-semibold">{card.headline}</p>
        {sql?.salary ? <SalaryChip /> : null}
        <SqlLines lines={card.lines} />
        {card.ask_note ? <p className="text-slate-600">{card.ask_note}</p> : null}
        <HandOffButton questionId={card.question_id} onNavigate={onNavigate} />
        {card.note ? <p className="text-xs text-slate-500">{card.note}</p> : null}
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <p className="font-semibold">{card.headline}</p>
      {sql?.salary ? <SalaryChip /> : null}
      <SqlLines lines={card.lines} />
      {sql ? <SqlTable block={sql} /> : null}
      {sql && sql.total > sql.shown ? (
        <p className="text-xs text-slate-500">{`Эхний ${sql.shown} мөрийг харуулав.`}</p>
      ) : null}
      {sql ? (
        <details>
          <summary className="cursor-pointer select-none text-violet-800">{SQL_SHOW_SQL}</summary>
          <pre className="mt-1 whitespace-pre-line break-words bg-slate-50 p-2 font-mono text-xs">{sql.sql}</pre>
        </details>
      ) : null}
      {card.note ? <p className="text-xs text-slate-500">{card.note}</p> : null}
      {card.question_id !== 0 && (verified || card.can_verify) ? (
        <div className="flex flex-wrap items-center gap-2">
          {verified ? (
            <span className="text-xs text-slate-500">{SQL_VERIFIED}</span>
          ) : (
            <button
              type="button"
              disabled={followDisabled}
              className={CHOICE_BUTTON}
              onClick={() => onVerify(card.question_id)}
            >
              {SQL_VERIFY}
            </button>
          )}
        </div>
      ) : null}
    </div>
  );
}

// The hand-off of a saved SQL question to its workspace tab (POST tabs/from-question/{id}; the tab is reused when the viewer
// already has one). Success closes the panel and opens the tab's page. A refusal (the tab limit) shows its line here, in
// an alert. Pending disables the button, and a ref blocks a second click before the re-render, so one click makes one tab.
function HandOffButton({ questionId, onNavigate }: { questionId: number; onNavigate?: () => void }) {
  const openTab = useOpenFromQuestion();
  const go = useTransitionNavigate();
  const [notice, setNotice] = useState<string | null>(null);
  const running = useRef(false);

  async function onClick() {
    if (running.current) return;
    running.current = true;
    setNotice(null);
    try {
      const row = await openTab.mutateAsync(questionId);
      onNavigate?.();
      go(tabAddress(row.id));
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      running.current = false;
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={openTab.isPending}
          className="max-w-full break-words rounded-lg bg-violet-600 px-3 py-1.5 text-left text-white hover:bg-violet-700 disabled:opacity-60 max-sm:min-h-11"
          onClick={() => void onClick()}
        >
          {SQL_HAND_OFF_BUTTON}
        </button>
      </div>
      {notice !== null ? (
        <p role="alert" className="text-red-700">
          {notice}
        </p>
      ) : null}
    </div>
  );
}

function SalaryChip() {
  return (
    <p>
      <span className={CHIP}>{SQL_SALARY}</span>
    </p>
  );
}

function SqlLines({ lines }: { lines: string[] }) {
  if (lines.length === 0) return null;
  return (
    <ul className="list-disc pl-5">
      {lines.map((line, i) => (
        <li key={i} className="break-words">
          {line}
        </li>
      ))}
    </ul>
  );
}

// The table of a SQL answer: numeric columns are right-aligned, the first column has no left padding.
function SqlTable({ block }: { block: NonNullable<AssistantCard["sql"]> }) {
  const columns = block.columns;
  return (
    <div className="max-h-80 overflow-x-auto overflow-y-auto">
      <table className="w-full text-sm">
        <thead>
          <tr>
            {columns.map(([name, numeric], i) => (
              <th key={i} className={cells("py-1 font-normal text-slate-500", numeric ? "pl-6 text-right" : "text-left", i > 0 && "pl-6")}>
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row, r) => (
            <tr key={r} className="border-t border-slate-200">
              {row.map(([text, numeric], c) => (
                <td key={c} className={cells("py-1", c > 0 && "pl-6", numeric && "text-right")}>
                  {text}
                </td>
              ))}
            </tr>
          ))}
          {block.rows.length === 0 ? (
            <tr>
              <td colSpan={Math.max(1, columns.length)} className="py-6 text-center text-slate-500">
                {SQL_EMPTY}
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}

function cells(...parts: (string | false)[]): string {
  return parts.filter(Boolean).join(" ");
}
