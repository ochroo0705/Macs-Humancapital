import type { ChangeEvent } from "react";
import type { components } from "../../api/schema";
import { AppLink } from "../../lib/AppLink";
import { isPorted } from "../../lib/ported";
import { TLink, useTransitionNavigate } from "../../lib/viewTransition";
import { ColumnsModal } from "./popups/ColumnsModal";
import { FormatModal } from "./popups/FormatModal";
import { RulesModal } from "./popups/RulesModal";
import { SavedViewModal } from "./popups/SavedViewModal";
import { EditMarks } from "./grid/EditMarks";
import { ToolIcon } from "./ToolIcon";
import { isModifiedQuery } from "./modifiedQuery";
import { isOn } from "./selectionState";
import type { ReportSelection } from "./useReportSelection";

// The tool ribbon of app/reports/templates/reports/report.html: captioned groups of tools. Classes and Mongolian texts
// are copied from the template. The API decides which tools exist (head.tools, head.saved, print_url, excel_url,
// selectable, staff_actions); this component only draws them. «Багана», «Шүүлтүүр», «Хэлбэр», «Хадгалах» and «Засах»
// report the pop-up they want through `onOpen`; the page owns the one open pop-up (ReportPopUp below). Print and Excel
// are React-served: the server gives their addresses (head.print_url opens the print page in a new tab, head.excel_url
// downloads the export), both with the report's address query. «Сонгох» toggles the row selection of the page (`selection`). The reset link and the
// saved-view select stay in the report's own address (in-app).

type ReportHeadOut = components["schemas"]["ReportHeadOut"];
type ReportSavedOut = components["schemas"]["ReportSavedOut"];

// The pop-up a report page has open: the three settings pop-ups, a new saved view («save») or the rename of the
// current saved view («edit»).
export type OpenPopUp = "columns" | "rules" | "format" | "save" | "edit" | null;

export interface ToolRibbonProps {
  reportKey: string;
  head: ReportHeadOut;
  clearUrl: string; // bar.clear_url: the «Бүгдийг арилгах» address
  query?: string; // the report's address query without the batch position: the settings pop-ups and the modified mark use it
  selection?: ReportSelection; // the page's row selection; given only when the table layout is on screen
  onOpen: (pop: Exclude<OpenPopUp, null>) => void;
  marksOn?: boolean; // the editable-column marks' choice (EditMarks.useEditMarks); the pencil shows its pressed state
  onToggleMarks?: () => void; // the pencil toggle; the pencil shows only when head.edit_marks is not empty
}

const GROUP_CLASS =
  "inline-flex max-w-full overflow-x-auto max-sm:[&>*]:px-2.5 divide-x divide-slate-300 rounded-lg border border-slate-300 bg-surface text-sm [&>*]:inline-flex [&>*]:items-center [&>*]:gap-1.5 [&>*]:whitespace-nowrap [&>*]:px-3 [&>*]:py-2 [&>*:hover]:bg-slate-50";
const SAVE_GROUP_CLASS =
  "inline-flex shrink-0 divide-x divide-slate-300 rounded-lg border border-slate-300 bg-surface text-sm [&>*]:inline-flex [&>*]:items-center [&>*]:gap-1.5 [&>*]:whitespace-nowrap [&>*]:px-3 [&>*]:py-2 [&>*:hover]:bg-slate-50";
const ICON_BUTTON =
  "flex h-9 w-9 items-center justify-center rounded-lg border border-slate-300 bg-surface text-slate-700 hover:bg-slate-50";
const ICON_PRIMARY = "flex h-9 w-9 items-center justify-center rounded-lg bg-violet-600 text-white hover:bg-violet-700";
const RESET_NEUTRAL_TITLE = "Бүгдийг арилгах: шүүлтүүр, загвар, багана, эрэмбэ бүгдийг цэвэрлэнэ";
const RESET_MODIFIED_TITLE = "Өөрчилсөн — анхны байдалд буцаах";
const RESET_MODIFIED_LABEL = "Бүгдийг арилгах (өөрчилсөн)";
const RESET_NEUTRAL_CLASS =
  "relative flex h-9 w-9 items-center justify-center rounded-lg border border-slate-300 bg-surface text-slate-700 hover:bg-slate-50";
