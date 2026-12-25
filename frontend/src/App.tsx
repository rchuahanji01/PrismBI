import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "@/hooks/useAuth";
import { AppLayout } from "@/layouts/AppLayout";
import { LoginPage } from "@/pages/LoginPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { DataSourcesPage } from "@/pages/DataSourcesPage";
import { ReportDesignerPage } from "@/pages/ReportDesignerPage";
import { ReportTemplatesPage } from "@/pages/ReportTemplatesPage";
import { ScheduledReportsPage } from "@/pages/ScheduledReportsPage";
import { ExecutionHistoryPage } from "@/pages/ExecutionHistoryPage";
import { ApprovalsPage } from "@/pages/ApprovalsPage";
import { DeliveriesPage } from "@/pages/DeliveriesPage";
import { UsersPage } from "@/pages/UsersPage";
import { AuditLogsPage } from "@/pages/AuditLogsPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { ReportDashboardViewPage } from "@/pages/ReportDashboardViewPage";
import { SharedReportsPage } from "@/pages/SharedReportsPage";
import { BIDashboardsPage } from "@/pages/BIDashboardsPage";
import { BIDashboardStudioPage } from "@/pages/BIDashboardStudioPage";
import { DashboardBuilderPage } from "@/pages/DashboardBuilderPage";
import type { ReactNode } from "react";

const queryClient = new QueryClient();

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, isLoading } = useAuth();
  if (isLoading) {
    return <div className="min-h-screen flex items-center justify-center text-xs text-muted-foreground">Loading...</div>;
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <AppLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<BIDashboardsPage />} />
              <Route path="overview" element={<DashboardPage />} />
              <Route path="bi-dashboards" element={<BIDashboardsPage />} />
              <Route path="bi-dashboards/new" element={<DashboardBuilderPage />} />
              <Route path="bi-dashboards/:id" element={<BIDashboardStudioPage />} />
              <Route path="data-sources" element={<DataSourcesPage />} />
              <Route path="designer" element={<ReportDesignerPage />} />
              <Route path="templates" element={<ReportTemplatesPage />} />
              <Route path="reports/:id/view" element={<ReportDashboardViewPage />} />
              <Route path="shared/:token" element={<ReportDashboardViewPage />} />
              <Route path="shared-with-me" element={<SharedReportsPage />} />
              <Route path="schedules" element={<ScheduledReportsPage />} />
              <Route path="executions" element={<ExecutionHistoryPage />} />
              <Route path="approvals" element={<ApprovalsPage />} />
              <Route path="deliveries" element={<DeliveriesPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="audit-logs" element={<AuditLogsPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
