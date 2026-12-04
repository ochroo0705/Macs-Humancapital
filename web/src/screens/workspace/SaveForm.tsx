import { useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { useSaveTable, type WorkspaceSaveIn } from "../../api/assistantWorkspace";
import { legacyOrigin } from "../../lib/AppLink";
import { isPorted } from "../../lib/ported";
import { ToolIcon } from "../reports/ToolIcon";
import type { PaneSpec } from "./address";
import { errorText } from "./TabMenu";

// Port of the «Тайланд хадгалах» disclosure in app/assistant/templates/assistant/_ws_table.html (the save block of the tool
// row). It saves the tab's current SQL as a saved table, with the table settings of the pane's address. The name is
// prefilled with the tab's title; the visibility is «Хамтын» (shared) or «Хувийн» (private). Refusals show the server's
// line. Success opens the saved table's page. Every value is React text.

const SAVE_NAME_TEXT = "Нэр оруулна уу."; // ws_actions.SAVE_NAME_TEXT: a saved table needs a name of 1 to 80 characters
const NAME_MAX = 80;
const CAPTION = "Хадгалах";

export type SaveVisibility = "shared" | "private";

// The body the save route takes: the name and visibility as typed, and the pane's EFFECTIVE spec (what the table shows,
// which a bare address restores from the stored settings) in the form the address parts use (page 0).
export function saveFields(spec: PaneSpec, name: string, visibility: SaveVisibility): WorkspaceSaveIn {
  return {
    name,
    visibility,
    page: "0",
    sort: spec.sort.map((item) => `${item.column}:${item.dir}`),
    f: spec.filters.map((item) => `${item.column}|${item.op}|${item.value}`),
    cols: spec.columns.length > 0 ? [spec.columns.join(",")] : [],
    group: spec.group === "" ? null : spec.group,
  };
}

// The address of a saved table's page.
function savedHref(id: number): string {
  return `/assistant/saved/${id}/`;
}

export function SaveForm({ tab, spec }: { tab: { id: number; title: string }; spec: PaneSpec }) {
  const navigate = useNavigate();
  const save = useSaveTable(tab.id);
  const [name, setName] = useState(tab.title);
  const [visibility, setVisibility] = useState<SaveVisibility>("shared");
  const [notice, setNotice] = useState<string | null>(null);
  // Set from the first submit until its answer: a second submit (a double click) before the button shows busy sends nothing.
  const sending = useRef(false);

  // The saved table's page: the router when the path is ported, else a full page load into Django (AppLink's rule).
  function openSaved(id: number) {
    const to = savedHref(id);
    if (isPorted(to)) navigate(to);
    else window.location.assign(legacyOrigin() + to);
  }

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const cleaned = name.trim();
    if (cleaned === "") {
      setNotice(SAVE_NAME_TEXT);
      return;
    }
    if (sending.current) return;
    sending.current = true;
    setNotice(null);
    save.mutate(saveFields(spec, cleaned, visibility), {
      onSuccess: (out) => openSaved(out.id),
      onError: (error) => setNotice(errorText(error)),
      onSettled: () => {
        sending.current = false;
      },
    });
  }

  return (
    <div className="flex flex-col gap-1">
      <details className="relative">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm hover:bg-slate-50 max-sm:min-h-11 [&::-webkit-details-marker]:hidden">
          <ToolIcon kind="save" />
          Тайланд хадгалах
        </summary>
        <form
          onSubmit={onSubmit}
          className="absolute left-0 top-full z-20 mt-1 grid w-72 gap-3 rounded-lg border border-slate-200 bg-surface p-3 shadow-lg"
        >
          <label className="flex flex-col gap-1 text-xs text-slate-500">
            Нэр
            <input
              type="text"
              name="name"
              value={name}
              maxLength={NAME_MAX}
              required
              onChange={(e) => setName(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-800 max-sm:text-base"
            />
          </label>
          <fieldset className="flex flex-col gap-1 text-sm text-slate-800">
            <legend className="text-xs text-slate-500">Харагдах байдал</legend>
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="visibility"
                value="shared"
                checked={visibility === "shared"}
                onChange={() => setVisibility("shared")}
              />{" "}
              Хамтын
            </label>
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="visibility"
                value="private"
                checked={visibility === "private"}
                onChange={() => setVisibility("private")}
              />{" "}
              Хувийн
            </label>
          </fieldset>
          <button
            type="submit"
            disabled={save.isPending}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-1.5 hover:bg-slate-50 disabled:opacity-60 max-sm:min-h-11"
          >
            <ToolIcon kind="save" />
            Хадгалах
          </button>
          {notice !== null ? (
            <p role="alert" className="text-sm text-red-700">
              {notice}
            </p>
          ) : null}
        </form>
      </details>
      <span className="text-xs text-slate-500">{CAPTION}</span>
    </div>
  );
}
