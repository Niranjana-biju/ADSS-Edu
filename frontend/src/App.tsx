import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from './components/layout/AppShell';
import { LoadingState } from './components/ui/Primitives';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { LoginPage } from './pages/LoginPage';

// Lazy-load authenticated route pages to shrink initial JS bundle
const FacultyDashboardPage = lazy(() =>
  import('./pages/FacultyDashboardPage').then((m) => ({ default: m.FacultyDashboardPage }))
);
const HodDashboardPage = lazy(() =>
  import('./pages/HodDashboardPage').then((m) => ({ default: m.HodDashboardPage }))
);
const MomManagementPage = lazy(() =>
  import('./pages/MomManagementPage').then((m) => ({ default: m.MomManagementPage }))
);
const MomVerificationPage = lazy(() =>
  import('./pages/MomVerificationPage').then((m) => ({ default: m.MomVerificationPage }))
);
const ThreadsPage = lazy(() =>
  import('./pages/ThreadsPage').then((m) => ({ default: m.ThreadsPage }))
);
const ThreadDetailPage = lazy(() =>
  import('./pages/ThreadDetailPage').then((m) => ({ default: m.ThreadDetailPage }))
);
const IssuesPage = lazy(() =>
  import('./pages/IssuesPage').then((m) => ({ default: m.IssuesPage }))
);
const ProposalsPage = lazy(() =>
  import('./pages/ProposalsPage').then((m) => ({ default: m.ProposalsPage }))
);
const HodReviewPage = lazy(() =>
  import('./pages/HodReviewPage').then((m) => ({ default: m.HodReviewPage }))
);
const PoliciesHistoryPage = lazy(() =>
  import('./pages/PoliciesHistoryPage').then((m) => ({ default: m.PoliciesHistoryPage }))
);
const ActionItemsPage = lazy(() =>
  import('./pages/ActionItemsPage').then((m) => ({ default: m.ActionItemsPage }))
);
const AssistantPage = lazy(() =>
  import('./pages/AssistantPage').then((m) => ({ default: m.AssistantPage }))
);
const MyNotesPage = lazy(() =>
  import('./pages/MyNotesPage').then((m) => ({ default: m.MyNotesPage }))
);
const AnalyticsPage = lazy(() =>
  import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage }))
);

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <LoadingState label="Restoring session..." />
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function DashboardSwitch() {
  const { user } = useAuth();
  return user?.role === 'hod' ? <HodDashboardPage /> : <FacultyDashboardPage />;
}

function FacultyOnlyRoute({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  if (user?.role !== 'faculty') return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<LoadingState label="Loading page..." />}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                element={
                  <ProtectedRoute>
                    <AppShell />
                  </ProtectedRoute>
                }
              >
                <Route index element={<Navigate to="/dashboard" replace />} />
                <Route path="/dashboard" element={<DashboardSwitch />} />
                <Route path="/moms" element={<MomManagementPage />} />
                <Route path="/moms/:id" element={<MomVerificationPage />} />
                <Route path="/threads" element={<ThreadsPage />} />
                <Route path="/threads/:id" element={<ThreadDetailPage />} />
                <Route path="/issues" element={<IssuesPage />} />
                <Route path="/proposals" element={<ProposalsPage />} />
                <Route path="/hod-review" element={<HodReviewPage />} />
                <Route path="/policies" element={<PoliciesHistoryPage />} />
                <Route path="/action-items" element={<ActionItemsPage />} />
                <Route
                  path="/notes"
                  element={
                    <FacultyOnlyRoute>
                      <MyNotesPage />
                    </FacultyOnlyRoute>
                  }
                />
                <Route path="/assistant" element={<AssistantPage />} />
                <Route path="/analytics" element={<AnalyticsPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}
