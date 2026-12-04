// One link of an assistant card. A pop-up link (open.kind "popup") is a button: it opens its pop-up through PalettePopups
// and keeps the panel open (palette.js: a pop-up is loaded over the page). Any other link is a same-site page link when its
// path passes isRelativePath: AppLink keeps a ported path in the SPA and sends any other path to Django. A page link closes
// the panel (onNavigate) only on a plain left click, as palette.js does. A path that fails the check, or a missing one, is
// the label as plain text, with no anchor. The label is always text, never HTML.
import type { MouseEvent, ReactNode } from "react";
import type { AssistantCardLink } from "../../api/assistant";
import type { PaletteOpenOut } from "../../api/palette";
import { AppLink } from "../../lib/AppLink";
import { usePalettePopups } from "../palette/PalettePopups";
import { isRelativePath } from "./safePath";

type CardLinkViewProps = {
  link: AssistantCardLink;
  className?: string;
  // Called when a page link is clicked (a plain left click only): the caller closes the panel. Pop-up links never call it.
  onNavigate?: () => void;
  // Replaces the label as the link's content (a person row draws its avatar and job inside the link). Text only.
  children?: ReactNode;
};

export function CardLinkView({ link, className, onNavigate, children }: CardLinkViewProps) {
  const open = link.open;
  const content = children ?? link.label;
  if (open?.kind === "popup") {
    return <PopupLink open={open} className={className}>{content}</PopupLink>;
  }
  if (isRelativePath(link.path)) {
    return (
      <AppLink
        to={link.path}
        className={className}
        onClick={(e: MouseEvent<HTMLAnchorElement>) => {
          if (isPlainLeftClick(e)) onNavigate?.();
        }}
      >
        {content}
      </AppLink>
    );
  }
  return <span className={className}>{content}</span>;
}

// A plain left click: the primary button, no modifier key, and nothing before us has prevented it. Only this click closes
// the panel on a page link (palette.js: Ctrl, Shift, Alt or a middle click opens a new tab and leaves the panel open).
function isPlainLeftClick(e: MouseEvent<HTMLElement>): boolean {
  return e.button === 0 && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && !e.defaultPrevented;
}

// Kept apart so a page link does not need the pop-up provider: the hook throws outside PalettePopups.
function PopupLink({ open, className, children }: { open: PaletteOpenOut; className?: string; children: ReactNode }) {
  const popups = usePalettePopups();
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        popups.open(open);
      }}
    >
      {children}
    </button>
  );
}
