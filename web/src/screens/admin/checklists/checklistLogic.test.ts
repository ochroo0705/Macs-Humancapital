import { describe, expect, it } from "vitest";
import type { TemplateFormOut } from "../../../api/adminChecklists";
import {
  blankTask,
  clientErrors,
  draftsOf,
  dropForeignReasons,
  firstErrorTarget,
  moveTask,
  removeTask,
  valuesOf,
  visibleReasons,
  type ChecklistDraft,
  type TaskDraft,
} from "./checklistLogic";

// Two kinds, each with its own reasons: "1" belongs to onboarding, "5" to offboarding.
const FORM: TemplateFormOut = {
  active: true,
  can_change: true,
  can_delete: true,
  id: 3,
  is_default: true,
  kind: "onboarding",
  kinds: [
    { value: "onboarding", label: "Ажилд орох" },
    { value: "offboarding", label: "Ажлаас гарах" },
  ],
  name: "Үндсэн",
  owner_choices: [{ value: "manager", label: "Удирдлага" }],
  reason_choices: {
    onboarding: [{ value: "1", label: "Шинэ ажилтан" }],
    offboarding: [{ value: "5", label: "Ажлаас гарсан" }],
  },
  reasons: ["1"],
  tasks: [
    { id: 9, due_offset_days: -2, owner: "manager", required: true, title: "Карт олгох" },
    { id: 10, due_offset_days: 0, owner: "group:4", required: false, title: "Сургалт" },
  ],
};

function task(key: string, title = key): TaskDraft {
  return { key, id: null, title, owner: "manager", due_offset_days: "0", required: true };
}

function state(overrides: Partial<ChecklistDraft> = {}): ChecklistDraft {
  return {
    kind: "onboarding",
    name: "Үндсэн",
    is_default: false,
    active: true,
    reasons: ["1"],
    tasks: [],
    ...overrides,
  };
}

describe("checklist draft helpers", () => {
  it("blankTask gives an empty row with the brief's defaults and a unique key", () => {
    const first = blankTask();
    const second = blankTask();
    expect(first).toMatchObject({ id: null, title: "", owner: "", due_offset_days: "0", required: true });
    expect(typeof first.key).toBe("string");
    expect(first.key).not.toBe(second.key);
  });

  it("draftsOf turns each saved task into a draft with its id and the offset as text, and a unique key", () => {
    const drafts = draftsOf(FORM);
    expect(drafts.map((row) => row.id)).toEqual([9, 10]);
    expect(drafts[0]).toMatchObject({ title: "Карт олгох", owner: "manager", due_offset_days: "-2", required: true });
    expect(drafts[1].owner).toBe("group:4");
    expect(new Set(drafts.map((row) => row.key)).size).toBe(2);
  });

  it("moveTask moves a row up and down and keeps the others' order", () => {
    const rows = [task("a"), task("b"), task("c")];
    expect(moveTask(rows, 1, 0).map((row) => row.key)).toEqual(["b", "a", "c"]);
    expect(moveTask(rows, 0, 2).map((row) => row.key)).toEqual(["b", "c", "a"]);
  });

  it("moveTask clamps the target at both ends and never mutates the input", () => {
    const rows = [task("a"), task("b"), task("c")];
    expect(moveTask(rows, 0, -1).map((row) => row.key)).toEqual(["a", "b", "c"]);
    expect(moveTask(rows, 2, 3).map((row) => row.key)).toEqual(["a", "b", "c"]);
    expect(rows.map((row) => row.key)).toEqual(["a", "b", "c"]);
  });

  it("removeTask drops the row at the index and keeps the other rows' keys", () => {
    const rows = [task("a"), task("b"), task("c")];
    const kept = removeTask(rows, 1);
    expect(kept.map((row) => row.key)).toEqual(["a", "c"]);
    expect(kept[1]).toBe(rows[2]);
    expect(rows).toHaveLength(3);
  });
});

describe("checklist reasons of the chosen kind", () => {
  it("visibleReasons gives only the chosen kind's choices as [value, label] pairs", () => {
    expect(visibleReasons(FORM, "onboarding")).toEqual([["1", "Шинэ ажилтан"]]);
    expect(visibleReasons(FORM, "offboarding")).toEqual([["5", "Ажлаас гарсан"]]);
    expect(visibleReasons(FORM, "unknown")).toEqual([]);
  });

  it("dropForeignReasons keeps only the values the new kind offers", () => {
    expect(dropForeignReasons(["1", "5"], "offboarding", FORM)).toEqual(["5"]);
    expect(dropForeignReasons(["1", "5"], "onboarding", FORM)).toEqual(["1"]);
    expect(dropForeignReasons(["5"], "onboarding", FORM)).toEqual([]);
  });
});

