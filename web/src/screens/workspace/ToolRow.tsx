import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { downloadExcel, WorkspaceWriteError, type WorkspacePaneOut } from "../../api/assistantWorkspace";
import { Select } from "../../widgets/Select";
import { ToolIcon } from "../reports/ToolIcon";
import { cleared, searchOf, withColumns, withFilter, withGroup, type PaneSpec } from "./address";

// The tool row of the table pane: port of the tools in app/assistant/templates/assistant/_ws_table.html (UI_RULES 4b,
// 4d). Four captioned groups: «Шүүлтүүр» (the filter form), «Тохируулах» (the column picker), «Бүлэглэх» (the group form)
// and «Гаргах» (the Excel button and the print link), then the reset icon «Эхнээс» while the spec has any tool. Every
// control sends the new spec to onSearch; the page pushes it to the address. «Тайланд хадгалах», the chart toggle and
// the selection bar are not drawn here.

type Column = WorkspacePaneOut["column_options"][number];

// The operators in the order of ws_text.OP_LABELS (the Django template's order).
export const OP_CHOICES: { op: string; label: string }[] = [
  { op: "contains", label: "агуулсан" },
  { op: "eq", label: "тэнцүү" },
  { op: "gt", label: "их" },
  { op: "lt", label: "бага" },
  { op: "empty", label: "хоосон" },
  { op: "notempty", label: "хоосон биш" },
];

const SELECT_CLASS = "rounded-lg border border-slate-300 bg-surface py-2 pl-3 pr-8 text-sm text-slate-800";
const GROUP_SELECT_CLASS = "rounded-l-lg border-0 bg-transparent py-2 pl-3 pr-8 text-sm text-slate-800";
const INPUT_CLASS = "rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-800";
const BUTTON_CLASS =
  "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-2 hover:bg-slate-50";
const CAPTION_CLASS = "text-xs text-slate-500";
const RESET_TITLE = "Бүгдийг арилгах: шүүлтүүр, эрэмбэ, багана, бүлэглэлт";
const FAILED_MSG = "Татаж чадсангүй. Дахин оролдоно уу.";

export type ToolRowProps = {
  spec: PaneSpec;
  columns: Column[];
  // "ws" for a workspace tab, "saved" for a saved table: the output routes and the print route follow it.
  kind: "ws" | "saved";
  // The tab's or saved table's id.
  pk: number;
  onSearch: (spec: PaneSpec) => void;
  // The «Тайланд хадгалах» disclosure (SaveForm), drawn after the export links. Only a workspace tab has one.
  save?: ReactNode;
};

// The filter form: a column (the «—» entry does nothing), an operator, a value (200 characters at most) and «Шүүх».
function FilterForm({ spec, columns, onSearch }: Pick<ToolRowProps, "spec" | "columns" | "onSearch">) {
  const id = useId();
  const [column, setColumn] = useState("");
  const [op, setOp] = useState("contains");
  const [value, setValue] = useState("");

  function apply(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (column === "") return;
    onSearch(withFilter(spec, { column, op, value }));
    setColumn("");
    setOp("contains");
    setValue("");
  }

  return (
    <div className="flex flex-col gap-1">
      <form onSubmit={apply} className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col">
          <label htmlFor={`${id}-col`} className="text-xs text-slate-500">
            Шүүлтүүр: багана
          </label>
          <Select
            id={`${id}-col`}
            name="fcol"
            value={column}
            search={false}
            className={SELECT_CLASS}
            options={[{ value: "", label: "—" }, ...columns.map((c) => ({ value: c.name, label: c.label }))]}
            onChange={setColumn}
          />
        </div>
        <div className="flex flex-col">
          <label htmlFor={`${id}-op`} className="text-xs text-slate-500">
            Нөхцөл
          </label>
          <Select
            id={`${id}-op`}
            name="fop"
            value={op}
            search={false}
            className={SELECT_CLASS}
            options={OP_CHOICES.map((c) => ({ value: c.op, label: c.label }))}
            onChange={setOp}
          />
        </div>
        <div className="flex flex-col">
          <label htmlFor={`${id}-val`} className="text-xs text-slate-500">
            Утга
          </label>
          <input
            id={`${id}-val`}
            type="text"
            name="fval"
            maxLength={200}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            className={INPUT_CLASS}
          />
        </div>
        <button type="submit" className={BUTTON_CLASS}>
          <ToolIcon kind="filter" />
          Шүүх
        </button>
      </form>
      <span className={CAPTION_CLASS}>Шүүлтүүр</span>
    </div>
  );
}

