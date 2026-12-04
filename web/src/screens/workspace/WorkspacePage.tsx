import type { ReactNode, RefObject } from "react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { useWorkspaceChart, useWorkspaceList, useWorkspacePane, useWorkspaceTab } from "../../api/assistantWorkspace";
import { NotFound } from "../../routes/ErrorPage";
import { searchOf, viewOf, withSort, withView, type PaneSpec, type PaneView } from "./address";
import { ChartPane } from "./ChartPane";
import { ChatDock } from "./ChatDock";
import { ChatHistory } from "./ChatHistory";
import { Pager } from "./Pager";
import { PaneTable } from "./PaneTable";
import { TabMenu } from "./TabMenu";
import { TabStrip } from "./TabStrip";
import { TablePane, paneSpecOf } from "./TablePane";
import { ViewToggle } from "./ViewToggle";
import { useMainWidth } from "../../shell/mainWidth";
import { useDockSpace } from "./useDockSpace";

// Port of app/assistant/templates/assistant/workspace.html (the page frame, without the table, the chat form, the dock and
// the tab actions, which later steps add). `/assistant/workspace/` opens the newest tab; `/assistant/workspace/<pk>/` the
// given one. The table pane is the slot below the title: Task 8 fills it. Every text is React text, never HTML.
const DEFAULT_TITLE = "Асуулт, хүснэгт";
const MAIN_WIDTH = "max-w-none px-4 sm:px-6"; // the workspace is a full-width page (UI_RULES §4, as in workspace.html)
const PAGE_TITLE_SUFFIX = " · MACS Human Capital";
const NO_TAB_TEXT = "Хүснэгт алга. «Шинэ» дээр дарж эхлээрэй.";
const LOADING_TEXT = "Хүснэгт ачаалж байна…";
const CHAT_LOADING_TEXT = "Чат ачаалж байна…";
const CHAT_NO_TAB_TEXT = "Чат энд харагдана.";
const LOAD_FAILED = "Мэдээлэл ачаалж чадсангүй.";
const CHART_LOADING_TEXT = "График ачаалж байна…";

// A 404 answer: the workspace is off for the viewer, or the tab is not theirs or does not exist (the same answer).
function isMissing(error: unknown): boolean {
  return (error as { status?: number } | null)?.status === 404;
}

// The table pane's slot (#ws-table-pane, aria-label «Хүснэгт»). Its children are what the pane shows. `busy` dims the
// rows and marks the pane busy while a new address loads (the old rows stay drawn, so focus and open pickers survive).
export function TablePaneSlot({
  children,
  busy = false,
  slotRef,
}: {
  children?: ReactNode;
  busy?: boolean;
  slotRef?: RefObject<HTMLElement | null>;
}) {
  return (
    <section
      ref={slotRef}
      id="ws-table-pane"
      aria-label="Хүснэгт"
      aria-busy={busy}
      className={busy ? "min-w-0 p-4 opacity-60 transition-opacity" : "min-w-0 p-4 transition-opacity"}
    >
      {children}
    </section>
  );
}

