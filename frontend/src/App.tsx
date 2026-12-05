import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { getSession } from "./lib/api";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Engagements from "./pages/Engagements";
import NewEngagement from "./pages/NewEngagement";
import Workspace from "./pages/Workspace";
import AgentActivity from "./pages/AgentActivity";
import Findings from "./pages/Findings";
import Workpaper from "./pages/Workpaper";
import SignOff from "./pages/SignOff";
import Evidence from "./pages/Evidence";
import Transactions from "./pages/Transactions";
import AuditTests from "./pages/AuditTests";
import Policies from "./pages/Policies";
import Analytics from "./pages/Analytics";
import Usage from "./pages/Usage";

function Guard({ children }: { children: JSX.Element }) {
  const loc = useLocation();
  return getSession() ? children : <Navigate to="/login" state={{ from: loc.pathname }} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Guard><Layout /></Guard>}>
        <Route index element={<Dashboard />} />
        <Route path="engagements" element={<Engagements />} />
        <Route path="engagements/new" element={<NewEngagement />} />
        <Route path="e/:eid">
          <Route index element={<Navigate to="workspace" replace />} />
          <Route path="workspace" element={<Workspace />} />
          <Route path="agent" element={<AgentActivity />} />
          <Route path="findings" element={<Findings />} />
          <Route path="workpaper" element={<Workpaper />} />
          <Route path="signoff" element={<SignOff />} />
          <Route path="evidence" element={<Evidence />} />
          <Route path="transactions" element={<Transactions />} />
          <Route path="tests" element={<AuditTests />} />
        </Route>
        <Route path="policies" element={<Policies />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="usage" element={<Usage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
