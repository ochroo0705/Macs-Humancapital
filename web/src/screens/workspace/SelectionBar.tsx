import { useEffect, useRef, useState } from "react";
import {
  downloadExcel,
  fetchCopy,
  WorkspaceWriteError,
  type OutputKind,
  type WorkspacePaneOut,
} from "../../api/assistantWorkspace";
import { copyHeaders, copyRows, countLabel, headerState, moreOffered, rowKeys, tsvText, type Selection } from "./selection";

// The selection bar above a workspace table (app/assistant/templates/assistant/_ws_table.html lines 129-139, the
// behaviour of app/static/js/workspace.js). It is drawn only while something is ticked or every matching row is chosen.
//
// Props:
//   pane        the table pane on screen (the drawn rows, the total, the group label).
//   selection   the Selection from useSelection.
//   kind        "ws" for a workspace tab, "saved" for a saved table (the output routes and the print page follow it).
//   pk          the tab's or saved table's id.
//   search      the address (page 0) as the pane reads it, sent verbatim to the copy, Excel and print routes.
//   onCancel    «Болих»: useSelection's cancel.
//   onChooseAll «Бүх N мөрийг сонгох»: useSelection's chooseAll.
//
// Copy takes the ticked rows from the pane; in all-matching mode it asks the server for the text (fetchCopy). Excel and
// print are offered only in all-matching mode, as in Django. A success note clears after 4 s; an error stays until the
// next action. A refusal from the server shows its own line.

const NETWORK_MSG = "Холбогдож чадсангүй. Дахин оролдоно уу.";
const FAILED_MSG = "Татаж чадсангүй. Дахин оролдоно уу.";
const COPY_FAILED = "Хуулж чадсангүй.";
const CUT_NOTE = " · эхний хэсгийг хууллаа";
const NOTE_MS = 4000;
const BUTTON_CLASS = "rounded-lg border border-slate-300 bg-surface px-3 py-1.5 text-slate-800 hover:bg-slate-50";

export interface SelectionBarProps {
  pane: WorkspacePaneOut;
  selection: Selection;
  kind: OutputKind;
  pk: number;
  search: string;
  onCancel: () => void;
  onChooseAll: () => void;
}

type Note = { text: string; isError: boolean; pane: WorkspacePaneOut };

// The clipboard API needs a secure context; a hidden textarea and execCommand are the fallback (workspace.js).
function fallbackCopy(text: string): boolean {
  const area = document.createElement("textarea");
  area.value = text;
  area.readOnly = true;
  area.className = "sr-only";
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

function writeClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).then(
      () => true,
      () => fallbackCopy(text),
    );
  }
  return Promise.resolve(fallbackCopy(text));
}

// The address as the server reads it: a leading "?" is dropped.
function rawSearch(search: string): string {
  return search.startsWith("?") ? search.slice(1) : search;
}

export function SelectionBar({ pane, selection, kind, pk, search, onCancel, onChooseAll }: SelectionBarProps) {
  const [note, setNote] = useState<Note | null>(null);
  // The Excel download in flight: the button is disabled while it runs. A ref as well as the state, so a second click
  // in the same tick sees the first one's flag (as ExportLinks in ToolRow.tsx).
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  // A note belongs to the pane it was made on: a new pane shows none, without a reset effect.
  const shown = note !== null && note.pane === pane ? note : null;

  // A success note clears itself; an error stays until the next action.
  useEffect(() => {
    if (note === null || note.isError) return;
    const timer = setTimeout(() => setNote((cur) => (cur === note ? null : cur)), NOTE_MS);
    return () => clearTimeout(timer);
  }, [note]);

  const keys = rowKeys(pane);
  const picked = selection.picked;
  const drawn = keys.filter((key) => picked.has(key)).length;
  const all = selection.all;
  if (!all && drawn === 0) return null;

  const total = pane.total ?? 0;
  const offer = moreOffered(all, headerState(selection, keys) === "all", keys.length, total, true);
  const address = rawSearch(search);
  const printHref = `/assistant/${kind === "ws" ? "workspace" : "saved"}/${pk}/print/${address ? `?${address}` : ""}`;

  function show(text: string, isError: boolean): void {
    setNote({ text, isError, pane });
  }

  // A refused copy or download shows the server's line; anything else that never got an answer shows the network text
  // (copy) or the download text (Excel), as workspace.js does.
  async function copy(): Promise<void> {
    try {
      if (all) {
        const out = await fetchCopy(kind, pk, address);
        const ok = await writeClipboard(out.text);
        show(ok ? `Хууллаа: ${out.rows} мөр${out.cut ? CUT_NOTE : ""}` : COPY_FAILED, !ok);
      } else {
        const rows = copyRows(pane, picked);
        const ok = await writeClipboard(tsvText(copyHeaders(pane), rows));
        show(ok ? `Хууллаа: ${rows.length} мөр` : COPY_FAILED, !ok);
      }
    } catch (error) {
      // A refusal (a 409 line, or a 500 with no text) shows its line or the download text, as workspace.js errorText does;
      // only a request that never got an answer shows the network text.
      show(error instanceof WorkspaceWriteError ? error.text || FAILED_MSG : NETWORK_MSG, true);
    }
  }

  async function excel(): Promise<void> {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    try {
      await downloadExcel(kind, pk, address);
    } catch (error) {
      show(error instanceof WorkspaceWriteError && error.text ? error.text : FAILED_MSG, true);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function cancel(): void {
    setNote(null);
    onCancel();
  }

  return (
    <div
      data-ws-bar
      className="selection-bar mb-1 flex min-w-0 max-w-full flex-wrap items-center gap-2 rounded-lg border px-3 py-2 text-sm"
    >
      <span data-ws-count className="font-medium text-slate-900">
        {countLabel(all ? total : drawn, all)}
      </span>
      {offer && (
        <button type="button" data-ws-more onClick={onChooseAll} className="px-2 py-1 hover:underline">
          {`Бүх ${total} мөрийг сонгох`}
        </button>
      )}
      {/* Always in the DOM, hidden when there is no note (as _ws_table.html's data-ws-msg). */}
      <span
        data-ws-msg
        role="status"
        hidden={shown === null}
        className={shown?.isError ? "text-sm text-red-700" : "text-sm text-slate-700"}
      >
        {shown?.text ?? ""}
      </span>
      <div className="ml-auto flex max-w-full min-w-0 flex-wrap items-center gap-2">
        <button type="button" data-ws-copy onClick={() => void copy()} className={BUTTON_CLASS}>
          Хуулах
        </button>
        {all && (
          <button
            type="button"
            data-ws-excel
            onClick={() => void excel()}
            disabled={busy}
            aria-busy={busy}
            className={`${BUTTON_CLASS} disabled:cursor-wait disabled:opacity-60`}
          >
            Excel
          </button>
        )}
        {all && (
          <a
            data-ws-print
            href={printHref}
            target="_blank"
            rel="noopener"
            className={`${BUTTON_CLASS} inline-flex min-h-11 items-center`}
          >
            Хэвлэх
          </a>
        )}
        <button type="button" data-ws-cancel onClick={cancel} className="rounded-lg px-3 py-1.5 hover:underline">
          Болих
        </button>
      </div>
    </div>
  );
}
