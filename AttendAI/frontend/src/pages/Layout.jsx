import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api.js';
import { useAuth } from '../auth.jsx';
import Logo from '../components/Logo.jsx';

const NAV = [
  ['/app', 'Dashboard', '▦', true], ['/app/classes', 'Classes & students', '☷'], ['/app/live', 'Live attendance', '◉'],
  ['/app/reports', 'Reports', '▤'], ['/app/ml', 'ML Lab', '◈'], ['/app/outbox', 'Email outbox', '✉'], ['/app/privacy', 'Privacy', '⚿'],
];

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState(null);
  useEffect(() => { api('/health', { auth: false }).then(setHealth).catch(() => {}); }, []);
  useEffect(() => setOpen(false), [loc.pathname]);

  return (
    <>
      {health?.demo_mode && (
        <div className="demo-banner">
          <b>Demo mode.</b> Students here are synthetic. Any face you enrol is deleted automatically after an hour, and no photos are ever stored.
          {health.database_is_temporary && ' Database is temporary: add Neon Postgres for permanent data.'}
        </div>
      )}
      <div className="shell">
        <aside className={`side ${open ? 'open' : ''}`}>
          <NavLink to="/" className="brand"><Logo /> AttendAI</NavLink>
          <nav className="nav">
            {NAV.map(([to, label, icon, end]) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? 'active' : '')}><span aria-hidden>{icon}</span>{label}</NavLink>
            ))}
          </nav>
          <div style={{ marginTop: 'auto' }} className="small muted">
            <div style={{ marginBottom: 8 }}><b style={{ color: 'var(--text)' }}>{user.name}</b><br />{user.email}<br /><span className="badge muted">{user.role}</span></div>
            <NavLink to="/playground" className="btn ghost sm" style={{ width: '100%', marginBottom: 6 }}>Try the playground</NavLink>
            <button className="btn ghost sm" style={{ width: '100%' }} onClick={() => { logout(); nav('/'); }}>Sign out</button>
          </div>
        </aside>
        <main className="main">
          <div className="row" style={{ marginBottom: 6 }}>
            <button className="btn ghost sm menu-btn" onClick={() => setOpen(!open)} aria-label="Menu">☰ Menu</button>
          </div>
          <Outlet />
        </main>
      </div>
    </>
  );
}
