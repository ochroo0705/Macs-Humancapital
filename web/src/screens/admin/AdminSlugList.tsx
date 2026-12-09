import { useParams } from "react-router";
import { AdminListPage } from "./AdminListPage";
import { ReviewListPage } from "./review/ReviewListPage";
import { McpTokensListPage } from "./mcp/McpTokensListPage";

// The slugs that open the review list (screens/admin/review) instead of the generic list. Mirrors adminpanel/registry.py
// REVIEW: a new review model needs its REVIEW entry there and its slug here. help-examples is in both, because its
// list is the review list while its add and edit forms are their own routes.
export const REVIEW_SLUGS: readonly string[] = [
  "help-questions",
  "help-examples",
  "verified-queries",
  "saved-tables",
  "mcp-tokens",
  "mcp-calls",
];

// The list route /admin-app/:slug/ picks the review list for the review slugs, and the generic list for the others.
export function AdminSlugList() {
  const { slug = "" } = useParams();
  if (slug === "mcp-tokens") return <McpTokensListPage />;
  return REVIEW_SLUGS.includes(slug) ? <ReviewListPage /> : <AdminListPage />;
}
