import { useId, useState, type ReactNode } from "react";
import type { PermCardOut } from "../../../api/adminAccounts";
import { Checkbox } from "../../../widgets/Checkbox";
import { useDebouncedField } from "../../logs/useDebouncedField";
import { cardCount, matchesSearch, toggleCard, visibleCards } from "./permLogic";

// The permission picker of the admin user and role forms (docs/UI_RULES.md, «Admin permission picker»). The parent
// owns the ticked ids; this widget only draws them and reports the next set, sorted. A search narrows what is shown,
// never what is ticked. Ids in `locked` are given by a role: they show ticked and disabled and cannot be changed here.

export interface PermissionPickerProps {
  cards: PermCardOut[];
  ticked: number[];
  onChange: (next: number[]) => void;
  // Permission id -> the labels of the roles that give it. Those boxes are display-only.
  locked?: Map<number, string[]>;
  disabled?: boolean;
}

const SEARCH_DELAY_MS = 150;
const CARD_CLASS = "rounded-xl border border-slate-200 bg-surface p-4";
const BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 bg-surface px-3 text-sm text-slate-800 hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-violet-600 disabled:cursor-not-allowed disabled:text-slate-400";

export function PermissionPicker({
  cards,
  ticked,
  onChange,
  locked,
  disabled = false,
}: PermissionPickerProps): ReactNode {
  const searchId = useId();
  // The search that is applied. The box shows what was typed; the list follows the debounced value only.
  const [committed, setCommitted] = useState("");
  const [typed, setTyped, flush] = useDebouncedField(
    committed,
    (next) => setCommitted(next),
    SEARCH_DELAY_MS,
  );

  const tickedSet = new Set(ticked);
  const lockedIds = new Set(locked?.keys() ?? []);
  // A locked id shows ticked, so it counts as ticked in the counters and in the select-all state.
  const shownAsTicked = new Set([...tickedSet, ...lockedIds]);
  const shown = visibleCards(cards, committed);
  const shownCount = shown.reduce((sum, card) => sum + card.items.length, 0);

  function emit(next: Set<number>) {
    onChange([...next].sort((a, b) => a - b));
  }

  function setItem(id: number, on: boolean) {
    if (disabled || lockedIds.has(id)) return;
    const next = new Set(tickedSet);
    if (on) next.add(id);
    else next.delete(id);
    emit(next);
  }

  function setCard(card: PermCardOut, on: boolean) {
    if (disabled) return;
    const next = toggleCard(card, shown, tickedSet, on);
    // A locked id is never changed by a card button; it keeps whatever `ticked` already holds for it.
    for (const id of lockedIds) {
      if (tickedSet.has(id)) next.add(id);
      else next.delete(id);
    }
    emit(next);
  }

  return (
    <div className="space-y-4">
      <div>
        <label htmlFor={searchId} className="block text-sm font-medium text-slate-700">
          Эрх хайх
        </label>
        <input
          id={searchId}
          type="search"
          value={typed}
          disabled={disabled}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") flush();
          }}
          className="mt-1 min-h-11 w-full max-w-md rounded-lg border border-slate-300 bg-surface px-3 text-sm text-slate-800 focus-visible:ring-2 focus-visible:ring-violet-600"
        />
      </div>

      <p role="status" aria-live="polite" className="text-sm text-slate-500">
        {shownCount > 0 ? `Харуулж буй эрх: ${shownCount}` : null}
      </p>

      {shown.length === 0 ? (
        <p className="text-sm text-slate-500">Эрх олдсонгүй.</p>
      ) : (
        shown.map((shownCard) => {
          // The card as it is (all items) for its counter and select-all; `shownCard` only carries the shown items.
          const card = cards.find((c) => c.label === shownCard.label) ?? shownCard;
          const count = cardCount(card, shownAsTicked);
          const allShownTicked = shownCard.items.every((item) => shownAsTicked.has(item.id));
          // A card whose shown items are all role-given has nothing a card button can change: no dead click.
          const allShownLocked = shownCard.items.every((item) => lockedIds.has(item.id));
          return (
            <section key={card.label} className={CARD_CLASS}>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900 break-words">
                  {card.label} <span className="font-normal text-slate-500">{`${count.checked}/${count.total}`}</span>
                </h3>
                <button
                  type="button"
                  disabled={disabled || allShownLocked}
                  aria-label={`${allShownTicked ? "Бүгдийг арилгах" : "Бүгдийг сонгох"} — ${card.label}`}
                  onClick={() => setCard(card, !allShownTicked)}
                  className={BUTTON_CLASS}
                >
                  {allShownTicked ? "Бүгдийг арилгах" : "Бүгдийг сонгох"}
                </button>
              </div>
              <ul className="space-y-1">
                {shownCard.items.map((item) => {
                  const roles = locked?.get(item.id);
                  const isLocked = roles !== undefined;
                  const direct = tickedSet.has(item.id);
                  const row = (
                    <Checkbox
                      checked={isLocked || direct}
                      disabled={disabled || isLocked}
                      onChange={(on) => setItem(item.id, on)}
                      label={
                        <>
                          {item.label}
                          {item.help ? (
                            <span className="block text-xs font-normal text-slate-500">{item.help}</span>
                          ) : null}
                          {isLocked && direct ? (
                            <span className="ml-2 rounded bg-violet-100 px-1.5 text-xs text-violet-700">+ шууд</span>
                          ) : null}
                        </>
                      }
                    />
                  );
                  return (
                    <li key={item.id} className="min-w-0">
                      {isLocked ? <div title={`${roles.join(", ")} бүлгээс`}>{row}</div> : row}
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })
      )}
    </div>
  );
}