// The column picker: a checkbox per usable column, checked when the spec has no columns or lists it. «Хадгалах» sends
// the checked names in the table's order; none checked means the default columns, as in Django.
function ColumnPicker({ spec, columns, onSearch }: Pick<ToolRowProps, "spec" | "columns" | "onSearch">) {
  const shownBy = (name: string) => spec.columns.length === 0 || spec.columns.includes(name);

  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const picked = new FormData(e.currentTarget).getAll("cols").map(String);
    // The menu closes after «Хадгалах», as the page reload does in Django.
    e.currentTarget.closest("details")?.removeAttribute("open");
    onSearch(withColumns(spec, columns.map((c) => c.name).filter((name) => picked.includes(name))));
  }

  return (
    <div className="flex flex-col gap-1">
      <details className="relative">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm hover:bg-slate-50 [&::-webkit-details-marker]:hidden">
          <ToolIcon kind="columns" />
          Багана сонгох
        </summary>
        {/* Keyed on the spec's columns: the boxes take the new state after each save. */}
        <form
          key={spec.columns.join("\u0000")}
          onSubmit={save}
          className="absolute left-0 top-full z-40 mt-1 grid max-h-80 w-64 gap-1 overflow-y-auto rounded-lg border border-slate-200 bg-surface p-3 shadow-lg"
        >
          {columns.map((c) => (
            <label key={c.name} className="flex items-center gap-2">
              <input type="checkbox" name="cols" value={c.name} defaultChecked={shownBy(c.name)} /> {c.label}
            </label>
          ))}
          <button
            type="submit"
            className="mt-1 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-1.5 hover:bg-slate-50"
          >
            <ToolIcon kind="save" />
            Хадгалах
          </button>
        </form>
      </details>
      <span className={CAPTION_CLASS}>Тохируулах</span>
    </div>
  );
}

// The group form: «Бүлэглэхгүй» (no grouping) or one column, set with «Бүлэглэх». Keyed on the spec's group so a new
// address shows its own group.
function GroupForm({ spec, columns, onSearch }: Pick<ToolRowProps, "spec" | "columns" | "onSearch">) {
  const [group, setGroup] = useState(spec.group);

  function apply(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    onSearch(withGroup(spec, group));
  }

  return (
    <div className="flex flex-col gap-1">
      <form onSubmit={apply} className="inline-flex divide-x divide-slate-300 rounded-lg border border-slate-300 bg-surface text-sm">
        <Select
          name="group"
          ariaLabel="Бүлэглэх багана"
          value={group}
          search={false}
          className={GROUP_SELECT_CLASS}
          options={[{ value: "", label: "Бүлэглэхгүй" }, ...columns.map((c) => ({ value: c.name, label: c.label }))]}
          onChange={setGroup}
        />
        <button type="submit" className="inline-flex items-center gap-1.5 rounded-r-lg px-3 py-2 hover:bg-slate-50">
          <ToolIcon kind="format" />
          Бүлэглэх
        </button>
      </form>
      <span className={CAPTION_CLASS}>Бүлэглэх</span>
    </div>
  );
}

// The export group: the same spec, all its rows (the page is 0). Excel downloads the file; a refusal (or a failed
// download) shows its line in the note beside the group, cleared by the next click. Print opens the React print page in
// a new tab.
// The group is keyed on the query by ToolRow, so a changed spec starts with no note and no pending download.
function ExportLinks({ kind, pk, query }: { kind: "ws" | "saved"; pk: number; query: string }) {
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A ref as well as the state: a second click in the same tick sees the first one's flag.
  const pending = useRef(false);

  async function excel() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setNote(null);
    try {
      await downloadExcel(kind, pk, query);
    } catch (error) {
      setNote(error instanceof WorkspaceWriteError && error.text ? error.text : FAILED_MSG);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="inline-flex divide-x divide-slate-300 rounded-lg border border-slate-300 bg-surface text-sm">
        <button
          type="button"
          onClick={() => void excel()}
          disabled={busy}
          aria-busy={busy}
          className="inline-flex items-center gap-1.5 rounded-l-lg px-3 py-2 hover:bg-slate-50 disabled:cursor-wait disabled:opacity-60"
        >
          <ToolIcon kind="excel" />
          Excel
        </button>
        <a
          href={`/assistant/${kind === "ws" ? "workspace" : "saved"}/${pk}/print/?${query}`}
          target="_blank"
          rel="noopener"
          className="inline-flex items-center gap-1.5 rounded-r-lg px-3 py-2 hover:bg-slate-50"
        >
          <ToolIcon kind="print" />
          Хэвлэх
        </a>
      </div>
      {/* The live region stays in the DOM; with no note it is out of flow (sr-only), so it adds no flex gap. */}
      <p aria-live="polite" className={note ? "max-w-xs text-xs text-red-700" : "sr-only"}>
        {note}
      </p>
      <span className={CAPTION_CLASS}>Гаргах</span>
    </div>
  );
}

export function ToolRow({ spec, columns, kind, pk, onSearch, save }: ToolRowProps) {
  const hasState = spec.filters.length > 0 || spec.sort.length > 0 || spec.columns.length > 0 || spec.group !== "";

  return (
    <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
      <FilterForm spec={spec} columns={columns} onSearch={onSearch} />
      <ColumnPicker spec={spec} columns={columns} onSearch={onSearch} />
      <GroupForm key={spec.group} spec={spec} columns={columns} onSearch={onSearch} />
      <ExportLinks key={searchOf(spec, 0)} kind={kind} pk={pk} query={searchOf(spec, 0)} />
      {save}
      {hasState ? (
        <div className="flex flex-col gap-1">
          <button
            type="button"
            onClick={() => onSearch(cleared())}
            title={RESET_TITLE}
            aria-label="Бүгдийг арилгах"
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-300 bg-surface text-slate-700 hover:bg-slate-50"
          >
            <ToolIcon kind="reset" className="h-[18px] w-[18px]" />
          </button>
          <span className="text-center text-xs text-slate-500">Эхнээс</span>
        </div>
      ) : null}
    </div>
  );
}
