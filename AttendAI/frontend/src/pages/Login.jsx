import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth.jsx';
import Logo from '../components/Logo.jsx';
import { ErrorBox } from '../components/ui.jsx';

const DEMOS = [['Admin', 'admin@attendai.demo', 'Admin@123'], ['Teacher', 'teacher@attendai.demo', 'Teacher@123']];

export default function Login() {
  const { user, login, register } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState('login');
  const [f, setF] = useState({ name: '', email: '', password: '', access_code: '' });
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/app" replace />;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  async function submit(e, creds) {
    e?.preventDefault();
    setErr(''); setBusy(true);
    try {
      if (creds) await login(creds[0], creds[1]);
      else if (mode === 'login') await login(f.email, f.password);
      else await register(f);
      nav('/app');
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }

  return (
    <div className="pub" style={{ maxWidth: 460, paddingTop: 60 }}>
      <Link to="/" className="brand" style={{ justifyContent: 'center' }}><Logo size={36} /> AttendAI</Link>
      <div className="card">
        <h2>{mode === 'login' ? 'Sign in' : 'Create a teacher account'}</h2>
        <form onSubmit={submit} className="gap">
          {mode === 'register' && <label className="field">Full name<input className="input" value={f.name} onChange={set('name')} required minLength={2} autoComplete="name" /></label>}
          <label className="field">Email<input className="input" type="email" value={f.email} onChange={set('email')} required autoComplete="email" /></label>
          <label className="field">Password<input className="input" type="password" value={f.password} onChange={set('password')} required minLength={mode === 'login' ? 1 : 8} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
          {mode === 'register' && <label className="field">Staff access code (if your school set one)<input className="input" value={f.access_code} onChange={set('access_code')} /></label>}
          <ErrorBox error={err} />
          <button className="btn primary lg" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
        </form>
        <p className="small muted" style={{ marginTop: 14 }}>
          {mode === 'login' ? <>No account? <a href="#" onClick={(e) => { e.preventDefault(); setMode('register'); setErr(''); }}>Create one</a></>
            : <>Have an account? <a href="#" onClick={(e) => { e.preventDefault(); setMode('login'); setErr(''); }}>Sign in</a></>}
        </p>
      </div>
      <div className="card flat" style={{ marginTop: 16 }}>
        <h3>Try the demo</h3>
        <p className="small muted">One click, no typing. The demo has synthetic students and five weeks of attendance.</p>
        <div className="row">
          {DEMOS.map(([label, e, p]) => <button key={label} className="btn" disabled={busy} onClick={() => submit(null, [e, p])}>Sign in as {label}</button>)}
        </div>
        <p className="small muted" style={{ marginTop: 12 }}>Want to try the face AI without signing in? <Link to="/playground">Open the playground</Link>.</p>
      </div>
    </div>
  );
}
