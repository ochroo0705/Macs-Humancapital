import { describe, expect, it } from "vitest";
import { portedManifest } from "../../vite-plugin-ported";
import { isPorted, PORTED } from "./ported";

describe("portedManifest", () => {
  it("returns the regex sources as strings", () => {
    expect(portedManifest([/^\/a\/$/, /^\/b\/\d+\/$/])).toEqual(["^\\/a\\/$", "^\\/b\\/\\d+\\/$"]);
  });

  it("throws for a regex with flags", () => {
    expect(() => portedManifest([/x/i])).toThrow(Error);
  });

  it("throws for a named group, which Python reads differently", () => {
    expect(() => portedManifest([/(?<id>\d+)/])).toThrow(Error);
  });

  it("serves /welcome from the React app", () => {
    expect(isPorted("/welcome")).toBe(true);
    expect(isPorted("/welcome/")).toBe(true);
  });

  it("serves the React login page at /login, with or without its next query", () => {
    expect(isPorted("/login")).toBe(true);
    expect(isPorted("/login?next=%2Freports")).toBe(true);
  });

  it("serves the three lists pages but not the Django quick-add address", () => {
    expect(isPorted("/lists/")).toBe(true);
    expect(isPorted("/lists/meaning/")).toBe(true);
    expect(isPorted("/lists/bank/")).toBe(true);
    expect(isPorted("/lists/bank/quick/")).toBe(false);
  });

  it("serves the My saved page (/me/saved/) from the React app but not an address under it", () => {
    expect(isPorted("/me/saved/")).toBe(true);
    expect(isPorted("/me/saved/1/")).toBe(false);
  });

  it("serves the people list address (a redirect to the staff-list report), but not an address under it", () => {
    expect(isPorted("/employees/")).toBe(true);
    expect(isPorted("/employees/?department=7")).toBe(true);
    expect(isPorted("/employees/import/")).toBe(true);
    expect(isPorted("/employees/12/edit/")).toBe(false);
  });

  it("serves /checklists/mine/ from the React app but not a checklist task action", () => {
    expect(isPorted("/checklists/mine/")).toBe(true);
    expect(isPorted("/checklists/task/1/tick/")).toBe(false);
  });

  it("serves the leave list (with its filters) from the React app but not the leave pop-ups and other leave pages", () => {
    expect(isPorted("/leave/")).toBe(true);
    expect(isPorted("/leave/?status=all")).toBe(true);
    expect(isPorted("/leave/new/")).toBe(false);
    expect(isPorted("/leave/1/edit/")).toBe(false);
  });

  it("serves the leave balances, calendar, holidays and settings pages, with or without a query", () => {
    for (const path of ["/leave/balances/", "/leave/calendar/", "/leave/holidays/", "/leave/settings/"]) {
      expect(isPorted(path)).toBe(true);
      expect(isPorted(`${path}?year=2026`)).toBe(true);
    }
  });

  it("does not serve the leave settings type pop-ups, which stay Django-only", () => {
    expect(isPorted("/leave/settings/type/")).toBe(false);
    expect(isPorted("/leave/settings/type/5/")).toBe(false);
    expect(isPorted("/leave/settings/type/5/delete/")).toBe(false);
  });

  it("serves the leave requests list from the React app, with or without its filters, but not the request sub-pages", () => {
    expect(isPorted("/leave/requests/")).toBe(true);
    expect(isPorted("/leave/requests/?tab=all")).toBe(true);
    expect(isPorted("/leave/requests/new/")).toBe(false);
    expect(isPorted("/leave/requests/5/")).toBe(false);
    expect(isPorted("/leave/requests/check/")).toBe(false);
  });

  it("serves the vacancy list, a vacancy page, a candidate page and the purge page, with or without a query", () => {
    const paths = ["/recruitment/", "/recruitment/vacancies/5/", "/recruitment/candidates/5/", "/recruitment/purge/"];
    for (const path of paths) {
      expect(isPorted(path)).toBe(true);
      expect(isPorted(`${path}?status=all`)).toBe(true);
    }
  });

  it("does not serve the recruitment pop-ups and fragments, which stay Django-only", () => {
    for (const path of [
      "/recruitment/vacancies/add/",
      "/recruitment/vacancies/slot-line/",
      "/recruitment/vacancies/5/edit/",
      "/recruitment/vacancies/5/candidates/add/",
      "/recruitment/candidates/5/convert/",
      "/recruitment/candidates/5/move/",
      "/recruitment/files/5/",
    ]) {
      expect(isPorted(path)).toBe(false);
    }
  });

  it("serves the report catalogue, with or without a query", () => {
    expect(isPorted("/reports/")).toBe(true);
    expect(isPorted("/reports/?q=a")).toBe(true);
  });

  it("serves the React report page of every key, with or without its address", () => {
    expect(isPorted("/reports/staff-list/")).toBe(true);
    expect(isPorted("/reports/staff-list/?x=1")).toBe(true);
    expect(isPorted("/reports/absence-totals/?year=2026&sort=-name")).toBe(true);
  });

  it("does not serve the report sub-pages, the Django fragments or the editor endpoints under /reports/", () => {
    for (const path of [
      "/reports/staff-list/columns/",
      "/reports/staff-list/rules/",
      "/reports/staff-list/format/",
      "/reports/staff-list/excel/",
      "/reports/staff-list/selected/csv/",
      "/reports/staff-list/views/new/",
      "/reports/views/5/",
      "/reports/cell/",
      "/reports/row-cell/",
      "/reports/correct/",
      "/reports/cells/",
    ]) {
      expect(isPorted(path)).toBe(false);
    }
  });

  it("serves the print page of every report key, with or without its address, but not the report page or its sub-pages", () => {
    expect(isPorted("/reports/staff-list/print/")).toBe(true);
    expect(isPorted("/reports/staff-list/print/?sel=abc123")).toBe(true);
    expect(isPorted("/reports/staff-list/print/?year=2026&sort=-id")).toBe(true);
    expect(isPorted("/reports/staff-list/excel/")).toBe(false);
    expect(isPorted("/reports/staff-list/print/excel/")).toBe(false);
  });

  it("serves the workspace tab page and the saved-table list and page (step 6e), with or without a query", () => {
    for (const path of ["/assistant/workspace/", "/assistant/workspace/3/", "/assistant/saved/", "/assistant/saved/3/"]) {
      expect(isPorted(path)).toBe(true);
      expect(isPorted(`${path}?page=1&sort=-id`)).toBe(true);
    }
  });

  it("does not serve the Django-only workspace actions under the same prefix", () => {
    for (const path of [
      "/assistant/workspace/new/",
      "/assistant/workspace/open/5/",
      "/assistant/workspace/3/rename/",
      "/assistant/workspace/3/close/",
      "/assistant/workspace/3/chat/",
      "/assistant/workspace/3/ask/",
      "/assistant/workspace/3/undo/",
      "/assistant/workspace/3/table/",
      "/assistant/workspace/3/save/",
      "/assistant/saved/3/delete/",
      "/assistant/saved/3/table/",
    ]) {
      expect(isPorted(path)).toBe(false);
    }
  });

  it("serves the print page of a workspace tab and of a saved table, with or without an address", () => {
    expect(isPorted("/assistant/workspace/3/print/")).toBe(true);
    expect(isPorted("/assistant/workspace/3/print/?page=0&sort=-id")).toBe(true);
    expect(isPorted("/assistant/saved/3/print/")).toBe(true);
    expect(isPorted("/assistant/saved/3/print/?f=x")).toBe(true);
  });

  it("does not serve the workspace and saved-table outputs, the pages behind them, or the print path without an id", () => {
    for (const path of [
      "/assistant/workspace/3/excel/",
      "/assistant/workspace/tabs/3/print/",
      "/assistant/workspace/3/copy/",
      "/assistant/saved/3/excel/",
      "/assistant/saved/3/print/x/",
      "/assistant/workspace/print/",
      "/assistant/saved/print/",
    ]) {
      expect(isPorted(path)).toBe(false);
    }
  });

  it("serves the staff import upload page and the map, preview and result pages of a draft (step 6f)", () => {
    const draft = "3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f";
    expect(isPorted("/employees/import/")).toBe(true);
    expect(isPorted("/employees/import/?x=1")).toBe(true);
    for (const step of ["map", "preview", "result"]) {
      expect(isPorted(`/employees/import/${draft}/${step}/`)).toBe(true);
    }
  });

  it("does not serve the staff import run, the template download, the rejected rows or a non-uuid draft id", () => {
    const draft = "3f2a9c1e-5b7d-4e8a-9c0d-1a2b3c4d5e6f";
    expect(isPorted(`/employees/import/${draft}/run/`)).toBe(false);
    expect(isPorted("/employees/import/template.xlsx")).toBe(false);
    expect(isPorted(`/employees/import/${draft}/rejected.xlsx`)).toBe(false);
    expect(isPorted("/employees/import/x/map/")).toBe(false);
  });

  it("serves the admin frame: the home, a list, a new form and an edit form", () => {
    expect(isPorted("/admin-app/")).toBe(true);
    expect(isPorted("/admin-app/demo-request/")).toBe(true);
    expect(isPorted("/admin-app/demo-request/new/")).toBe(true);
    expect(isPorted("/admin-app/demo-request/12/")).toBe(true);
  });

  it("serves the users and roles pages of the admin frame (step 7b): the list, the new and edit forms", () => {
    for (const path of [
      "/admin-app/users/",
      "/admin-app/users/new/",
      "/admin-app/users/12/",
      "/admin-app/roles/",
      "/admin-app/roles/new/",
      "/admin-app/roles/3/",
    ]) {
      expect(isPorted(path)).toBe(true);
    }
  });

  it("serves the company settings page of the admin frame (step 7c), with or without a trailing query", () => {
    expect(isPorted("/admin-app/company/")).toBe(true);
    expect(isPorted("/admin-app/company/?x=1")).toBe(true);
  });

  it("serves the assistant and MCP admin pages (step 7d): the settings, the review list, the help example forms and the token form", () => {
    for (const path of [
      "/admin-app/assistant-settings/",
      "/admin-app/verified-queries/",
      "/admin-app/help-examples/new/",
      "/admin-app/help-examples/12/",
      "/admin-app/mcp-tokens/new/",
    ]) {
      expect(isPorted(path)).toBe(true);
    }
  });

  it("serves the checklist template pages and the department and position lists (step 7e)", () => {
    for (const path of ["/admin-app/checklist-templates/", "/admin-app/departments/", "/admin-app/positions/"]) {
      expect(isPorted(path)).toBe(true);
    }
  });

  it("serves the order template list and editor pages (step 7f), with the editor's numeric pk", () => {
    for (const path of ["/admin-app/order-templates/", "/admin-app/order-templates/3/"]) {
      expect(isPorted(path)).toBe(true);
    }
  });

  it("does not serve the Django admin, which stays Django", () => {
    expect(isPorted("/admin/")).toBe(false);
  });

  it("maps the real PORTED list one to one", () => {
    expect(portedManifest(PORTED).length).toBe(PORTED.length);
  });
});
