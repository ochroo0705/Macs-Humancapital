import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { useDeleteReference, useReferenceList, type RefRowOut } from "../../../api/adminReference";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { confirmLeave, useUnsavedFlag } from "../../../lib/unsaved";
import { Forbidden, NotFound } from "../../../routes/ErrorPage";
import { confirm } from "../../../widgets/confirm";
import { Select } from "../../../widgets/Select";
import { SAVE_FAILED_TEXT } from "../../employee/PageForm";
import { ReferenceRowForm } from "./ReferenceRowForm";

// The department and position lists (docs/UI_RULES.md §4f-6): one component, two kinds, at /admin-app/departments/ and
// /admin-app/positions/. The search and the active filter live in the address. One row is edited at a time; an add
// opens its form at the top of the list. A delete asks first, and a refusal (the entry is still used) stays under the row.

export type ReferenceKind = "departments" | "positions";

const TITLES: Record<ReferenceKind, string> = { departments: "Хэлтсүүд", positions: "Албан тушаалууд" };
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const BACK_TEXT = "← Админ хэсэг";
const ADD_BUTTON = "Нэмэх";
const EDIT_BUTTON = "Засах";
const DELETE_BUTTON = "Устгах";
const DELETE_CONFIRM = "Устгах уу?";
const INACTIVE_TEXT = "Идэвхгүй";
const ACTIVE_TEXT = "Идэвхтэй";
const EMPTY = "Бичлэг олдсонгүй.";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const BUTTON_CLASS =
  "inline-flex min-h-11 items-center rounded-lg bg-violet-600 px-4 py-2 text-sm text-white hover:bg-violet-700";
const ROW_BUTTON_CLASS =
  "min-h-11 rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50";
const DELETE_CLASS = "min-h-11 rounded px-3 py-2 text-sm text-red-600 hover:bg-red-50";
const BADGE_CLASS = "ml-2 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600";
const FILTER_BOX = "min-h-11 min-w-[10rem] rounded-lg border border-slate-300 px-3 py-2 pr-9 text-sm";
const SEARCH_BOX = "min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm sm:w-64";

const ACTIVE_OPTIONS = [
  { value: "", label: "Бүгд" },
  { value: "1", label: ACTIVE_TEXT },
  { value: "0", label: INACTIVE_TEXT },
];

// What is being edited: a new entry ("add"), an existing entry by pk, or nothing.
type EditTarget = "add" | number | null;

