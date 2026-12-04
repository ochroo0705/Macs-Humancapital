import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import {
  useCloseTab,
  useRenameTab,
  WorkspaceWriteError,
} from "../../api/assistantWorkspace";
import { confirm } from "../../widgets/confirm";

// Port of the «Үйлдэл ▾» menu of app/assistant/templates/assistant/workspace.html (the title row's <details>): a rename
// form («Нэр өөрчлөх», one text field, max 80, and «Хадгалах») and «Хүснэгтийг хаах», which asks first. The panel closes
// on Escape and on a click outside it (UI_RULES §4d). Titles are React text, never HTML.

export const CLOSE_QUESTION = "Энэ хүснэгтийг хаах уу? Хадгалсан хувилбарууд устана.";
export const CLOSE_OK = "Хаах";
export const EMPTY_TITLE_TEXT = "Хүснэгтийн гарчгийг бичнэ үү.";
// A failure with no text from the server. needs native read
export const GENERIC_ERROR = "Алдаа гарлаа. Дахин оролдоно уу.";
const TITLE_MAX = 80;

// The line to show for a refused write: the server's own text when it sent one, else the generic line.
export function errorText(error: unknown): string {
  if (error instanceof WorkspaceWriteError && error.text) return error.text;
  return GENERIC_ERROR;
}

// The address of tab `id`, or the bare workspace address when there is none left to open.
export function tabAddress(id: number | null): string {
  return id === null ? "/assistant/workspace/" : `/assistant/workspace/${id}/`;
}

export function TabMenu({ tab }: { tab: { id: number; title: string } }) {
  const navigate = useNavigate();
  const rename = useRenameTab(tab.id);
  // The viewer moves on before the closed tab's cache is dropped, so nothing reads the closed tab again.
  const close = useCloseTab(tab.id, { onClosed: (out) => navigate(tabAddress(out.next_id)) });
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState(tab.title);
  const [notice, setNotice] = useState<string | null>(null);
  const ref = useRef<HTMLDetailsElement>(null);
  const summaryRef = useRef<HTMLElement>(null);

  // A click anywhere outside the menu closes it.
  useEffect(() => {
    function closeOnOutsideClick(e: MouseEvent) {
      const details = ref.current;
      if (details && !details.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("click", closeOnOutsideClick);
    return () => document.removeEventListener("click", closeOnOutsideClick);
  }, []);

  // Opening starts from the tab's current title, with no old line showing.
  function toggle() {
    setNotice(null);
    setTitle(tab.title);
    setOpen((prev) => !prev);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDetailsElement>) {
    if (e.key !== "Escape" || !open) return;
    setOpen(false);
    summaryRef.current?.focus();
  }

  function onRename(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const next = title.trim();
    if (next === "") {
      setNotice(EMPTY_TITLE_TEXT);
      return;
    }
    setNotice(null);
    rename.mutate(next, {
      onSuccess: () => setOpen(false),
      onError: (error) => setNotice(errorText(error)),
    });
  }

  async function onClose() {
    setNotice(null);
    if (!(await confirm(CLOSE_QUESTION, { ok: CLOSE_OK }))) return;
    try {
      // The tab on screen is the current one, so the server names where the viewer goes next (onClosed moves there).
      await close.mutateAsync(tab.id);
    } catch (error) {
      setNotice(errorText(error));
    }
  }

  return (
    <details ref={ref} open={open} className="relative ml-auto" data-ws-menu onKeyDown={onKeyDown}>
      <summary
        ref={summaryRef}
        onClick={(e) => {
          e.preventDefault();
          toggle();
        }}
        className="inline-flex h-9 cursor-pointer list-none items-center rounded-lg border border-slate-300 bg-surface px-3 text-sm hover:bg-slate-50 max-sm:h-11 [&::-webkit-details-marker]:hidden"
      >
        Үйлдэл ▾
      </summary>
      <div
        data-nav-panel
        className="absolute right-0 z-40 mt-1 w-72 max-w-[calc(100vw-2rem)] rounded-lg border border-slate-200 bg-surface p-3 text-left shadow-lg"
      >
        <form onSubmit={onRename} className="flex flex-col gap-2">
          <label htmlFor="ws-rename-title" className="text-xs text-slate-500">
            Нэр өөрчлөх
          </label>
          <input
            id="ws-rename-title"
            type="text"
            name="title"
            value={title}
            maxLength={TITLE_MAX}
            required
            onChange={(e) => setTitle(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={rename.isPending}
            className="rounded-lg border border-slate-300 bg-surface px-3 py-2 text-sm hover:bg-slate-50 max-sm:min-h-11"
          >
            Хадгалах
          </button>
        </form>
        <div className="mt-3 border-t border-slate-200 pt-2">
          <button
            type="button"
            onClick={() => void onClose()}
            disabled={close.isPending}
            className="w-full rounded-lg px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50 max-sm:min-h-11"
          >
            Хүснэгтийг хаах
          </button>
        </div>
        {notice !== null ? (
          <p role="alert" className="mt-2 text-sm text-red-700">
            {notice}
          </p>
        ) : null}
      </div>
    </details>
  );
}