const RESET_MODIFIED_CLASS =
  "relative flex h-9 w-9 items-center justify-center rounded-lg border border-violet-600 bg-surface text-violet-700 hover:bg-slate-50";

// The saved-view select: the «—» entry is the plain address, then the saved views and the starter templates. Choosing
// one opens its address in-app; an address that is not a React page is logged and the page stays. «Хадгалах» and «Засах»
// report the saved-view pop-up they want.
function SavedViews({
  saved,
  onOpen,
}: {
  saved: ReportSavedOut;
  onOpen: (pop: "save" | "edit") => void;
}) {
  const go = useTransitionNavigate();
  const chosen = [...saved.options, ...saved.templates].find((option) => option.selected)?.url ?? saved.plain_url;

  function onChange(event: ChangeEvent<HTMLSelectElement>) {
    const url = event.target.value;
    if (isPorted(url)) go(url);
    else console.error("The saved view is not a React page, the page stays:", url);
  }

  return (
    <div className="flex flex-col gap-1 max-sm:w-full">
      <div className="flex items-center gap-2">
        <select
          aria-label="Хадгалсан харагдац"
          data-search="off"
          value={chosen}
          onChange={onChange}
          className="w-48 max-w-full shrink-0 truncate max-sm:w-auto max-sm:min-w-0 max-sm:flex-1 rounded-lg border border-slate-300 py-2 pl-3 pr-8 text-sm"
        >
          <option value={saved.plain_url}>—</option>
          {saved.options.length > 0 ? (
            <optgroup label="Хадгалсан">
              {saved.options.map((option) => (
                <option key={option.url} value={option.url}>
                  {option.name}
                </option>
              ))}
            </optgroup>
          ) : null}
          {saved.templates.length > 0 ? (
            <optgroup label="Загвар">
              {saved.templates.map((option) => (
                <option key={option.url} value={option.url}>
                  {option.name}
                </option>
              ))}
            </optgroup>
          ) : null}
        </select>
        <div className={SAVE_GROUP_CLASS}>
          <button type="button" onClick={() => onOpen("save")}>
            <ToolIcon kind="save" />
            Хадгалах
          </button>
          {saved.can_edit_view && saved.current_view !== null ? (
            <button type="button" onClick={() => onOpen("edit")}>
              Засах
            </button>
          ) : null}
        </div>
      </div>
      <span className="text-xs text-slate-500 max-sm:hidden">Харагдац</span>
    </div>
  );
}

