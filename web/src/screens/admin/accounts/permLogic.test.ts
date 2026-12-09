import { describe, expect, it } from "vitest";
import {
  cardCount,
  directToSave,
  effectivePermissions,
  matchesSearch,
  toggleCard,
  visibleCards,
  type PermCard,
  type RoleOption,
} from "./permLogic";

const CARDS: PermCard[] = [
  {
    label: "Ажилтан",
    items: [
      { id: 1, label: "Харах", help: "" },
      { id: 2, label: "Засах", help: "" },
    ],
  },
  { label: "Цалин", items: [{ id: 3, label: "Харах", help: "" }] },
  { label: "Тайлан", items: [{ id: 4, label: "Үзэх", help: "" }] },
];

const SIX: PermCard = {
  label: "Бүгд",
  items: [1, 2, 3, 4, 5, 6].map((id) => ({ id, label: `Зөвшөөрөл ${id}`, help: "" })),
};

describe("matchesSearch", () => {
  it("matches the item label case-insensitively in Cyrillic", () => {
    expect(matchesSearch("Цалин харах", "Ажилтан", "ЦАЛ")).toBe(true);
  });

  it("matches everything when the search is empty or only spaces", () => {
    expect(matchesSearch("x", "y", "")).toBe(true);
    expect(matchesSearch("x", "y", "   ")).toBe(true);
  });

  it("returns false when neither the item nor its card label matches", () => {
    expect(matchesSearch("x", "y", "z")).toBe(false);
  });

  it("trims the search text before matching", () => {
    expect(matchesSearch("Харах", "", "  хар ")).toBe(true);
  });

  it("matches on the card label too", () => {
    expect(matchesSearch("Харах", "Ажилтан", "ажил")).toBe(true);
  });
});

describe("visibleCards", () => {
  it("drops cards with no matching item and keeps only the matching items", () => {
    const shown = visibleCards(CARDS, "хар");
    expect(shown.map((card) => card.label)).toEqual(["Ажилтан", "Цалин"]);
    expect(shown[0].items.map((item) => item.id)).toEqual([1]);
    expect(shown[1].items.map((item) => item.id)).toEqual([3]);
  });

  it("keeps all items of a card whose own label matches", () => {
    const shown = visibleCards(CARDS, "ажил");
    expect(shown).toHaveLength(1);
    expect(shown[0].items.map((item) => item.id)).toEqual([1, 2]);
  });

  it("returns every card in full for an empty search", () => {
    expect(visibleCards(CARDS, "")).toEqual(CARDS);
  });

  it("returns no cards when nothing matches", () => {
    expect(visibleCards(CARDS, "zzz")).toEqual([]);
  });
});

describe("cardCount", () => {
  it("counts only the ticked ids that belong to that card", () => {
    expect(cardCount(CARDS[0], new Set([1, 3, 4]))).toEqual({ checked: 1, total: 2 });
  });
});

describe("toggleCard", () => {
  // The search shows 2 of the card's 6 items (ids 1 and 2).
  const SHOWN_TWO: PermCard[] = [{ label: SIX.label, items: SIX.items.slice(0, 2) }];

  it("ticks only the items the search shows and leaves other ticks alone", () => {
    const result = toggleCard(SIX, SHOWN_TWO, new Set([5, 6]), true);
    expect([...result].sort((a, b) => a - b)).toEqual([1, 2, 5, 6]);
  });

  it("clears only the shown items when on is false", () => {
    const result = toggleCard(SIX, SHOWN_TWO, new Set([1, 2, 3]), false);
    expect([...result]).toEqual([3]);
  });

  it("does not change the set it was given", () => {
    const ticked = new Set([5]);
    toggleCard(SIX, SHOWN_TWO, ticked, true);
    expect([...ticked]).toEqual([5]);
  });
});

describe("effectivePermissions", () => {
  const ROLES: RoleOption[] = [
    { id: 1, label: "HR", name: "HR", permission_ids: [1, 2] },
    { id: 2, label: "Бухгалтер", name: "Accountant", permission_ids: [2, 3] },
  ];

  it("merges two roles giving the same permission into one entry with both role names", () => {
    const map = effectivePermissions(ROLES, [1, 2], []);
    expect(map.get(2)).toEqual({ fromRoles: ["HR", "Бухгалтер"], direct: false });
    expect(map.get(1)).toEqual({ fromRoles: ["HR"], direct: false });
    expect(map.get(3)).toEqual({ fromRoles: ["Бухгалтер"], direct: false });
  });

  it("uses only the roles the user is in", () => {
    const map = effectivePermissions(ROLES, [2], []);
    expect(map.has(1)).toBe(false);
    expect(map.get(2)).toEqual({ fromRoles: ["Бухгалтер"], direct: false });
  });

  it("marks direct when a role-given permission is also ticked directly", () => {
    const map = effectivePermissions(ROLES, [1], [2]);
    expect(map.get(2)).toEqual({ fromRoles: ["HR"], direct: true });
  });

  it("gives a directly ticked permission with no role an entry with no role names", () => {
    const map = effectivePermissions(ROLES, [], [9]);
    expect(map.get(9)).toEqual({ fromRoles: [], direct: true });
  });
});

describe("directToSave", () => {
  // Id 1 and 2 come from the HR role (role-only); id 3 is a direct grant.
  const EFFECTIVE = effectivePermissions(
    [{ id: 1, label: "HR", name: "HR", permission_ids: [1, 2] }],
    [1],
    [3],
  );

  it("drops a role-only id, so only the direct grant 3 is written", () => {
    expect(directToSave(EFFECTIVE, new Set([3, 2]))).toEqual([3]);
  });

  it("keeps an id that is direct even when a role also gives it", () => {
    const both = effectivePermissions(
      [{ id: 1, label: "HR", name: "HR", permission_ids: [2] }],
      [1],
      [2],
    );
    expect(directToSave(both, new Set([2]))).toEqual([2]);
  });

  it("keeps an id with no entry in effective (a plain direct grant)", () => {
    expect(directToSave(EFFECTIVE, new Set([9, 3]))).toEqual([3, 9]);
  });

  it("returns an empty list for an empty input", () => {
    expect(directToSave(EFFECTIVE, new Set())).toEqual([]);
    expect(directToSave(new Map(), new Set())).toEqual([]);
  });
});
