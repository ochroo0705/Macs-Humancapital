// Paths the React app serves itself. Every other path is still served by Django, so a link to it is a full page load.
export const PORTED: RegExp[] = [
  /^\/$/,
  /^\/employees\/today\/$/,
  // The people list: a redirect to the staff-list report (App.tsx PeopleListRedirect).
  /^\/employees\/$/,
  /^\/employees\/\d+\/$/,
  /^\/employees\/company\/$/,
  /^\/employees\/orders\/$/,
  /^\/employees\/orders\/print\/$/,
  /^\/employees\/new\/$/,
  /^\/me\/$/,
  // The My saved page (Миний хадгалсан): the viewer's own saved tables and report views, at /me/saved/ only.
  /^\/me\/saved\/$/,
  // The sign-in page (step P3 task 6). Without a trailing slash: Django's /login/ stays Django's page.
  /^\/login$/,
  /^\/password\/change$/,
  /^\/welcome\/?$/,
  /^\/employees\/slots\/$/,
  /^\/employees\/self-forms\/$/,
  /^\/employees\/self-forms\/\d+\/$/,
  /^\/logs\/$/,
  /^\/logs\/system\/$/,
  /^\/lists\/$/,
  /^\/lists\/meaning\/$/,
  /^\/lists\/[^/]+\/$/,
  /^\/checklists\/mine\/$/,
  /^\/leave\/$/,
  /^\/leave\/requests\/$/,
  /^\/leave\/balances\/$/,
  /^\/leave\/calendar\/$/,
  /^\/leave\/holidays\/$/,
  /^\/leave\/settings\/$/,
  /^\/recruitment\/$/,
  /^\/recruitment\/vacancies\/\d+\/$/,
  /^\/recruitment\/candidates\/\d+\/$/,
  /^\/recruitment\/purge\/$/,
  /^\/reports\/$/,
  /^\/reports\/[^/]+\/print\/$/,
  // The report page of every key, but not the four editor endpoints Django serves under /reports/ (reports/urls.py, which
  // are matched before <slug:key>/): cell, row-cell, correct, cells.
  /^\/reports\/(?!(?:cell|row-cell|correct|cells)\/$)[^/]+\/$/,
  // The print pages of a workspace tab and of a saved table (step 6d).
  /^\/assistant\/workspace\/\d+\/print\/$/,
  /^\/assistant\/saved\/\d+\/print\/$/,
  // The workspace pages (step 6e): the tab page and the saved-table list and page, with or without a query. The
  // Django-only actions under the same prefix (workspace/new/, workspace/open/<id>/, the tab POSTs) are not listed.
  /^\/assistant\/workspace\/$/,
  /^\/assistant\/workspace\/\d+\/$/,
  /^\/assistant\/saved\/$/,
  /^\/assistant\/saved\/\d+\/$/,
  // The staff import wizard (step 6f): the upload page, then the map, preview and result pages of a draft (uuid). The run
  // (run/), the template download (template.xlsx) and the rejected-rows file (rejected.xlsx) stay Django's: the React
  // pages call them as API requests, so they are not page addresses here.
  /^\/employees\/import\/$/,
  /^\/employees\/import\/[0-9a-f-]{36}\/(?:map|preview|result)\/$/,
  // The admin frame (step 7a): the home, a model's list, its new form and its edit form. The Django admin was removed
  // in P4; a model the frame does not cover has no route here.
  /^\/admin-app\/$/,
  /^\/admin-app\/[^/]+\/$/,
  /^\/admin-app\/[^/]+\/new\/$/,
  /^\/admin-app\/[^/]+\/\d+\/$/,
];

// True when the path (without query string or hash) is served by the React app.
export function isPorted(path: string): boolean {
  const pathname = path.split(/[?#]/)[0];
  return PORTED.some((pattern) => pattern.test(pathname));
}
