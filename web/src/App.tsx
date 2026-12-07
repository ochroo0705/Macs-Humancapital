import { lazy, Suspense, useEffect } from "react";
import { Route, Routes, useLocation } from "react-router";
import { AppShell } from "./shell/AppShell";
import { RequireAuth } from "./shell/RequireAuth";
import LoginPage from "./routes/LoginPage";
import PasswordChangePage from "./routes/PasswordChangePage";
import { AppErrorBoundary, NotFound } from "./routes/ErrorPage";
import { MePage } from "./screens/me/MePage";
import { MySavedPage } from "./screens/me/MySavedPage";
import { TodayPage } from "./screens/today/TodayPage";
import { EmployeePage } from "./screens/employee/EmployeePage";
import { CompanyPage } from "./screens/company/CompanyPage";
import { OrdersPage } from "./screens/orders/OrdersPage";
import { OrdersPrintPage } from "./screens/orders/OrdersPrintPage";
import { HirePage } from "./screens/hire/HirePage";
import { SlotsPage } from "./screens/slots/SlotsPage";
import { LeavePage } from "./screens/leave/LeavePage";
import { LeaveRequestsPage } from "./screens/leaveRequests/LeaveRequestsPage";
import { LeaveBalancesPage } from "./screens/leaveBalances/LeaveBalancesPage";
import { LeaveCalendarPage } from "./screens/leaveCalendar/LeaveCalendarPage";
import { LeaveHolidaysPage } from "./screens/leaveHolidays/LeaveHolidaysPage";
import { LeaveSettingsPage } from "./screens/leaveSettings/LeaveSettingsPage";
import { ListsIndexPage } from "./screens/lists/ListsIndexPage";
import { ListPage } from "./screens/lists/ListPage";
import { MeaningPage } from "./screens/lists/MeaningPage";
import { SelfFormListPage } from "./screens/selfforms/SelfFormListPage";
import { SelfFormShowPage } from "./screens/selfforms/SelfFormShowPage";
import { EmployeeLogPage } from "./screens/logs/EmployeeLogPage";
import { MinePage } from "./screens/checklists/MinePage";
import { SystemLogPage } from "./screens/logs/SystemLogPage";
import { VacanciesPage } from "./screens/recruitment/VacanciesPage";
import { VacancyPage } from "./screens/recruitment/VacancyPage";
import { CandidatePage } from "./screens/recruitment/CandidatePage";
import { PurgePage } from "./screens/recruitment/PurgePage";
import { CataloguePage } from "./screens/reports/CataloguePage";
import { ReportPage } from "./screens/reports/ReportPage";
import { ReportPrintPage } from "./screens/reports/ReportPrintPage";
import { PrintPage } from "./screens/workspace/PrintPage";
import { WorkspacePage } from "./screens/workspace/WorkspacePage";
import { SavedListPage } from "./screens/workspace/saved/SavedListPage";
import { SavedPage } from "./screens/workspace/saved/SavedPage";
import { UploadPage } from "./screens/staffImport/UploadPage";
import { MapPage } from "./screens/staffImport/MapPage";
import { PreviewPage } from "./screens/staffImport/PreviewPage";
import { ResultPage } from "./screens/staffImport/ResultPage";
import { Landing } from "./routes/Landing";
import { PeopleListRedirect } from "./routes/PeopleListRedirect";
import { WelcomeRoute } from "./routes/WelcomeRoute";
import { AdminHomePage } from "./screens/admin/AdminHomePage";
import { AdminLayout } from "./screens/admin/AdminLayout";
import { AdminSlugList } from "./screens/admin/AdminSlugList";
import { AssistantSettingsPage } from "./screens/admin/assistant/AssistantSettingsPage";
import { HelpExampleFormPage } from "./screens/admin/assistant/HelpExampleFormPage";
import { IssueTokenPage } from "./screens/admin/mcp/IssueTokenPage";
import { AdminFormPage } from "./screens/admin/AdminFormPage";
import { UsersListPage } from "./screens/admin/accounts/UsersListPage";
import { UserFormPage } from "./screens/admin/accounts/UserFormPage";
import { RolesListPage } from "./screens/admin/accounts/RolesListPage";
import { RoleFormPage } from "./screens/admin/accounts/RoleFormPage";
import { CompanyFormPage } from "./screens/admin/company/CompanyFormPage";
import { ChecklistListPage } from "./screens/admin/checklists/ChecklistListPage";
import { ChecklistFormPage } from "./screens/admin/checklists/ChecklistFormPage";
import { ReferenceListPage } from "./screens/admin/reference/ReferenceListPage";
import { OrderTemplateListPage } from "./screens/admin/ordertemplates/OrderTemplateListPage";
import { OrderTemplateEditorPage } from "./screens/admin/ordertemplates/OrderTemplateEditorPage";
import { ConfirmProvider } from "./widgets/confirm";

