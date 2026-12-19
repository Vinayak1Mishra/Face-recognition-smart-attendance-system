import { useEffect, useState } from 'react';
import { api, fmtDateTime } from '../api.js';
import { Badge, Empty, ErrorBox, Modal, Spinner } from '../components/ui.jsx';
import { CONSENT_TEXT } from './Classes.jsx';

export function Outbox() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  const [open, setOpen] = useState(null);
  const [test, setTest] = useState(null);
  const load = () => api('/email/outbox').then(setD).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  async function sendTest() {
    setTest('sending');
    try { const r = await api('/email/test', { method: 'POST' }); setTest(r); load(); } catch (e) { setTest({ status: 'failed', error: e.message }); }
  }
  const tone = { sent: 'good', logged: 'info', skipped: 'muted', failed: 'bad' };
  if (!d) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  return (
    <div className="gap">
      <div className="topbar"><h1>Email outbox</h1><Badge tone={d.provider === 'outbox' ? 'warn' : 'good'}>provider: {d.provider}</Badge><span className="grow" />
        <button className="btn primary" onClick={sendTest} disabled={test === 'sending'}>Send test email to me</button></div>
      {test && test !== 'sending' && <div className={`alert ${test.status === 'sent' ? 'good' : test.status === 'failed' ? 'bad' : 'info'}`}>Result: <b>{test.status}</b> via {test.provider || d.provider}. {test.error}</div>}
      {d.provider === 'outbox' && <div className="alert info">No mail provider is configured, so messages are recorded here instead of being sent. Set <code>GMAIL_USER</code> and <code>GMAIL_APP_PASSWORD</code> (or <code>RESEND_API_KEY</code>) to send real email. Messages to <code>@example.com</code> demo students are never sent.</div>}
      <div className="card table-wrap">
        {d.items.length ? (
          <table><thead><tr><th>When</th><th>To</th><th>Subject</th><th>Kind</th><th>Status</th><th /></tr></thead><tbody>
            {d.items.map((m) => <tr key={m.id}><td className="small muted">{fmtDateTime(m.created_at)}</td><td className="small">{m.to}</td><td>{m.subject}</td><td><Badge>{m.kind}</Badge></td><td><Badge tone={tone[m.status]}>{m.status}</Badge></td><td><button className="btn sm ghost" onClick={() => setOpen(m)}>View</button></td></tr>)}
          </tbody></table>
        ) : <Empty>No messages yet. They appear here when attendance is marked or a session is closed.</Empty>}
      </div>
      {open && <Modal title={open.subject} onClose={() => setOpen(null)}><p className="small muted">To {open.to} · {open.status}{open.error ? ` · ${open.error}` : ''}</p><pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', margin: 0 }}>{open.body}</pre></Modal>}
    </div>
  );
}

export function Privacy() {
  const [p, setP] = useState(null);
  const [audit, setAudit] = useState(null);
  useEffect(() => { api('/privacy').then(setP).catch(() => {}); api('/audit').then(setAudit).catch(() => setAudit([])); }, []);
  return (
    <div className="gap">
      <div className="topbar"><h1>Privacy & data</h1></div>
      <div className="grid g3">
        <div className="card flat"><h3>No photos by default</h3><p className="small muted">Camera frames are analysed in memory and discarded. Only a 128-number template per shot is kept. If a session turns on photo reports, a small encrypted face snapshot is kept for a few hours, then deleted.</p></div>
        <div className="card flat"><h3>Encrypted templates</h3><p className="small muted">Templates are encrypted at rest (Fernet / AES) and cannot be turned back into a picture.</p></div>
        <div className="card flat"><h3>Consent and erasure</h3><p className="small muted">No enrolment without recorded consent. “Erase face” and “Delete student” remove data immediately.</p></div>
      </div>
      <div className="card"><h3>Consent text shown to students</h3><p className="muted" style={{ margin: 0 }}>“{CONSENT_TEXT}”</p></div>
      {p && <div className="card"><h3>This workspace</h3><p className="small muted" style={{ margin: 0 }}>{p.templates} stored templates · {p.students_with_consent} students with recorded consent{p.demo_mode ? ' · demo mode: enrolled faces are deleted automatically after a time limit' : ''}.</p></div>}
      <div className="card"><h3>Responsible-use notes</h3>
        <ul className="small muted" style={{ margin: 0, paddingLeft: 18, lineHeight: 1.8 }}>
          <li>Face recognition makes mistakes, especially in poor light, at angles, and between look-alikes. Teachers can always correct a record.</li>
          <li>Use it only with the informed consent of the people involved and a lawful basis under your institution's rules.</li>
          <li>Head-turn liveness stops simple photo replays but is not certified protection against determined spoofing.</li>
        </ul></div>
      {audit && audit.length > 0 && (
        <div className="card table-wrap"><h3>Audit log (admin)</h3>
          <table><thead><tr><th>When</th><th>Action</th><th>Detail</th></tr></thead><tbody>{audit.map((a) => <tr key={a.id}><td className="small muted">{fmtDateTime(a.at)}</td><td className="mono">{a.action}</td><td className="small">{a.detail}</td></tr>)}</tbody></table></div>
      )}
    </div>
  );
}
