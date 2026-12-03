import { useState } from "react";
import { useNavigate } from "react-router";
import { useCloseTab, useNewTab, type WorkspaceTabRowOut } from "../../api/assistantWorkspace";
import { AppLink } from "../../lib/AppLink";
import { cn } from "../../lib/utils";
import { confirm } from "../../widgets/confirm";
import { CLOSE_OK, CLOSE_QUESTION, errorText, tabAddress } from "./TabMenu";

// Port of app/assistant/templates/assistant/_ws_tabs.html: one link per tab the viewer keeps (oldest first) in a strip
// that scrolls on its own. The current tab is joined to the panel below (violet top edge, aria-current="page"). Each tab
// has a «×» that closes it (confirm first, as the menu does), and «+ Шинэ» sits outside the strip. The count «N / max»
// shows from 15 tabs on. A refused write shows its line in an alert under the strip. Titles are React text: never HTML.
const TAB_COUNT_FROM = 15;

export function TabStrip({
  tabs,
  currentId,
  maxTabs,
}: {
  tabs: WorkspaceTabRowOut[];
  currentId: number | null;
  maxTabs: number;
}) {
  const navigate = useNavigate();
  const newTab = useNewTab();
  // The line for the last refused write (the limit, a failed close), shown under the strip until the next write.
  const [notice, setNotice] = useState<string | null>(null);

  async function addTab() {
    setNotice(null);
    try {
      const row = await newTab.mutateAsync();
      navigate(tabAddress(row.id));
    } catch (error) {
      setNotice(errorText(error));
    }
  }

  return (
    <div>
      <div className="flex items-end gap-2 border-b border-slate-200">
        <nav aria-label="Хүснэгтүүд" data-ws-tabs className="flex min-w-0 flex-1 items-end gap-1 overflow-x-auto [scrollbar-width:none]">
          {tabs.map((tab) => {
            const current = tab.id === currentId;
            return (
              <div
                key={tab.id}
                className={cn(
                  "group flex max-w-56 shrink-0 items-center rounded-t-lg border border-b-0",
                  current
                    ? "relative z-10 -mb-px border-slate-200 border-t-violet-600 border-t-2 bg-surface pb-px"
                    : "border-transparent hover:bg-slate-50",
                )}
              >
                <AppLink
                  to={`/assistant/workspace/${tab.id}/`}
                  title={tab.title}
                  aria-current={current ? "page" : undefined}
                  className={cn(
                    "min-w-0 flex-1 truncate py-2 pl-3 pr-1 text-sm max-sm:py-3",
                    current ? "font-semibold text-violet-700" : "text-slate-600",
                  )}
                >
                  {tab.title}
                </AppLink>
                <TabCloseButton tab={tab} currentId={currentId} onNotice={setNotice} />
              </div>
            );
          })}
        </nav>
        {tabs.length >= TAB_COUNT_FROM ? (
          <span className="shrink-0 pb-2.5 text-xs text-slate-500">{`${tabs.length} / ${maxTabs}`}</span>
        ) : null}
        <button
          type="button"
          aria-label="Шинэ хүснэгт"
          disabled={newTab.isPending}
          onClick={() => void addTab()}
          className="mb-1 inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-60 max-sm:min-h-11"
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" className="h-4 w-4 shrink-0">
            <path d="M12 5v14M5 12h14" />
          </svg>
          Шинэ
        </button>
      </div>
      {notice !== null ? (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {notice}
        </p>
      ) : null}
    </div>
  );
}

// The «×» of one tab. Its own component, because the close hook is per tab. Confirm first; then the server names the
// next tab (`next_id`), which is where the viewer goes.
function TabCloseButton({
  tab,
  currentId,
  onNotice,
}: {
  tab: WorkspaceTabRowOut;
  currentId: number | null;
  onNotice: (text: string | null) => void;
}) {
  const navigate = useNavigate();
  // The viewer moves on before the closed tab's cache is dropped, so nothing reads the closed tab again.
  const close = useCloseTab(tab.id, { onClosed: (out) => navigate(tabAddress(out.next_id)) });

  async function onClick() {
    onNotice(null);
    if (!(await confirm(CLOSE_QUESTION, { ok: CLOSE_OK }))) return;
    try {
      await close.mutateAsync(currentId);
    } catch (error) {
      onNotice(errorText(error));
    }
  }

  return (
    <button
      type="button"
      aria-label={`Хаах: ${tab.title}`}
      title="Хаах"
      disabled={close.isPending}
      onClick={() => void onClick()}
      className="mr-1.5 flex h-5 w-5 shrink-0 items-center justify-center rounded text-slate-400 hover:bg-slate-200 hover:text-slate-800 disabled:opacity-50 max-sm:h-8 max-sm:w-8"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" className="h-3 w-3">
        <path d="M6 6l12 12M18 6L6 18" />
      </svg>
    </button>
  );
}
