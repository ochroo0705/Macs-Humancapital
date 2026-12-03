import { usePalettePanel } from "./palette/PalettePanelContext";
import { useMeta } from "./useMeta";

// The floating «Асуух» button (base.html line 82, palette.js). It shows only when the assistant is on for the user
// (meta.assistant_enabled). A click toggles the assistant panel through the panel context, the same as the top-bar
// button. It stays visible while the panel is open (palette.js does not hide it); aria-expanded follows the panel.
export function AssistantFab() {
  const { data: meta } = useMeta();
  const panel = usePalettePanel();
  if (meta?.assistant_enabled !== true) return null;

  return (
    <button
      type="button"
      data-assistant-fab
      aria-label="Асуух"
      aria-controls="assistant-panel"
      aria-expanded={panel.isOpen}
      onClick={() => panel.toggle()}
      className="fixed bottom-4 right-4 z-40 rounded-lg bg-violet-600 px-4 py-2.5 text-sm font-medium text-white shadow-lg hover:bg-violet-700 max-sm:min-h-11 print:hidden"
    >
      Асуух
    </button>
  );
}
