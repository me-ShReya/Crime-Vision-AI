import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import CaseDashboard from "./pages/CaseDashboard";
import CaseWorkspace from "./pages/CaseWorkspace";
import Login from "./pages/Login";
import ReportView from "./pages/ReportView";

function RequireAuth({ children }: { children: JSX.Element }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-slate-500">
        Verifying session…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

export default function App() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-slate-500">
        Loading…
      </div>
    );
  }

  return (
    <Routes>
      <Route
        path="/login"
        element={user ? <Navigate to="/cases" replace /> : <Login />}
      />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/cases" element={<CaseDashboard />} />
        <Route path="/cases/:caseId" element={<CaseWorkspace />} />
        <Route path="/reports/:caseId" element={<ReportView />} />
      </Route>
      <Route path="*" element={<Navigate to={user ? "/cases" : "/login"} replace />} />
    </Routes>
  );
}