describe("checklist save values", () => {
  it("valuesOf sends the rows in screen order with their ids and the offset as a number", () => {
    const rows = [
      { key: "x", id: 10, title: "Сургалт", owner: "group:4", due_offset_days: "3", required: false },
      { key: "y", id: null, title: "Карт", owner: "manager", due_offset_days: "-2", required: true },
    ];
    const values = valuesOf(state({ tasks: rows }));
    expect(values.tasks).toEqual([
      { id: 10, title: "Сургалт", owner: "group:4", due_offset_days: 3, required: false },
      { id: null, title: "Карт", owner: "manager", due_offset_days: -2, required: true },
    ]);
    expect(typeof values.tasks[0].due_offset_days).toBe("number");
  });

  it("valuesOf carries the header fields and the reasons unchanged", () => {
    const values = valuesOf(state({ kind: "offboarding", name: "Гарах", is_default: true, active: false, reasons: ["5"] }));
    expect(values).toEqual({
      kind: "offboarding",
      name: "Гарах",
      is_default: true,
      active: false,
      reasons: ["5"],
      tasks: [],
    });
  });
});

describe("firstErrorTarget", () => {
  it("returns null when there are no errors", () => {
    expect(firstErrorTarget({})).toBeNull();
  });

  it("returns the first field error in the fixed order kind, name, is_default, active, reasons", () => {
    expect(firstErrorTarget({ name: ["x"], kind: ["y"] })).toBe("kind");
    expect(firstErrorTarget({ active: ["x"], is_default: ["y"] })).toBe("is_default");
    expect(firstErrorTarget({ reasons: ["x"], active: ["y"] })).toBe("active");
  });

  it("puts field errors before task rows, even when the task row comes first on the page", () => {
    expect(firstErrorTarget({ "tasks.0.title": ["x"], reasons: ["y"] })).toBe("reasons");
  });

  it("returns the earliest task row by index as task-<i>, for a field or a row-level error", () => {
    expect(firstErrorTarget({ "tasks.2.owner": ["x"], "tasks.1.title": ["y"] })).toBe("task-1");
    expect(firstErrorTarget({ "tasks.3": ["x"] })).toBe("task-3");
  });

  it("returns any other field name as itself when nothing earlier is set", () => {
    expect(firstErrorTarget({ zzz: ["x"] })).toBe("zzz");
  });

  it("maps a bare tasks key to the first task row", () => {
    expect(firstErrorTarget({ tasks: ["x"] })).toBe("task-0");
    expect(firstErrorTarget({ tasks: ["x"], "tasks.2.owner": ["y"] })).toBe("task-0");
  });
});

describe("clientErrors and the offset guard", () => {
  function row(title: string, offset: string): TaskDraft {
    return { key: title, id: null, title, owner: "manager", due_offset_days: offset, required: true };
  }

  it("accepts whole numbers, negative allowed and surrounding spaces ignored", () => {
    expect(clientErrors([row("a", "0"), row("b", "-3"), row("c", " 7 ")])).toEqual({});
  });

  it("flags only the row whose offset is not a whole number (empty, letters, decimal, NaN)", () => {
    for (const bad of ["", "abc", "1.5", "NaN"]) {
      expect(clientErrors([row("a", "0"), row("b", bad), row("c", "2")])).toEqual({
        "tasks.1.due_offset_days": ["Хугацаа бүхэл тоо байх ёстой."],
      });
    }
  });

  it("flags a blank title on its row", () => {
    expect(clientErrors([row("a", "0"), row("   ", "0")])).toEqual({
      "tasks.1.title": ["Даалгаврын нэр хоосон байж болохгүй."],
    });
  });

  it("feeds firstErrorTarget: the first bad row is the scroll target", () => {
    expect(firstErrorTarget(clientErrors([row("a", "0"), row("b", "x"), row("", "y")]))).toBe("task-1");
  });

  it("valuesOf never emits NaN, even for a bad offset the page did not stop", () => {
    const values = valuesOf(state({ tasks: [{ ...row("a", "abc"), key: "k" }] }));
    expect(values.tasks[0].due_offset_days).toBe(0);
    expect(Number.isNaN(values.tasks[0].due_offset_days)).toBe(false);
  });
});
