import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useDeleteSaved } from "../../api/assistantWorkspace";
import { useDeleteReportView, useMySaved, mySavedKeys, type MySavedRowOut } from "../../api/mySaved";
import { AppLink } from "../../lib/AppLink";
import { useDebouncedField } from "../logs/useDebouncedField";
import { useMainWidth } from "../../shell/mainWidth";
import { errorText } from "../workspace/TabMenu";
import { ConfirmDelete } from "../workspace/saved/ConfirmDelete";

// The viewer's own saved things at /me/saved/: the saved tables (/assistant/saved/<id>/) and the saved report views
// (their own report address), in one list. The layout, classes and confirm-without-a-pop-up delete follow
// workspace/saved/SavedListPage.tsx. The type (?kind=), visibility (?visibility=) and search (?q=) live in the address and
// are replaced, not pushed. The matching is decided by the API; this page draws its answer. Every value is React text.
const PAGE_TITLE = "Миний хадгалсан";
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const HELP_TEXT = "Таны хадгалсан хүснэгт, тайлангийн харагдац.";
const SEARCH_DELAY_MS = 250;
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const DELETED_TEXT = "Устгалаа.";
const EMPTY_FILTERED = "Олдсонгүй";
const EMPTY_PLAIN = "Хадгалсан зүйл байхгүй";
const MAIN_WIDTH = "max-w-none px-4 sm:px-6"; // a list page: full width (saved_list.html, UI_RULES §4)

// The type tabs (?kind=). "" is all; anything else in the address is left out, as the server does.
const KINDS = [
  { value: "", label: "Бүгд" },
  { value: "table", label: "Хүснэгт" },
  { value: "view", label: "Харагдац" },
];
const VISIBILITIES = ["shared", "private"];

// The type label of a row.
function kindLabel(kind: string): string {
  return kind === "view" ? "Харагдац" : "Хүснэгт";
}

// The address a row opens: a table's own page, or a view's report address.
function rowHref(row: MySavedRowOut): string {
  return row.kind === "table" ? `/assistant/saved/${row.id}/` : row.open_url;
}

// The delete control of one row: the shared confirm markup (ConfirmDelete). It owns the refusal line; `run` sends the
// delete and reports a refusal to the callback it is given.
function RowDelete({
  name,
  pending,
  run,
}: {
  name: string;
  pending: boolean;
  run: (onError: (error: unknown) => void) => void;
}) {
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <ConfirmDelete
      name={name}
      pending={pending}
      notice={notice}
      onConfirm={() => {
        setNotice(null);
        run((error) => setNotice(errorText(error)));
      }}
    />
  );
}

// The delete of a saved table: its own route, then the page's lists are read again.
function TableDelete({ row, onDone }: { row: MySavedRowOut; onDone: (text: string) => void }) {
  const queryClient = useQueryClient();
  const remove = useDeleteSaved(row.id, {
    onDeleted: (out) => {
      onDone(out.text);
      void queryClient.invalidateQueries({ queryKey: mySavedKeys.lists });
    },
  });
  return (
    <RowDelete
      name={row.name}
      pending={remove.isPending}
      run={(onError) => remove.mutate(undefined, { onError })}
    />
  );
}

// The delete of a saved report view: its own route (useDeleteReportView), then the page's lists are read again.
function ViewDelete({ row, onDone }: { row: MySavedRowOut; onDone: (text: string) => void }) {
  const remove = useDeleteReportView(row.id, { onDeleted: () => onDone(DELETED_TEXT) });
  return (
    <RowDelete
      name={row.name}
      pending={remove.isPending}
      run={(onError) => remove.mutate(undefined, { onError })}
    />
  );
}

