import { describe, expect, it } from "vitest";
import type { StaffImportMapOut } from "../../api/staffImport";
import { applyGuesses, initialState, setColumn, toSavePayload } from "./mapState";

const FIELDS = [
  { key: "family_name", label: "Овог" },
  { key: "given_name", label: "Нэр" },
  { key: "department", label: "Хэлтэс" },
];

function mapWith(columns: StaffImportMapOut["columns"]): StaffImportMapOut {
  return {
    ai_pending: false,
    allow_salary: false,
    choices: { branches: [], countries: [], departments: [], positions: [] },
    columns,
    date_format: "iso",
    date_formats: [{ value: "iso", label: "ЖЖЖЖ-СС-ӨӨ" }],
    defaults: { start: "", department: "", position: "", branch: "", citizenship: "", work_conditions: "" },
    fields: FIELDS,
    filename: "staff.xlsx",
    header_max: 10,
    header_rows: 1,
    ignored: [],
    sheet: "Sheet1",
    sheet_names: ["Sheet1"],
    work_condition_choices: ["Хэвийн", "Хүнд", "Бусад"],
  };
}

const STATE = {
  columns: { "0": "family_name", "1": "" },
  defaults: { start: "", department: "", position: "", branch: "", citizenship: "", work_conditions: "" },
  dateFormat: "iso",
  ai: {},
};

describe("mapState", () => {
  it("initialState takes the columns, the fixed values and the date format, and marks the AI columns", () => {
    const state = initialState(
      mapWith([
        { index: 0, label: "Овог", key: "family_name", ai: false },
        { index: 1, label: "Хэлтэс", key: "department", ai: true },
      ]),
    );
    expect(state.columns).toEqual({ "0": "family_name", "1": "department" });
    expect(state.ai).toEqual({ "1": "department" });
    expect(state.dateFormat).toBe("iso");
    expect(state.defaults.start).toBe("");
  });

  it("applyGuesses fills only empty selects", () => {
    const result = applyGuesses(STATE, { "0": "given_name", "1": "department" }, FIELDS);
    expect(result.state.columns).toEqual({ "0": "family_name", "1": "department" });
    expect(result.state.ai).toEqual({ "1": "department" });
    expect(result.count).toBe(1);
  });

  it("applyGuesses never offers a field already chosen elsewhere", () => {
    const result = applyGuesses(STATE, { "1": "family_name" }, FIELDS);
    expect(result.state.columns["1"]).toBe("");
    expect(result.state.ai).toEqual({});
    expect(result.count).toBe(0);
  });

  it("applyGuesses ignores a key that is not in the field list", () => {
    const result = applyGuesses(STATE, { "1": "salary" }, FIELDS);
    expect(result.state.columns["1"]).toBe("");
    expect(result.count).toBe(0);
  });

  it("changing an AI-filled select removes its badge", () => {
    const filled = applyGuesses(STATE, { "1": "given_name" }, FIELDS).state;
    expect(filled.ai["1"]).toBe("given_name");
    const changed = setColumn(filled, 1, "department");
    expect(changed.columns["1"]).toBe("department");
    expect(changed.ai["1"]).toBeUndefined();
  });

  it("toSavePayload leaves blank columns out and sends the start date as typed ISO", () => {
    const state = { ...STATE, defaults: { ...STATE.defaults, start: "2026-11-30" } };
    const payload = toSavePayload(state);
    expect(payload.columns).toEqual({ "0": "family_name" });
    expect(payload.defaults.start).toBe("2026-11-30");
    expect(payload.date_format).toBe("iso");
    expect(payload.ai).toEqual({});
  });
});