export function ReferenceListPage({ kind }: { kind: ReferenceKind }) {
  const [search, setSearch] = useSearchParams();
  const q = search.get("q") ?? "";
  const active = search.get("active") ?? "";
  const query = useReferenceList(kind, q, active);
  const remove = useDeleteReference();
  const view = query.data;
  const heading = TITLES[kind];

  const [editing, setEditing] = useState<EditTarget>(null);
  const [dirty, setDirty] = useState(false);
  const [refusal, setRefusal] = useState<{ pk: number; message: string } | null>(null);
  useUnsavedFlag(`reference:${kind}`, editing !== null && dirty);

  // The page's title, as the other pages set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = heading + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [heading]);

  // A user without the right is refused on the first request, and a missing list is not found (as ChecklistListPage).
  if (query.isError && view === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  // A search or filter change goes into the address; an empty value removes the parameter.
  const setParam = (name: "q" | "active", value: string) => {
    setSearch(
      (previous) => {
        const next = new URLSearchParams(previous);
        if (value === "") next.delete(name);
        else next.set(name, value);
        return next;
      },
      { replace: true },
    );
  };

  // Opens one form at a time. Leaving a changed form asks first; a no keeps it open with the typed text.
  const startEdit = async (target: EditTarget) => {
    if (target === editing) return;
    if (editing !== null && dirty && !(await confirmLeave())) return;
    setRefusal(null);
    setDirty(false);
    setEditing(target);
  };

  const finishEdit = () => {
    setEditing(null);
    setDirty(false);
    setRefusal(null);
  };

  // «Устгах» asks first. A refusal (the entry is still used) keeps the row and shows the message under it.
  const removeRow = async (row: RefRowOut) => {
    if (!(await confirm(DELETE_CONFIRM))) return;
    setRefusal(null);
    try {
      const result = await remove.mutateAsync({ kind, pk: row.id });
      if (!result.ok) {
        setRefusal({ pk: row.id, message: result.form_errors.join(" ") || SAVE_FAILED_TEXT });
      }
    } catch (error) {
      const messages = (error as Partial<ApiFailure>).formErrors ?? [];
      setRefusal({ pk: row.id, message: messages.length > 0 ? messages.join(" ") : SAVE_FAILED_TEXT });
    }
  };

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <AppLink to="/admin-app/" className="text-sm text-violet-700 hover:underline">
          {BACK_TEXT}
        </AppLink>
        <h1 className="mr-auto text-xl font-semibold">{heading}</h1>
        {view?.can_add ? (
          <button type="button" onClick={() => void startEdit("add")} className={BUTTON_CLASS}>
            {ADD_BUTTON}
          </button>
        ) : null}
      </div>

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <input
          type="search"
          name="q"
          value={q}
          onChange={(event) => setParam("q", event.target.value)}
          placeholder="Хайх"
          aria-label="Хайх"
          autoComplete="off"
          className={SEARCH_BOX}
        />
        <div>
          <label htmlFor="filter-active" className="block text-xs text-slate-500">
            Төлөв
          </label>
          <div className="mt-1">
            <Select
              id="filter-active"
              name="active"
              value={active}
              onChange={(value) => setParam("active", value)}
              options={ACTIVE_OPTIONS}
              ariaLabel="Төлөв"
              search={false}
              className={FILTER_BOX}
            />
          </div>
        </div>
      </div>

      {query.isError ? (
        <p role="alert" className="mt-4 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}

      {view !== undefined && (
        <div className="mt-4 rounded-xl border border-slate-200 bg-surface">
          {editing === "add" ? (
            <div className="border-b border-slate-100 p-4">
              <ReferenceRowForm
                key="add"
                kind={kind}
                pk={null}
                initialName=""
                initialActive={true}
                onSaved={finishEdit}
                onCancel={finishEdit}
                onDirtyChange={setDirty}
              />
            </div>
          ) : null}
          <ul>
            {view.rows.map((row) => (
              <li key={row.id} className="border-t border-slate-100 px-4 py-3 first:border-t-0">
                {editing === row.id ? (
                  <ReferenceRowForm
                    key={`edit-${row.id}`}
                    kind={kind}
                    pk={row.id}
                    initialName={row.name}
                    initialActive={row.active}
                    onSaved={finishEdit}
                    onCancel={finishEdit}
                    onDirtyChange={setDirty}
                  />
                ) : (
                  <ReferenceRow
                    row={row}
                    canChange={view.can_change}
                    canDelete={view.can_delete}
                    refusal={refusal !== null && refusal.pk === row.id ? refusal.message : null}
                    onEdit={() => void startEdit(row.id)}
                    onDelete={() => void removeRow(row)}
                  />
                )}
              </li>
            ))}
            {view.rows.length === 0 ? <li className="py-6 text-center text-slate-500">{EMPTY}</li> : null}
          </ul>
        </div>
      )}
    </>
  );
}

// One entry as a row: the name, the inactive badge, and the buttons the server allows. Delete is not offered on an entry
// that another table uses (`used`), or when the user may not delete.
function ReferenceRow({
  row,
  canChange,
  canDelete,
  refusal,
  onEdit,
  onDelete,
}: {
  row: RefRowOut;
  canChange: boolean;
  canDelete: boolean;
  refusal: string | null;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const showDelete = canDelete && !row.used;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="mr-auto min-w-0 break-words">
        <span>{row.name}</span>
        {row.active ? null : <span className={BADGE_CLASS}>{INACTIVE_TEXT}</span>}
      </div>
      {canChange ? (
        <button type="button" onClick={onEdit} className={ROW_BUTTON_CLASS}>
          {EDIT_BUTTON}
        </button>
      ) : null}
      {showDelete ? (
        <button type="button" onClick={onDelete} className={DELETE_CLASS}>
          {DELETE_BUTTON}
        </button>
      ) : null}
      {refusal !== null ? (
        <p role="alert" className="w-full text-sm text-red-600">
          {refusal}
        </p>
      ) : null}
    </div>
  );
}
