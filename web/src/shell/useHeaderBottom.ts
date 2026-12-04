import { useEffect, useState } from "react";

// The bottom edge of the app's header (it can wrap on a phone) plus a gap, in px: the offset for a sticky block that
// sits under the header. Measured again when the header resizes or the window does. Null until measured; the caller
// then uses its own fallback (a CSS variable default).
const GAP = 8;

export function useHeaderBottom(): number | null {
  const [top, setTop] = useState<number | null>(null);
  useEffect(() => {
    const header = document.querySelector<HTMLElement>("[data-app-header]");
    const measure = () => {
      const bottom = header ? Math.max(0, header.getBoundingClientRect().bottom) : 0;
      setTop(Math.round(bottom) + GAP);
    };
    measure();
    window.addEventListener("resize", measure);
    const observer = header && typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (header) observer?.observe(header);
    return () => {
      window.removeEventListener("resize", measure);
      observer?.disconnect();
    };
  }, []);
  return top;
}
