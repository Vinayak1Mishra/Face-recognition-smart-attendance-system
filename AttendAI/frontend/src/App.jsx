import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './auth.jsx';
import Layout from './pages/Layout.jsx';
import Landing from './pages/Landing.jsx';
import Login from './pages/Login.jsx';
import Playground from './pages/Playground.jsx';
import Dashboard from './pages/Dashboard.jsx';
import { Classes, ClassDetail } from './pages/Classes.jsx';
import { LiveStart, SessionPage } from './pages/Session.jsx';
import Reports from './pages/Reports.jsx';
import MLLab from './pages/MLLab.jsx';
import { Outbox, Privacy } from './pages/Misc.jsx';
import { Spinner } from './components/ui.jsx';

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <Spinner text="Signing you in…" />;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/playground" element={<Playground />} />
      <Route path="/login" element={<Login />} />
      <Route path="/app" element={<Protected><Layout /></Protected>}>
        <Route index element={<Dashboard />} />
        <Route path="classes" element={<Classes />} />
        <Route path="classes/:id" element={<ClassDetail />} />
        <Route path="live" element={<LiveStart />} />
        <Route path="sessions/:id" element={<SessionPage />} />
        <Route path="reports" element={<Reports />} />
        <Route path="ml" element={<MLLab />} />
        <Route path="outbox" element={<Outbox />} />
        <Route path="privacy" element={<Privacy />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
