import type { ReactNode } from "react";
import "./mock.css";

// A window frame around a product mockup: a thin chrome bar with three dots and a title, then the screen.
// The frame is one image to assistive technology; its label names it, and the mockup inside is decorative.
// decorative: false (the default) makes the frame one image. true is for a frame with working controls inside it,
// which must stay reachable, so it is a plain group and not an image.
export function DeviceFrame({
  children,
  label,
  decorative = false,
}: {
  children: ReactNode;
  label: string;
  decorative?: boolean;
}) {
  return (
    <div className="mock-frame" {...(decorative ? { role: "group", "aria-label": label } : { role: "img", "aria-label": label })}>
      <div className="mock-frame-chrome" aria-hidden="true">
        <span className="mock-dot" />
        <span className="mock-dot" />
        <span className="mock-dot" />
        <span className="mock-frame-title">{label}</span>
      </div>
      <div className="mock-frame-body">{children}</div>
    </div>
  );
}
