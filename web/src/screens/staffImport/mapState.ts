import type { StaffImportMapIn, StaffImportMapOut } from "../../api/staffImport";

// The column map as the user has it on screen (port of the form state of import_map.html and import_map.js).
// columns: {column index as str: field key, or "" for none}. ai: {column index as str: key} for the columns the AI
// filled and the user has not changed since; the AI badge shows exactly for those.
export type MapState = {
  columns: Record<string, string>;
  defaults: Record<string, string>;
  dateFormat: string;
  ai: Record<string, string>;
};

export function initialState(map: StaffImportMapOut): MapState {
  const columns: Record<string, string> = {};
  const ai: Record<string, string> = {};
  for (const column of map.columns) {
    columns[String(column.index)] = column.key;
    if (column.ai && column.key !== "") ai[String(column.index)] = column.key;
  }
  return { columns, defaults: { ...map.defaults }, dateFormat: map.date_format, ai };
}

// A select changed by the user: the new key, and the AI badge of that column goes (import_map.js removes it on change).
export function setColumn(state: MapState, index: number, key: string): MapState {
  const id = String(index);
  const { [id]: _removed, ...ai } = state.ai;
  return { ...state, columns: { ...state.columns, [id]: key }, ai };
}

// Fills the guesses into the columns that are still empty. A key is skipped when it is not a field of the form or when
// another column already has it, so a field is never offered twice. Guesses are applied in column order, each one seeing
// the ones before it.
export function applyGuesses(
  state: MapState,
  guesses: Record<string, string>,
  fields: readonly { key: string }[],
): { state: MapState; count: number } {
  const known = new Set(fields.map((field) => field.key));
  let next = state;
  let count = 0;
  const indexes = Object.keys(guesses).sort((a, b) => Number(a) - Number(b));
  for (const index of indexes) {
    const key = guesses[index];
    if (!(index in next.columns) || next.columns[index] !== "") continue;
    if (!known.has(key)) continue;
    if (Object.values(next.columns).includes(key)) continue;
    next = {
      ...next,
      columns: { ...next.columns, [index]: key },
      ai: { ...next.ai, [index]: key },
    };
    count += 1;
  }
  return { state: next, count };
}

// The body of POST .../map: blank columns are left out, the fixed values go as typed (the start date is ISO), and the AI
// map carries only the badges still showing.
export function toSavePayload(state: MapState): StaffImportMapIn {
  const columns: Record<string, string> = {};
  for (const [index, key] of Object.entries(state.columns)) {
    if (key !== "") columns[index] = key;
  }
  const ai: Record<string, string> = {};
  for (const [index, key] of Object.entries(state.ai)) {
    if (state.columns[index] === key) ai[index] = key;
  }
  return { columns, defaults: { ...state.defaults }, date_format: state.dateFormat, ai };
}