export function WorkspacePage() {
  useMainWidth(MAIN_WIDTH);
  const { pk } = useParams();
  const { search } = useLocation();
  const navigate = useNavigate();

  // A pk that is not a number is not a tab: the not-found page, as the other screens do.
  const badPk = pk !== undefined && !/^\d+$/.test(pk);

  const list = useWorkspaceList();
  // The bare address opens the newest tab; the list says which one that is.
  const tabId: number | null = badPk ? null : pk !== undefined ? Number(pk) : (list.data?.newest_id ?? null);
  const tab = useWorkspaceTab(tabId);
  // The pane is read with the address verbatim (location.search), so the server reads exactly what the viewer sees.
  const pane = useWorkspacePane(tabId ?? 0, search, tabId !== null);
  // The view is part of the address: "chart" (the default) or "table" (view=table). The chart is read only for the chart
  // view of a tab whose pane says it has one.
  const view: PaneView = viewOf(search);
  const chart = useWorkspaceChart(tabId ?? 0, tabId !== null && pane.data?.has_chart === true && view === "chart");

  // The bare address needs the list to know which tab to open; with a pk the list only feeds the strip.
  const listNeeded = pk === undefined;
  // The title is known once the tab is read, or from its row in the list (the same title Django shows). Until then the
  // heading shows the loading text, never the default title, and the document title is left alone.
  const listRow = tabId === null ? undefined : list.data?.tabs.find((row) => row.id === tabId);
  const knownTitle: string | null = tabId === null ? DEFAULT_TITLE : (tab.data?.title ?? listRow?.title ?? null);

  // The page's title, as the other screens set it; the previous title comes back on leave.
  useEffect(() => {
    if (knownTitle === null) return;
    const previous = document.title;
    document.title = knownTitle + PAGE_TITLE_SUFFIX;
    return () => {
      document.title = previous;
    };
  }, [knownTitle]);

  // A failed list does not block an open tab: the strip is then empty and the tab and its pane still render.
  const failed = (listNeeded && list.isError) || (tabId !== null && (tab.isError || pane.isError));

  let paneText: string | null = null;
  if (failed) paneText = LOAD_FAILED;
  else if (listNeeded && list.isPending) paneText = LOADING_TEXT;
  else if (tabId === null) paneText = NO_TAB_TEXT;
  else if (tab.isPending || pane.isPending) paneText = LOADING_TEXT;

  // The pane to draw: only once it is read and no status line stands in for it.
  const table = paneText === null && tabId !== null && pane.data ? pane.data : null;

  // The chat panel: the history once the tab is read; a waiting or no-tab line otherwise (nothing after a failed read).
  let chatText: string | null = null;
  if (tabId === null) chatText = CHAT_NO_TAB_TEXT;
  else if (!tab.data && !tab.isError) chatText = CHAT_LOADING_TEXT;

  // Every control that rebuilds the table address (sort, filter, columns, group, page, clear) keeps view=table; the chart is
  // the default view, so the address of the chart view has none. Django drops it here (see the Task 5 report).
  const tableAddress = (spec: PaneSpec, page: number): string => {
    const query = searchOf(spec, page);
    return "?" + (view === "table" ? withView(query, "table") : query);
  };
  const onView = (next: PaneView) => {
    const query = withView(search, next);
    navigate({ search: query ? "?" + query : "" });
  };
  const toggle = <ViewToggle view={view} onView={onView} />;
  // The chart read decides the chart view: a tab whose chart says it has none shows the table with no toggle.
  const chartRefused = view === "chart" && chart.data?.has_chart === false;
  const showToggle = table !== null && table.has_chart && !chartRefused;
  const inChartView = table !== null && table.has_chart && view === "chart" && !chartRefused;
  // The table's frame is mounted unless the chart is drawn or a status line stands in for the table.
  const frameMounted = table !== null && !inChartView;

  // The chat dock. `expanded` is page state (the history toggle, Task 9), collapsed again when the tab changes (the state
  // is kept per tab, so the reset is in the render and no frame shows the old state). The space under the table follows
  // the dock and the table's frame, or the table slot when no frame is drawn (the chart view), and is refitted whenever
  // the table is read again or its frame is mounted or unmounted.
  const [expanded, setExpanded] = useState(false);
  const [expandedTab, setExpandedTab] = useState(tabId);
  if (expandedTab !== tabId) {
    setExpandedTab(tabId);
    setExpanded(false);
  }
  const dockRef = useRef<HTMLElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const slotRef = useRef<HTMLElement>(null);
  const { refit } = useDockSpace(dockRef, frameRef, slotRef);
  // Refitted when the table's data changes and when its frame is mounted or unmounted (a toggle between the chart and the
  // table mounts a new frame while the pane data stays the same object).
  useEffect(() => {
    refit();
  }, [pane.data, refit, frameMounted]);

  if (badPk || (listNeeded && isMissing(list.error)) || isMissing(tab.error) || isMissing(pane.error)) {
    return <NotFound />;
  }

  return (
    <div className="flex flex-col gap-4" data-testid="workspace-page">
      <TabStrip tabs={list.data?.tabs ?? []} currentId={tabId} maxTabs={list.data?.max_tabs ?? 0} />
      <div className="rounded-b-lg border border-t-0 border-slate-200 bg-surface">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 pt-4">
          <h1 className="min-w-0 truncate text-xl font-semibold" title={knownTitle ?? undefined}>
            {knownTitle ?? LOADING_TEXT}
          </h1>
          {tab.data && tabId !== null ? <TabMenu tab={{ id: tabId, title: tab.data.title }} /> : null}
        </div>
        <TablePaneSlot busy={pane.isFetching} slotRef={slotRef}>
          {paneText !== null ? <p className="py-6 text-center text-slate-500">{paneText}</p> : null}
          {inChartView && chart.data ? (
            <div className="space-y-3 text-sm">
              {chart.data.status_line ? (
                <p role="status" className="rounded-lg bg-amber-50 p-2 text-amber-800">
                  {chart.data.status_line}
                </p>
              ) : null}
              {toggle}
              {chart.isError ? (
                <p className="py-6 text-center text-slate-500">{LOAD_FAILED}</p>
              ) : (
                <ChartPane chart={chart.data} />
              )}
            </div>
          ) : null}
          {inChartView && !chart.data ? (
            <div className="space-y-3 text-sm">
              {toggle}
              <p className="py-6 text-center text-slate-500">{chart.isError ? LOAD_FAILED : CHART_LOADING_TEXT}</p>
            </div>
          ) : null}
          {table !== null && tabId !== null && !inChartView ? (
            <TablePane
              pane={table}
              search={search}
              pk={tabId}
              kind="ws"
              tab={tab.data ? { id: tabId, title: tab.data.title } : undefined}
              toggle={showToggle ? toggle : undefined}
              onSearch={(spec) => navigate({ search: tableAddress(spec, 0) })}
            >
              <PaneTable
                pane={table}
                frameRef={frameRef}
                onSort={(column) => navigate({ search: tableAddress(withSort(paneSpecOf(table.spec), column), 0) })}
              />
              <Pager pane={table} onPage={(page) => navigate({ search: tableAddress(paneSpecOf(table.spec), page) })} />
            </TablePane>
          ) : null}
        </TablePaneSlot>
      </div>
      <ChatDock expanded={expanded} onLayout={refit} dockRef={dockRef}>
        {tab.data && tabId !== null ? (
          <ChatHistory
            key={tabId}
            chat={tab.data.chat}
            tab={{ id: tabId }}
            expanded={expanded}
            onToggleExpanded={() => setExpanded((value) => !value)}
          />
        ) : null}
        {chatText !== null ? <p className="text-slate-500">{chatText}</p> : null}
      </ChatDock>
    </div>
  );
}
