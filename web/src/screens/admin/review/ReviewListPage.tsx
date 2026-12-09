import { useEffect, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import {
  exportReview,
  invalidateReview,
  runReviewAction,
  useReviewList,
  type ReviewActionOut,
} from "../../../api/adminReview";
import type { ApiFailure } from "../../../api/mutate";
import { AppLink } from "../../../lib/AppLink";
import { cn } from "../../../lib/utils";
import { NotFound, Forbidden } from "../../../routes/ErrorPage";
import { Checkbox } from "../../../widgets/Checkbox";
import { useDebouncedField } from "../../logs/useDebouncedField";
import {
  BUTTON_CLASS,
  EMPTY,
  LOAD_FAILED,
  PAGE_TITLE_SUFFIX,
  PAGER_BUTTON_CLASS,
  ROW_CLASS,
  ROW_OPEN_CLASS,
  SEARCH_DELAY_MS,
} from "../AdminListPage";
import { cellText, pageParams } from "../adminLogic";
import { ActionBar } from "./ActionBar";
import { ReviewFilters } from "./ReviewFilters";
import { doneWord, filterQuery, filtersOf, pruneToPage, resultLine, rowHref, toggleId } from "./reviewLogic";

// One review list of the admin panel at /admin-app/:slug/ (the assistant's questions and corrections, the MCP screens):
// its rows, a search box, filter selects, a tick column and the bulk action bar. The rows, columns, filters and actions
// come from the API; the search, the page and the filters live in the address (`?q=`, `?page=`, `?f.<name>=`). A filter
// or search change goes back to page 1 and clears the ticks. The rule of the house list is UI_RULES.md section 4e; the
// bulk actions are section 4 («Bulk actions on a list»).
// The house forbidden line (the same text as routes/ErrorPage.tsx and the recruitment and reports pop-ups).
const FORBIDDEN_TEXT = "Энэ хуудсыг үзэх эрх танд олгогдоогүй байна. Хэрэв хэрэгтэй бол системийн админд хандана уу.";
const FAILED_TEXT = "Үйлдэл амжилтгүй боллоо.";
const TICK_LABEL = "Сонгох";
const LINK_TARGET = "inline-flex min-h-11 items-center text-violet-700 hover:underline";
const DIMMED = "text-slate-400 line-through";
// The slugs whose list has an add link in its header, with the address of their add form and the button's text.
const ADD_LINKS: Record<string, { to: string; label: string }> = {
  "help-examples": { to: "/admin-app/help-examples/new/", label: "Нэмэх" },
  "mcp-tokens": { to: "/admin-app/mcp-tokens/new/", label: "Токен үүсгэх" },
};

// Optional, for a list that needs a notice above it (the token list's plan notice) or hides its add link. Both default
// to the plain list, so no other review list changes.
export interface ReviewListPageProps {
  notice?: ReactNode;
  addAllowed?: boolean;
  // When true and the list has no rows at all (total 0, no search, no filter applied), only the title and the notice
  // show: no search box, filter, action bar, table or empty line. A list with rows, or a search that matched nothing,
  // keeps its controls.
  hideControlsWhenEmpty?: boolean;
}

type Note = { text: string; isError: boolean };
const NO_NOTE: Note = { text: "", isError: false };

// The text of a failed action: the house forbidden line for a 403, the refusal's own text for a 422, else a plain line.
function failureText(error: unknown): string {
  const failure = error as Partial<ApiFailure>;
  if (failure.status === 403) return FORBIDDEN_TEXT;
  if (failure.formErrors && failure.formErrors.length > 0) return failure.formErrors.join(" ");
  return FAILED_TEXT;
}

export function ReviewListPage({ notice, addAllowed = true, hideControlsWhenEmpty = false }: ReviewListPageProps = {}) {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [search, setSearch] = useSearchParams();
  const { q, page } = pageParams(search);
  const filters = filtersOf(search);
  const query = useReviewList(slug, { q, page, filters });
  const view = query.data;

  // The ticks belong to one state of the list (slug, search, page, filters). A different state has none, and a change
  // clears them outright, so a tick never survives a page or filter change.
  const scope = `${slug}\n${q}\n${page}\n${filterQuery(filters)}`;
  const [ticks, setTicks] = useState<{ scope: string; ids: Set<number> }>({ scope: "", ids: new Set() });
  const ticked = ticks.scope === scope && view ? pruneToPage(ticks.ids, view.rows) : new Set<number>();
  const [asking, setAsking] = useState<ReviewActionOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(NO_NOTE);

  // The search box shows what was typed and sends it SEARCH_DELAY_MS after the last keystroke, or at once on Enter.
  const [typed, setTyped, flush] = useDebouncedField(
    q,
    (next) => {
      resetState();
      setSearch(
        (prev) => {
          const params = new URLSearchParams(prev);
          if (next === "") params.delete("q");
          else params.set("q", next);
          params.delete("page");
          return params;
        },
        { replace: true },
      );
    },
    SEARCH_DELAY_MS,
  );

  // The page's title, as the other admin pages set it; the previous title comes back on leave.
  const label = view?.label;
  useEffect(() => {
    if (label === undefined) return;
    const previous = document.title;
    document.title = label + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [label]);

  // A user without the right is refused on the first request, and an unknown list is not found (as the other pages).
  if (query.isError && view === undefined) {
    const status = (query.error as { status?: number } | null)?.status;
    if (status === 403) return <Forbidden />;
    if (status === 404) return <NotFound />;
  }

  function resetState() {
    setTicks({ scope: "", ids: new Set() });
    setAsking(null);
    setNote(NO_NOTE);
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    flush();
  }

  function setFilter(name: string, value: string) {
    resetState();
    setSearch(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (value === "") params.delete(`f.${name}`);
        else params.set(`f.${name}`, value);
        params.delete("page");
        return params;
      },
      { replace: false },
    );
  }

  function goToPage(next: number) {
    resetState();
    setSearch(
      (prev) => {
        const params = new URLSearchParams(prev);
        if (next <= 1) params.delete("page");
        else params.set("page", String(next));
        return params;
      },
      { replace: false },
    );
  }

  function toggle(id: number) {
    setNote(NO_NOTE);
    setTicks({ scope, ids: toggleId(ticked, id) });
  }

  // One action on the ticked rows. Export saves a file; the others answer the counts, which the result line shows, and
  // the lists and the home are refreshed. A refusal shows its text and changes nothing on the page.
  async function run(action: ReviewActionOut) {
    setAsking(null);
    setBusy(true);
    const ids = [...ticked];
    try {
      if (action.name === "export") {
        await exportReview(slug, ids, queryClient);
        setNote(NO_NOTE);
      } else {
        const result = await runReviewAction(slug, action.name, ids, queryClient);
        setNote({ text: resultLine(doneWord(action.name, action.label), result), isError: false });
        setTicks({ scope: "", ids: new Set() });
        await invalidateReview(queryClient, slug);
      }
    } catch (error) {
      setNote({ text: failureText(error), isError: true });
    } finally {
      setBusy(false);
    }
  }

  function pick(action: ReviewActionOut) {
    setNote(NO_NOTE);
    if (action.confirm !== "") setAsking(action);
    else void run(action);
  }

  function answer(yes: boolean) {
    if (asking === null) return;
    if (yes) void run(asking);
    else setAsking(null);
  }

  // "No tokens at all": the answer is empty and nothing narrows it, so the empty result is the whole data.
  const bare =
    hideControlsWhenEmpty && view !== undefined && view.total === 0 && q === "" && Object.keys(filters).length === 0;
  const showList = view !== undefined && !bare;

  const actions = view?.actions ?? [];
  const selectable = actions.length > 0;
  // The correction form opens from a question (help-questions), and the list of examples has its own add (help-examples).
  const correctable = slug === "help-questions" && view?.can_add === true;
  const extraColumns = (selectable ? 1 : 0) + (correctable ? 1 : 0);

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold">{view?.label ?? ""}</h1>
        {view?.can_add && addAllowed && ADD_LINKS[slug] ? (
          <AppLink to={ADD_LINKS[slug].to} className={BUTTON_CLASS}>
            {ADD_LINKS[slug].label}
          </AppLink>
        ) : null}
      </div>
      {notice}

      {showList ? (
        <form method="get" className="mt-4" role="search" onSubmit={onSubmit}>
          <input
            type="search"
            name="q"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder="Хайх"
            aria-label="Хайх"
            autoComplete="off"
            className="min-h-11 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm md:max-w-md"
          />
        </form>
      ) : null}

      {showList ? <ReviewFilters filters={view.filters} values={filters} onChange={setFilter} /> : null}

      {query.isError ? (
        <p role="alert" className="mt-4 text-sm text-red-600">
          {LOAD_FAILED}
        </p>
      ) : null}

      {showList ? (
        <ActionBar actions={actions} count={ticked.size} asking={asking} busy={busy} onPick={pick} onAnswer={answer} />
      ) : null}

      {showList ? (
      <p role="status" className={cn("mt-3 min-h-5 text-sm", note.isError ? "text-red-600" : "text-slate-700")}>
        {note.text}
      </p>
      ) : null}

      {showList && (
        <>
          {/* The table scrolls inside its own box; the page itself never scrolls sideways (phone width 375 px). */}
          <div className="mt-2 overflow-x-auto rounded-xl border border-slate-200 bg-surface">
            <table className="w-full text-sm">
              <thead className="text-left text-slate-500">
                <tr>
                  {selectable ? (
                    <th className="w-12 px-4 py-2 font-normal">
                      <span className="sr-only">{TICK_LABEL}</span>
                    </th>
                  ) : null}
                  {view.columns.map((column) => (
                    <th key={column.name} className="px-4 py-2 font-normal">
                      {column.label}
                    </th>
                  ))}
                  {correctable ? (
                    <th className="px-4 py-2 font-normal">
                      <span className="sr-only">Засах</span>
                    </th>
                  ) : null}
                </tr>
              </thead>
              <tbody>
                {view.rows.map((row) => {
                  const href = rowHref(slug, row.id);
                  const openRow = href === null ? undefined : () => navigate(href);
                  const dimmed = row.flags.includes("inactive") || row.flags.includes("revoked");
                  return (
                    <tr
                      key={row.id}
                      tabIndex={openRow ? 0 : undefined}
                      className={cn(openRow ? ROW_OPEN_CLASS : ROW_CLASS, dimmed && DIMMED)}
                      onClick={openRow}
                      onKeyDown={
                        openRow
                          ? (event: KeyboardEvent<HTMLTableRowElement>) => {
                              if (event.target !== event.currentTarget) return;
                              if (event.key !== "Enter" && event.key !== " ") return;
                              event.preventDefault();
                              openRow();
                            }
                          : undefined
                      }
                    >
                      {selectable ? (
                        <td className="px-4 py-2" onClick={(event) => event.stopPropagation()}>
                          <Checkbox
                            checked={ticked.has(row.id)}
                            onChange={() => toggle(row.id)}
                            label=""
                            ariaLabel={TICK_LABEL}
                          />
                        </td>
                      ) : null}
                      {row.cells.map((cell, index) => {
                        const column = view.columns[index];
                        const shown = column ? cellText(column, cell) : cell;
                        return (
                          <td key={index} className="px-4 py-2">
                            {shown}
                          </td>
                        );
                      })}
                      {correctable ? (
                        <td className="px-4 py-2" onClick={(event) => event.stopPropagation()}>
                          <AppLink to={`/admin-app/help-examples/new/?source=${row.id}`} className={LINK_TARGET}>
                            Засах
                          </AppLink>
                        </td>
                      ) : null}
                    </tr>
                  );
                })}
                {view.rows.length === 0 ? (
                  <tr>
                    <td colSpan={view.columns.length + extraColumns} className="py-6 text-center text-slate-500">
                      {EMPTY}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          {view.pages > 1 ? (
            <nav className="mt-4 flex flex-wrap items-center gap-3" aria-label="Хуудаслалт">
              <button
                type="button"
                className={PAGER_BUTTON_CLASS}
                disabled={view.page <= 1}
                onClick={() => goToPage(view.page - 1)}
              >
                Өмнөх
              </button>
              <span className="text-sm text-slate-500">
                {view.page} / {view.pages}
              </span>
              <button
                type="button"
                className={PAGER_BUTTON_CLASS}
                disabled={view.page >= view.pages}
                onClick={() => goToPage(view.page + 1)}
              >
                Дараах
              </button>
            </nav>
          ) : null}
        </>
      )}
    </>
  );
}
