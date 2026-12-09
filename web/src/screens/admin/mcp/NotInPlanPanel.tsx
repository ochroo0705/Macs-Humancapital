import type { ReactNode } from "react";
import { AppLink } from "../../../lib/AppLink";

// The calm notice that a feature is not in the customer's plan (docs/UI_RULES.md §4k). It is an info tone, never an error.
// The wording below is a DRAFT in Mongolian, to be checked by a native speaker before release.
// The issue page passes backTo and gets the one link «Буцах»; the token list shows the notice alone (its actions are hidden).

const TITLE = "Таны багцад AI холболт ороогүй байна";
const BODY = "Энэ боломжийг нэмэх бол InfoSystems-тэй холбогдоно уу.";
const BACK = "Буцах";
const LINK = "inline-flex min-h-11 items-center text-violet-700 hover:underline";

export interface NotInPlanPanelProps {
  backTo?: string;
}

export function NotInPlanPanel({ backTo }: NotInPlanPanelProps): ReactNode {
  return (
    <section role="status" aria-labelledby="not-in-plan-title" className="mt-4 max-w-2xl rounded-lg bg-sky-50 p-3 text-sm text-sky-800">
      <h2 id="not-in-plan-title" className="font-semibold">
        {TITLE}
      </h2>
      <p className="mt-1">{BODY}</p>
      {backTo !== undefined ? (
        <AppLink to={backTo} className={LINK}>
          {BACK}
        </AppLink>
      ) : null}
    </section>
  );
}
