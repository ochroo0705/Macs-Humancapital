import { expect, test, type Page } from "@playwright/test";
import { parity } from "./harness";

// Public employee self-form, step 6g: Django's page (employees/selfform/apply.html with app/static/js/selfform_apply.js)
// against the React entry apply.html (web/src/apply/ApplyApp.tsx) over /api/v1/apply. Both sides use the same address,
// /apply/<token>/, so the page is compared, not the server. No sign-in: the form is public.
//
// Read-only. The four steps are walked with «Дараах» only: person, education, family and contact, check and send. Nothing
// is typed, so neither side saves a draft (Django's autosave runs on input; React's sends only a changed form). «Илгээх»
// is never clicked, so no record is written. The result pages (unknown token, closed link) are compared at 1280 px only
// (light and dark), to keep the guesses against the unknown-token throttle (20 per 600 s per IP) low.
//
// Needs an OPEN invitation: PARITY_APPLY_TOKEN, made on the HR self-form page (/employees/self-forms/new/). The four-step
// case is skipped with a reason when it is unset. The closed case needs a link that is closed (submitted, revoked or
// expired): PARITY_APPLY_CLOSED_TOKEN, skipped with a reason when unset. The unknown-token case needs no setup.
//
// Compared at 1280 and 375 px, light and dark (harness defaults), by screenshot and focused element id after each step.
// Known differences are listed in EXPECTED_DIFFS.md under «Step 6g». Not run yet (no live servers in this session): the
// first run decides which of them stay.

const OPEN_TOKEN = process.env.PARITY_APPLY_TOKEN;
const CLOSED_TOKEN = process.env.PARITY_APPLY_CLOSED_TOKEN;
// Well-formed-looking but not an invitation on either side: both show the not-found page.
const UNKNOWN_TOKEN = "parity-unknown-0000000000000000";

const DESKTOP = [{ width: 1280, height: 800 }];
const NEXT = "Дараах";

// The page is shown: the title heading is there and the network is quiet (the form loads its values over the API on
// React; Django has them in the HTML already).
async function settled(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

// «Дараах» moves to the next step on both sides (Django shows the next section; React mounts it). Nothing is typed.
async function next(page: Page): Promise<void> {
  await page.getByRole("button", { name: NEXT, exact: true }).click();
  await page.waitForLoadState("networkidle");
}

// Case 1: the four steps of the open form. Step 1 is the person step (with the photo box), then each «Дараах» goes on:
// step 2 education, step 3 family and contact, step 4 the summary with the two ticks and «Илгээх» (never clicked).
test.describe("public self-form: open link, four steps", () => {
  test.skip(!OPEN_TOKEN, "PARITY_APPLY_TOKEN is not set: make an open invitation on /employees/self-forms/new/ and set it.");
  parity(
    "apply: four steps of an open link",
    `/apply/${OPEN_TOKEN ?? "unset"}/`,
    `/apply/${OPEN_TOKEN ?? "unset"}/`,
    [settled, next, next, next],
  );
});

// Case 2: a link that is closed (submitted, revoked, expired or confirmed): both sides show the closed page.
test.describe("public self-form: closed link", () => {
  test.skip(!CLOSED_TOKEN, "PARITY_APPLY_CLOSED_TOKEN is not set: use a link that is submitted, revoked or expired.");
  parity(
    "apply: closed page",
    `/apply/${CLOSED_TOKEN ?? "unset"}/`,
    `/apply/${CLOSED_TOKEN ?? "unset"}/`,
    [settled],
    { viewports: DESKTOP },
  );
});

// Case 3: a token that does not exist. Both sides answer with the same not-found page, with no hint of the token.
parity("apply: unknown token shows not found", `/apply/${UNKNOWN_TOKEN}/`, `/apply/${UNKNOWN_TOKEN}/`, [settled], {
  viewports: DESKTOP,
});