// Development only: /__widgets shows the pop-up shell and the confirm dialog. In a production build this is null,
// and the lazy import is dropped with it.
const WidgetsPage = import.meta.env.DEV ? lazy(() => import("./routes/WidgetsPage")) : null;

// The root: a render error anywhere below shows the 500 page, and the error clears when the address changes.
export default function App() {
  const { pathname } = useLocation();
  return (
    <AppErrorBoundary resetKey={pathname}>
      <AppRoutes />
    </AppErrorBoundary>
  );
}

function AppRoutes() {
  useEffect(() => {
    document.documentElement.lang = "mn";
  }, []);

  return (
    <ConfirmProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {/* Public landing page: outside RequireAuth and AppShell. It shows only while the welcome_enabled flag is on. */}
        <Route path="/welcome" element={<WelcomeRoute />} />
        {/* Standalone like Django's print page: no AppShell, but signed in. */}
        <Route
          path="/employees/orders/print/"
          element={
            <RequireAuth>
              <OrdersPrintPage />
            </RequireAuth>
          }
        />
        {/* The report's print page: standalone like the orders print, no AppShell, but signed in. */}
        <Route
          path="/reports/:key/print/"
          element={
            <RequireAuth>
              <ReportPrintPage />
            </RequireAuth>
          }
        />
        {/* The print pages of a workspace tab and of a saved table (step 6d): standalone, no AppShell, but signed in. */}
        <Route
          path="/assistant/workspace/:pk/print/"
          element={
            <RequireAuth>
              <PrintPage kind="ws" />
            </RequireAuth>
          }
        />
        <Route
          path="/assistant/saved/:pk/print/"
          element={
            <RequireAuth>
              <PrintPage kind="saved" />
            </RequireAuth>
          }
        />
        <Route
          element={
            <RequireAuth>
              <AppShell />
            </RequireAuth>
          }
        >
          <Route path="/" element={<Landing />} />
          {/* The people list is the staff-list report: this address only redirects there (filters kept). */}
          <Route path="/employees/" element={<PeopleListRedirect />} />
          <Route path="/employees/today/" element={<TodayPage />} />
          <Route path="/me/" element={<MePage />} />
          <Route path="/employees/company/" element={<CompanyPage />} />
          <Route path="/employees/new/" element={<HirePage />} />
          <Route path="/employees/orders/" element={<OrdersPage />} />
          <Route path="/employees/slots/" element={<SlotsPage />} />
          <Route path="/leave/" element={<LeavePage />} />
          <Route path="/leave/requests/" element={<LeaveRequestsPage />} />
          <Route path="/leave/balances/" element={<LeaveBalancesPage />} />
          <Route path="/leave/calendar/" element={<LeaveCalendarPage />} />
          <Route path="/leave/holidays/" element={<LeaveHolidaysPage />} />
          <Route path="/leave/settings/" element={<LeaveSettingsPage />} />
          <Route path="/employees/self-forms/" element={<SelfFormListPage />} />
          <Route path="/employees/self-forms/:pk/" element={<SelfFormShowPage />} />
          <Route path="/employees/:pk/" element={<EmployeePage />} />
          <Route path="/logs/" element={<EmployeeLogPage />} />
          <Route path="/logs/system/" element={<SystemLogPage />} />
          <Route path="/lists/" element={<ListsIndexPage />} />
          <Route path="/lists/meaning/" element={<MeaningPage />} />
          <Route path="/lists/:slug/" element={<ListPage />} />
          <Route path="/checklists/mine/" element={<MinePage />} />
          <Route path="/recruitment/" element={<VacanciesPage />} />
          <Route path="/recruitment/vacancies/:id/" element={<VacancyPage />} />
          <Route path="/recruitment/candidates/:id/" element={<CandidatePage />} />
          <Route path="/recruitment/purge/" element={<PurgePage />} />
          <Route path="/reports/" element={<CataloguePage />} />
          <Route path="/reports/:key/" element={<ReportPage />} />
          {/* The assistant workspace (step 6b, read side; in PORTED since step 6e, so the front server serves these). */}
          <Route path="/assistant/workspace/" element={<WorkspacePage />} />
          <Route path="/assistant/workspace/:pk/" element={<WorkspacePage />} />
          <Route path="/assistant/saved/" element={<SavedListPage />} />
          {/* The viewer's own saved things (tables and report views), one list. */}
          <Route path="/me/saved/" element={<MySavedPage />} />
          <Route path="/assistant/saved/:pk/" element={<SavedPage />} />
          {/* The staff import wizard (step 6f): upload, then the map, preview and result pages of a draft. The run, the template
              and the rejected-rows file are not pages: the React pages call them as API requests. */}
          <Route path="/employees/import/" element={<UploadPage />} />
          <Route path="/employees/import/:id/map/" element={<MapPage />} />
          <Route path="/employees/import/:id/preview/" element={<PreviewPage />} />
          <Route path="/employees/import/:id/result/" element={<ResultPage />} />
          {/* The admin frame (step 7a): the home, a model's list, and its new and edit forms. */}
          <Route element={<AdminLayout />}>
            <Route path="/admin-app/" element={<AdminHomePage />} />
            {/* The users and roles pages (step 7b) are bespoke: they come before the generic model routes below. */}
            <Route path="/admin-app/users/" element={<UsersListPage />} />
            <Route path="/admin-app/users/new/" element={<UserFormPage />} />
            <Route path="/admin-app/users/:pk/" element={<UserFormPage />} />
            <Route path="/admin-app/roles/" element={<RolesListPage />} />
            <Route path="/admin-app/roles/new/" element={<RoleFormPage />} />
            <Route path="/admin-app/roles/:pk/" element={<RoleFormPage />} />
            {/* The company settings page (step 7c): one page of sections, before the generic model routes. */}
            <Route path="/admin-app/company/" element={<CompanyFormPage />} />
            {/* The assistant and MCP pages (step 7d): literal routes, before the generic model routes below. */}
            <Route path="/admin-app/assistant-settings/" element={<AssistantSettingsPage />} />
            <Route path="/admin-app/help-examples/new/" element={<HelpExampleFormPage />} />
            <Route path="/admin-app/help-examples/:pk/" element={<HelpExampleFormPage />} />
            <Route path="/admin-app/mcp-tokens/new/" element={<IssueTokenPage />} />
            {/* The checklist templates (step 7e): the list, the add form and the edit form, before the generic routes. */}
            <Route path="/admin-app/checklist-templates/" element={<ChecklistListPage />} />
            <Route path="/admin-app/checklist-templates/new/" element={<ChecklistFormPage />} />
            <Route path="/admin-app/checklist-templates/:pk/" element={<ChecklistFormPage />} />
            {/* The department and position lists (step 7e): one component, the kind comes from the route. */}
            <Route path="/admin-app/departments/" element={<ReferenceListPage kind="departments" />} />
            <Route path="/admin-app/positions/" element={<ReferenceListPage kind="positions" />} />
            {/* The order template pages (step 7f): the list and the editor of one template, before the generic routes. */}
            <Route path="/admin-app/order-templates/" element={<OrderTemplateListPage />} />
            <Route path="/admin-app/order-templates/:pk/" element={<OrderTemplateEditorPage />} />
            {/* The review slugs open the review list (AdminSlugList picks it from REVIEW_SLUGS). */}
            <Route path="/admin-app/:slug/" element={<AdminSlugList />} />
            <Route path="/admin-app/:slug/new/" element={<AdminFormPage />} />
            <Route path="/admin-app/:slug/:pk/" element={<AdminFormPage />} />
          </Route>
          {/* The 403 page, inside the signed-in shell. */}
          {/* Any other path inside the signed-in shell. */}
          <Route path="*" element={<NotFound />} />
        </Route>
        {/* A forced user (must_change_password) is sent here by RequireAuth, so this route allows it. */}
        <Route
          element={
            <RequireAuth allowForced>
              <AppShell />
            </RequireAuth>
          }
        >
          <Route path="/password/change" element={<PasswordChangePage />} />
        </Route>
        {WidgetsPage ? (
          <Route
            path="/__widgets"
            element={
              <Suspense fallback={null}>
                <WidgetsPage />
              </Suspense>
            }
          />
        ) : null}
      </Routes>
    </ConfirmProvider>
  );
}
