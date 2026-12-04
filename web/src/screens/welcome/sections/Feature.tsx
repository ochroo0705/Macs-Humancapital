import type { ReactNode } from "react";
import "./feature.css";

interface Props {
  id: string;
  tone: "light" | "dark";
  title: string;
  lead: string;
  points: readonly string[];
  // The picture beside the text. true puts it on the left from 900px up, so neighbouring sections alternate.
  flip?: boolean;
  children: ReactNode;
}

// One "what is specific to us" section: the title, a lead and short points on one side, a picture of the screen on
// the other. Static markup, no script of its own; a picture may be interactive. Stacked on phones, text first.
export function Feature({ id, tone, title, lead, points, flip = false, children }: Props) {
  return (
    <section id={id} data-tone={tone} className="w-feature">
      <div className={flip ? "w-container w-feature-inner w-feature-inner--flip" : "w-container w-feature-inner"}>
        <div className="w-feature-text">
          <h2 className="w-feature-title">{title}</h2>
          <p className="w-feature-lead">{lead}</p>
          <ul className="w-feature-points">
            {points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </div>
        <div className="w-feature-visual">{children}</div>
      </div>
    </section>
  );
}
