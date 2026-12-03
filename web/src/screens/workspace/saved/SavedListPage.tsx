import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useDeleteSaved, useSavedList, type SavedTableRowOut } from "../../../api/assistantWorkspace";
import { AppLink, legacyOrigin } from "../../../lib/AppLink";
import { isPorted } from "../../../lib/ported";
import { NotFound } from "../../../routes/ErrorPage";
import { useDebouncedField } from "../../logs/useDebouncedField";
import { useMainWidth } from "../../../shell/mainWidth";
import { errorText } from "../TabMenu";

// Port of app/assistant/templates/assistant/saved_list.html: the saved tables the viewer may see, at /assistant/saved/.
// Classes, Mongolian text and the element order are copied from the template. The search (`?q=`) and the visibility
// (`?visibility=`) live in the address and are replaced, not pushed. The matching is decided by the API; this page only
// draws its answer. The delete control is not drawn here (step 6c). Every value is React text.
const PAGE_TITLE = "Хадгалсан хүснэгт";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const SEARCH_DELAY_MS = 250;
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const EMPTY_FILTERED = "Олдсонгүй";
const EMPTY_PLAIN = "Хадгалсан хүснэгт бүртгэгдээгүй";
const VISIBILITIES = ["shared", "private"];
const MAIN_WIDTH = "max-w-none px-4 sm:px-6"; // a list page: full width (saved_list.html, UI_RULES §4)

// The address of one saved table's page.
function savedHref(id: number): string {
  return `/assistant/saved/${id}/`;
}

// A 404 answer: the workspace is off for the viewer (the same answer as the Django page).
function isMissing(error: unknown): boolean {
  return (error as { status?: number } | null)?.status === 404;
}

// The «Устгах» control of one row (drawn only where the row says can_delete). It is the confirm-without-a-pop-up
// pattern (UI_RULES 3, saved_list.html): the summary opens a panel that asks «"<name>" устгах уу?» and holds the red
// «Устгах». The click stops at the control, so the row does not open. A refusal shows its line under the control; a
// deleted row leaves the list when the lists are read again (useDeleteSaved), and onDone gets the line «Устгалаа.».
function DeleteSaved({ row, onDone }: { row: SavedTableRowOut; onDone: (text: string) => void }) {
  const [notice, setNotice] = useState<string | null>(null);
  const remove = useDeleteSaved(row.id, { onDeleted: (out) => onDone(out.text) });

  function onConfirm() {
    setNotice(null);
    remove.mutate(undefined, { onError: (error) => setNotice(errorText(error)) });
  }

  return (
    <div className="inline-block text-left">
      <details data-row-menu className="relative inline-block">
        <summary className="cursor-pointer list-none rounded px-2 py-1 text-red-600 hover:bg-red-50 max-sm:min-h-11 [&::-webkit-details-marker]:hidden">
          Устгах
        </summary>
        <div
          data-row-menu-panel
          className="absolute right-0 z-20 mt-1 grid w-56 gap-2 rounded-lg border border-slate-200 bg-surface p-3 text-left shadow-lg"
        >
          <p className="text-sm text-slate-800">{`«${row.name}» устгах уу?`}</p>
          <button
            type="button"
            onClick={onConfirm}
            disabled={remove.isPending}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm text-white hover:bg-red-700 disabled:opacity-60 max-sm:min-h-11"
          >
            Устгах
          </button>
        </div>
      </details>
      {notice !== null ? (
        <p role="alert" className="mt-1 text-sm text-red-700">
          {notice}
        </p>
      ) : null}
    </div>
  );
}