export function ToolRibbon({
  head,
  clearUrl,
  query = "",
  selection,
  onOpen,
  marksOn = true,
  onToggleMarks,
}: ToolRibbonProps) {
  const { columns, rules, format } = head.tools;
  // The page's editable kinds (head.edit_marks): an answer without the field draws no pencil.
  const editKinds = head.edit_marks ?? [];
  const showMarks = editKinds.length > 0 && onToggleMarks !== undefined;
  const showToggle = head.selectable && selection !== undefined;
  const showExport = head.print_url !== "" || head.excel_url !== "" || showToggle;
  const modified = isModifiedQuery(query, clearUrl);

  return (
    <div data-sticky-anchor="" className="mb-4 flex flex-wrap items-end gap-x-6 gap-y-3 max-sm:mb-3 max-sm:gap-x-2 max-sm:gap-y-2">
      {head.saved !== null ? <SavedViews saved={head.saved} onOpen={onOpen} /> : null}

      {columns || rules || format || showMarks ? (
        <div className="flex flex-col gap-1">
          <div className={GROUP_CLASS}>
            {columns ? (
              <button type="button" data-tool="columns" onClick={() => onOpen("columns")}>
                <ToolIcon kind="columns" />
                Багана
              </button>
            ) : null}
            {rules ? (
              <button type="button" data-tool="rules" onClick={() => onOpen("rules")}>
                <ToolIcon kind="filter" />
                Шүүлтүүр
              </button>
            ) : null}
            {format ? (
              <button type="button" data-tool="format" onClick={() => onOpen("format")}>
                <ToolIcon kind="format" />
                Хэлбэр
              </button>
            ) : null}
            {showMarks && onToggleMarks ? (
              <EditMarks kinds={editKinds} on={marksOn} onToggle={onToggleMarks} />
            ) : null}
          </div>
          <span className="text-xs text-slate-500 max-sm:hidden">Тохируулах</span>
        </div>
      ) : null}

      {showExport ? (
        <div className="flex flex-col gap-1">
          <div className={GROUP_CLASS}>
            {head.print_url !== "" ? (
              <a href={head.print_url} target="_blank" rel="noopener">
                <ToolIcon kind="print" />
                Хэвлэх
              </a>
            ) : null}
            {head.excel_url !== "" ? (
              <a href={head.excel_url}>
                <ToolIcon kind="excel" />
                Excel
              </a>
            ) : null}
            {showToggle ? (
              <button type="button" data-select-toggle aria-pressed={isOn(selection.state)} onClick={selection.toggle}>
                <ToolIcon kind="select" />
                Сонгох
              </button>
            ) : null}
          </div>
          <span className="text-xs text-slate-500 max-sm:hidden">Гаргах, сонгох</span>
        </div>
      ) : null}

      {/* Clean slate: the report's plain address, served in-app. Icon only, like the staff buttons. When the page's query
          differs from the clear address the view is modified: the link turns violet, gets a corner dot, and its tooltip
          says so. data-modified is for tests; the aria-label carries the state for assistive technology (the colour is
          never the only cue). */}
      <div className="flex flex-col gap-1">
        <TLink
          to={clearUrl}
          data-reset-all
          data-modified={modified ? "true" : "false"}
          title={modified ? RESET_MODIFIED_TITLE : RESET_NEUTRAL_TITLE}
          aria-label={modified ? RESET_MODIFIED_LABEL : "Бүгдийг арилгах"}
          className={modified ? RESET_MODIFIED_CLASS : RESET_NEUTRAL_CLASS}
        >
          <ToolIcon kind="reset" className="h-[18px] w-[18px]" />
          {modified ? (
            <span aria-hidden="true" className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-violet-600 ring-2 ring-surface" />
          ) : null}
        </TLink>
        <span className="text-center text-xs text-slate-500 max-sm:hidden">Эхнээс</span>
      </div>

      {head.staff_actions ? (
        <div className="ml-auto flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <AppLink to="/employees/import/" title="Ажилтан импортлох" aria-label="Ажилтан импортлох" className={ICON_BUTTON}>
              <ToolIcon kind="import" />
            </AppLink>
            <AppLink to="/employees/new/" title="Ажилтан нэмэх" aria-label="Ажилтан нэмэх" className={ICON_PRIMARY}>
              <ToolIcon kind="person_add" />
            </AppLink>
          </div>
          <span className="text-right text-xs text-slate-500 max-sm:hidden">Ажилтан</span>
        </div>
      ) : null}
    </div>
  );
}

export interface ReportPopUpProps {
  reportKey: string;
  open: OpenPopUp;
  query: string; // the settings pop-ups' address: the latest requested one without its batch position
  savedQuery: string; // the page's cleaned table query: what «Хадгалах» saves
  editPk: number | null; // the current saved view: what «Засах» renames
  onClose: () => void;
}

// The one pop-up a report page has open. Closing reports null through onClose (the page sets its state to null).
export function ReportPopUp({ reportKey, open, query, savedQuery, editPk, onClose }: ReportPopUpProps) {
  return (
    <>
      {open === "columns" ? <ColumnsModal reportKey={reportKey} query={query} onClose={onClose} /> : null}
      {open === "rules" ? <RulesModal reportKey={reportKey} query={query} onClose={onClose} /> : null}
      {open === "format" ? <FormatModal reportKey={reportKey} query={query} onClose={onClose} /> : null}
      {open === "save" ? (
        <SavedViewModal reportKey={reportKey} target={{ mode: "new", query: savedQuery }} onClose={onClose} />
      ) : null}
      {open === "edit" && editPk !== null ? (
        <SavedViewModal reportKey={reportKey} target={{ mode: "edit", pk: editPk }} onClose={onClose} />
      ) : null}
    </>
  );
}
