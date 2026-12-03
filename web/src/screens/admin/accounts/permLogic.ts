// Pure rules for the permission cards on the user and role forms. No requests and no React here: plain arrays and sets.
import type { PermCardOut, RoleOption } from "../../../api/adminAccounts";

export type PermCard = PermCardOut;
export type { RoleOption };

// The effective permission of one id: the names of the roles that give it (the user's groups only) and whether it is
// also ticked directly.
export type EffectivePerm = { fromRoles: string[]; direct: boolean };

// Case-insensitive match of the trimmed search over an item's label or its card's label. An empty search matches all.
export function matchesSearch(label: string, cardLabel: string, q: string): boolean {
  const needle = q.trim().toLowerCase();
  if (needle === "") return true;
  return label.toLowerCase().includes(needle) || cardLabel.toLowerCase().includes(needle);
}

// The cards that have at least one item the search shows, each with only those items. A card whose own label
// matches shows all its items, because every item is then matched through the card label.
export function visibleCards(cards: PermCard[], q: string): PermCard[] {
  const out: PermCard[] = [];
  for (const card of cards) {
    const items = card.items.filter((item) => matchesSearch(item.label, card.label, q));
    if (items.length > 0) out.push({ label: card.label, items });
  }
  return out;
}

// How many of a card's items are ticked, out of all the card's items (a search does not change the total).
export function cardCount(card: PermCard, ticked: ReadonlySet<number>): { checked: number; total: number } {
  const checked = card.items.filter((item) => ticked.has(item.id)).length;
  return { checked, total: card.items.length };
}

// Select-all (on) or clear (off) for the items of `card` that `shown` displays. Items the search hides keep their tick.
// `shown` is the result of visibleCards, so its cards are matched to `card` by label.
export function toggleCard(
  card: PermCard,
  shown: PermCard[],
  ticked: ReadonlySet<number>,
  on: boolean,
): Set<number> {
  const shownIds = new Set(
    shown.filter((c) => c.label === card.label).flatMap((c) => c.items.map((item) => item.id)),
  );
  const next = new Set(ticked);
  for (const item of card.items) {
    if (!shownIds.has(item.id)) continue;
    if (on) next.add(item.id);
    else next.delete(item.id);
  }
  return next;
}

// Every permission the user has: from the roles of the user's groups (`groupIds` picks which of `roles` apply) and
// from the directly ticked ids. A permission given by two roles is one entry that lists both role names.
export function effectivePermissions(
  roles: RoleOption[],
  groupIds: number[],
  direct: number[],
): Map<number, EffectivePerm> {
  const map = new Map<number, EffectivePerm>();
  const inGroups = new Set(groupIds);
  for (const role of roles) {
    if (!inGroups.has(role.id)) continue;
    for (const id of role.permission_ids) {
      const entry = map.get(id) ?? { fromRoles: [], direct: false };
      entry.fromRoles.push(role.label);
      map.set(id, entry);
    }
  }
  for (const id of direct) {
    const entry = map.get(id) ?? { fromRoles: [], direct: false };
    entry.direct = true;
    map.set(id, entry);
  }
  return map;
}

// The ids to write to the user's direct permissions, sorted. A role-only id (given by a role and not direct in
// `effective`) is dropped, so a role change still takes effect. An id that is direct stays even when a role also
// gives it, and an id with no entry in `effective` (a plain direct grant) stays.
export function directToSave(effective: Map<number, EffectivePerm>, tickedDirect: ReadonlySet<number>): number[] {
  return [...tickedDirect]
    .filter((id) => {
      const entry = effective.get(id);
      return !(entry !== undefined && entry.fromRoles.length > 0 && !entry.direct);
    })
    .sort((a, b) => a - b);
}
