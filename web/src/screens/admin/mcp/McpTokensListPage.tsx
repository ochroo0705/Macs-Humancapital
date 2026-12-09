import type { ReactNode } from "react";
import { useAdminMcpPlan } from "../../../api/adminMcp";
import { ReviewListPage } from "../review/ReviewListPage";
import { NotInPlanPanel } from "./NotInPlanPanel";

// The token list (/admin-app/mcp-tokens/) is the review list with the plan notice above it. When the customer's plan does
// not include AI холболт the notice shows and the issue action is hidden; the list, revoke and the call history stay
// usable. A plan read that fails shows the list as before (the server still refuses an issue). Only this slug uses it.
export function McpTokensListPage(): ReactNode {
  const plan = useAdminMcpPlan();
  const notInPlan = plan.data?.in_plan === false;
  return (
    <ReviewListPage
      notice={notInPlan ? <NotInPlanPanel /> : null}
      addAllowed={!notInPlan}
      hideControlsWhenEmpty={notInPlan}
    />
  );
}