export function SavedListPage() {
  useMainWidth(MAIN_WIDTH);
  const [search, setSearch] = useSearchParams();
  const navigate = useNavigate();
  const q = search.get("q") ?? "";
  const rawVisibility = search.get("visibility") ?? "";
  // An unknown visibility is left out, as the server does.
  const visibility = VISIBILITIES.includes(rawVisibility) ? rawVisibility : "";
  const query = useSavedList(q, visibility);
  // The line after a delete («Устгалаа.»), shown until the next visit.
  const [deletedText, setDeletedText] = useState<string | null>(null);

  // The page's title, as the other screens set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  // The search box shows what was typed and sends it SEARCH_DELAY_MS after the last keystroke, or at once on Enter.
  const [text, setText, flush] = useDebouncedField(
    q,
    (next) =>
      setSearch(
        (prev) => {
          const params = new URLSearchParams(prev);
          if (next === "") params.delete("q");
          else params.set("q", next);
          return params;
        },
        { replace: true },
      ),
    SEARCH_DELAY_MS,
  );

  function onVisibility(next: string) {
    setSearch(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (next === "") params.delete("visibility");
        else params.set("visibility", next);
        return params;
      },
      { replace: true },
    );
  }

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    flush();
  }

  // A whole row opens the table's page: the router for a ported path, a full page load into Django otherwise (AppLink's rule).
  function openRow(id: number) {
    const to = savedHref(id);
    if (isPorted(to)) navigate(to);
    else window.location.assign(legacyOrigin() + to);
  }

  if (isMissing(query.error)) return <NotFound />;

  const rows: SavedTableRowOut[] = query.data?.rows ?? [];
  // The server echoes the cleaned search and visibility: a filter that narrows the list is "filtered".
  const filtered = Boolean(query.data?.q || query.data?.visibility);

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Хадгалсан хүснэгт</h1>
        <p className="text-sm text-slate-500">
          «Асуулт, хүснэгт» хэсгээс хадгалсан хүснэгтүүд. Хамтын хүснэгтийг бүх хэрэглэгч харна; хувийнхийг зөвхөн зохиогч нь харна.
        </p>
      </div>

      {/* Search and visibility filter (UI_RULES 4 index search): live, and the address is replaced. */}
      <form
        method="get"
        action="/assistant/saved/"
        role="search"
        className="flex flex-wrap items-center gap-2"
        onSubmit={onSubmit}
      >
        <input
          type="search"
          name="q"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Нэр эсвэл зохиогчоор хайх"
          aria-label="Хайх"
          autoComplete="off"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm md:max-w-md"
        />
        <select
          name="visibility"
          aria-label="Харагдах байдал"
          value={visibility}
          onChange={(e) => onVisibility(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">Бүгд</option>
          <option value="shared">Хамтын</option>
          <option value="private">Хувийн</option>
        </select>
      </form>

      {query.isError ? (
        <p role="alert" className="text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}
      {deletedText !== null ? (
        <p role="status" className="text-sm text-slate-600">
          {deletedText}
        </p>
      ) : null}

      <div id="saved-body" className="ptable ptable-fit">
        <table className="w-full text-sm">
          <thead className="hidden md:table-header-group">
            <tr className="text-left text-slate-500">
              <th scope="col" className="font-medium">Нэр</th>
              <th scope="col" className="font-medium">Харагдах байдал</th>
              <th scope="col" className="font-medium">Зохиогч</th>
              <th scope="col" className="font-medium">Өөрчилсөн</th>
              <th scope="col" className="sr-only md:not-sr-only">Үйлдэл</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.id}
                onClick={() => openRow(row.id)}
                className="block my-2 rounded-lg border border-slate-200 hover:bg-violet-50 cursor-pointer md:table-row md:my-0 md:rounded-none md:border-0 md:border-t md:border-slate-200"
              >
                <td className="block md:table-cell">
                  <AppLink
                    to={savedHref(row.id)}
                    onClick={(e) => e.stopPropagation()}
                    className="font-medium text-violet-700 hover:underline"
                  >
                    {row.name}
                  </AppLink>
                </td>
                <td className="block md:table-cell">
                  <span className="text-xs text-slate-500 md:hidden">Харагдах байдал: </span>
                  {row.visibility_label}
                </td>
                <td className="block md:table-cell">
                  <span className="text-xs text-slate-500 md:hidden">Зохиогч: </span>
                  {row.author || "—"}
                </td>
                <td className="block tabular-nums md:table-cell">
                  <span className="text-xs text-slate-500 md:hidden">Өөрчилсөн: </span>
                  {row.updated_on}
                </td>
                <td
                  onClick={(e) => e.stopPropagation()}
                  className={
                    row.can_delete ? "block text-left md:table-cell md:text-right" : "hidden text-left md:table-cell md:text-right"
                  }
                >
                  {row.can_delete ? <DeleteSaved row={row} onDone={setDeletedText} /> : null}
                </td>
              </tr>
            ))}
            {query.data && rows.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-6 text-center text-slate-500">
                  {filtered ? EMPTY_FILTERED : EMPTY_PLAIN}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