export function MySavedPage() {
  useMainWidth(MAIN_WIDTH);
  const [search, setSearch] = useSearchParams();
  const navigate = useNavigate();
  const q = search.get("q") ?? "";
  const rawKind = search.get("kind") ?? "";
  const kind = rawKind === "table" || rawKind === "view" ? rawKind : "";
  const rawVisibility = search.get("visibility") ?? "";
  const visibility = VISIBILITIES.includes(rawVisibility) ? rawVisibility : "";
  const query = useMySaved(q, kind, visibility);
  // The line after a delete («Устгалаа.»), shown until the next visit.
  const [deletedText, setDeletedText] = useState<string | null>(null);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // The page's title, as the other screens set it; the previous title comes back on leave.
  useEffect(() => {
    const previous = document.title;
    document.title = PAGE_TITLE + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, []);

  // Writes one parameter of the address (an empty value removes it), replacing the entry rather than pushing one.
  function writeParam(name: string, value: string) {
    setSearch(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (value === "") params.delete(name);
        else params.set(name, value);
        return params;
      },
      { replace: true },
    );
  }

  // The search box shows what was typed and sends it SEARCH_DELAY_MS after the last keystroke, or at once on Enter.
  const [text, setText, flush] = useDebouncedField(q, (next) => writeParam("q", next), SEARCH_DELAY_MS);

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    flush();
  }

  // The tabs follow the WAI-ARIA tab pattern: arrows and Home/End move and select, only the chosen tab is in the Tab order.
  function onTabKey(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next = -1;
    if (e.key === "ArrowRight") next = (index + 1) % KINDS.length;
    else if (e.key === "ArrowLeft") next = (index - 1 + KINDS.length) % KINDS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = KINDS.length - 1;
    if (next < 0) return;
    e.preventDefault();
    tabRefs.current[next]?.focus();
    writeParam("kind", KINDS[next].value);
  }

  // A whole row opens its address in the router: a saved table's page and a report view are React pages.
  function openRow(row: MySavedRowOut) {
    navigate(rowHref(row));
  }

  const rows: MySavedRowOut[] = query.data?.rows ?? [];
  // The server echoes the cleaned search, kind and visibility: a filter that narrows the list is "filtered".
  const filtered = Boolean(query.data?.q || query.data?.kind || query.data?.visibility);

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-xl font-semibold">Миний хадгалсан</h1>
        <p className="text-sm text-slate-500">{HELP_TEXT}</p>
      </div>

      {/* The type tabs (?kind=): ARIA tabs bound to the address. */}
      <div role="tablist" aria-label="Төрөл" className="flex gap-1 border-b border-slate-200">
        {KINDS.map((tab, index) => {
          const selected = kind === tab.value;
          return (
            <button
              key={tab.value || "all"}
              ref={(element) => {
                tabRefs.current[index] = element;
              }}
              type="button"
              role="tab"
              id={`my-saved-tab-${tab.value || "all"}`}
              aria-selected={selected}
              tabIndex={selected ? 0 : -1}
              onClick={() => writeParam("kind", tab.value)}
              onKeyDown={(e) => onTabKey(e, index)}
              className={
                "-mb-px border-b-2 px-3 py-2 text-sm max-sm:min-h-11 " +
                (selected
                  ? "border-violet-600 font-medium text-violet-700"
                  : "border-transparent text-slate-600 hover:text-slate-900")
              }
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Search and visibility filter (UI_RULES 4 index search): live, and the address is replaced. */}
      <form
        method="get"
        action="/me/saved/"
        role="search"
        className="flex flex-wrap items-center gap-2"
        onSubmit={onSubmit}
      >
        <input
          type="search"
          name="q"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Нэрээр хайх"
          aria-label="Хайх"
          autoComplete="off"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm md:max-w-md"
        />
        <select
          name="visibility"
          aria-label="Харагдах байдал"
          value={visibility}
          onChange={(e) => writeParam("visibility", e.target.value)}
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

      <div id="my-saved-body" className="ptable ptable-fit">
        <table className="w-full text-sm">
          <thead className="hidden md:table-header-group">
            <tr className="text-left text-slate-500">
              <th scope="col" className="font-medium">Төрөл</th>
              <th scope="col" className="font-medium">Нэр</th>
              <th scope="col" className="font-medium">Харагдах байдал</th>
              <th scope="col" className="font-medium">Өөрчилсөн</th>
              <th scope="col" className="sr-only md:not-sr-only">Үйлдэл</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={`${row.kind}-${row.id}`}
                onClick={() => openRow(row)}
                className="block my-2 rounded-lg border border-slate-200 hover:bg-violet-50 cursor-pointer md:table-row md:my-0 md:rounded-none md:border-0 md:border-t md:border-slate-200"
              >
                <td className="block md:table-cell">
                  <span className="text-xs text-slate-500 md:hidden">Төрөл: </span>
                  {kindLabel(row.kind)}
                </td>
                <td className="block md:table-cell">
                  <AppLink
                    to={rowHref(row)}
                    onClick={(e) => e.stopPropagation()}
                    className="font-medium text-violet-700 hover:underline"
                  >
                    {row.name}
                  </AppLink>
                  {row.kind === "view" && row.report_title ? (
                    <span className="block text-xs text-slate-500">{row.report_title}</span>
                  ) : null}
                </td>
                <td className="block md:table-cell">
                  <span className="text-xs text-slate-500 md:hidden">Харагдах байдал: </span>
                  {row.visibility_label}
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
                  {row.can_delete ? (
                    row.kind === "table" ? (
                      <TableDelete row={row} onDone={setDeletedText} />
                    ) : (
                      <ViewDelete row={row} onDone={setDeletedText} />
                    )
                  ) : null}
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
