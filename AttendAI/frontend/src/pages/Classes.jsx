import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import Camera from '../components/Camera.jsx';
import { Badge, Empty, ErrorBox, Modal, Spinner } from '../components/ui.jsx';

export const CONSENT_TEXT = 'I agree that AttendAI may store a numerical template (128 numbers) derived from my face to mark my attendance in this class. No photo is saved, except that if my teacher turns on photo reports, a small face snapshot may be kept for a few hours to include in the attendance report and is then deleted. I can ask my teacher to delete my data at any time.';

export function Classes() {
  const [list, setList] = useState(null);
  const [err, setErr] = useState('');
  const [form, setForm] = useState(null);
  const load = useCallback(() => api('/classes').then(setList).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);

  async function create(e) {
    e.preventDefault();
    setErr('');
    try { await api('/classes', { method: 'POST', body: form }); setForm(null); load(); } catch (x) { setErr(x.message); }
  }
  return (
    <div className="gap">
      <div className="topbar"><h1>Classes</h1><span className="grow" /><button className="btn primary" onClick={() => setForm({ code: '', name: '' })}>+ New class</button></div>
      <ErrorBox error={err} />
      {!list ? <Spinner /> : !list.length ? <Empty>No classes yet. Create one, add students, then enrol their faces.</Empty> : (
        <div className="grid g3">
          {list.map((c) => (
            <Link key={c.id} to={`/app/classes/${c.id}`} className="card" style={{ color: 'inherit', textDecoration: 'none' }}>
              <div className="muted small">{c.code}</div>
              <h3>{c.name}</h3>
              <div className="row"><Badge tone="info">{c.students} students</Badge><Badge tone={c.enrolled === c.students && c.students ? 'good' : 'warn'}>{c.enrolled} enrolled</Badge></div>
              <div className="bar" style={{ marginTop: 12 }}><i style={{ width: `${c.students ? (100 * c.enrolled) / c.students : 0}%` }} /></div>
              <div className="small muted" style={{ marginTop: 8 }}>Match threshold {c.effective_threshold.toFixed(2)}{c.threshold ? ' (custom)' : ' (default)'}</div>
            </Link>
          ))}
        </div>
      )}
      {form && (
        <Modal title="New class" onClose={() => setForm(null)}>
          <form className="gap" onSubmit={create}>
            <label className="field">Code<input className="input" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required maxLength={40} placeholder="CSE-AIML-7" /></label>
            <label className="field">Name<input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required minLength={2} placeholder="AI & ML, Semester 7" /></label>
            <button className="btn primary">Create class</button>
          </form>
        </Modal>
      )}
    </div>
  );
}

export function ClassDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const [cls, setCls] = useState(null);
  const [students, setStudents] = useState(null);
  const [err, setErr] = useState('');
  const [add, setAdd] = useState(null);
  const [enrol, setEnrol] = useState(null);
  const [thr, setThr] = useState(null);

  const load = useCallback(async () => {
    try {
      const [all, s] = await Promise.all([api('/classes'), api(`/classes/${id}/students`)]);
      const c = all.find((x) => String(x.id) === String(id));
      if (!c) throw new Error('Class not found.');
      setCls(c); setStudents(s);
    } catch (e) { setErr(e.message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  async function addStudent(e) {
    e.preventDefault(); setErr('');
    try { await api(`/classes/${id}/students`, { method: 'POST', body: { ...add, email: add.email || null } }); setAdd(null); load(); } catch (x) { setErr(x.message); }
  }
  async function erase(s) {
    if (!window.confirm(`Delete ${s.name}'s face data? Attendance history is kept.`)) return;
    await api(`/students/${s.id}/templates`, { method: 'DELETE' }).catch((x) => setErr(x.message)); load();
  }
  async function remove(s) {
    if (!window.confirm(`Delete ${s.name} completely, including face data and attendance records? This cannot be undone.`)) return;
    await api(`/students/${s.id}`, { method: 'DELETE' }).catch((x) => setErr(x.message)); load();
  }
  async function saveThr(clear) {
    try { await api(`/classes/${id}`, { method: 'PATCH', body: clear ? { clear_threshold: true } : { threshold: thr } }); setThr(null); load(); } catch (x) { setErr(x.message); }
  }
  async function delClass() {
    if (!window.confirm('Delete this class with all its students, face data and sessions?')) return;
    await api(`/classes/${id}`, { method: 'DELETE' }).catch((x) => setErr(x.message)); nav('/app/classes');
  }

  if (!cls || !students) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  return (
    <div className="gap">
      <div className="topbar">
        <div><div className="muted small"><Link to="/app/classes">Classes</Link> / {cls.code}</div><h1>{cls.name}</h1></div>
        <span className="grow" />
        <Link className="btn" to={`/app/live?class=${id}`}>Take attendance</Link>
        <button className="btn primary" onClick={() => setAdd({ roll_no: '', name: '', email: '' })}>+ Add student</button>
      </div>
      <ErrorBox error={err} />
      <div className="card flat row">
        <div className="grow"><b>Match threshold:</b> <span className="mono">{cls.effective_threshold.toFixed(2)}</span> <span className="muted small">{cls.threshold ? 'custom for this class' : 'default'}. Lower is stricter. See the ML Lab for data-driven advice.</span></div>
        <button className="btn sm" onClick={() => setThr(cls.effective_threshold)}>Change</button>
        <button className="btn sm danger" onClick={delClass}>Delete class</button>
      </div>
      {students.length ? (
        <div className="card table-wrap">
          <table>
            <thead><tr><th>Roll</th><th>Name</th><th>Email</th><th>Consent</th><th>Face</th><th /></tr></thead>
            <tbody>
              {students.map((s) => (
                <tr key={s.id}>
                  <td className="mono">{s.roll_no}</td><td><b>{s.name}</b></td><td className="muted small">{s.email || '–'}</td>
                  <td>{s.consent_at ? <Badge tone="good">given</Badge> : <Badge tone="muted">needed</Badge>}</td>
                  <td>{s.enrolled ? <Badge tone="good">{s.templates} shots</Badge> : <Badge tone="warn">not enrolled</Badge>}</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <button className="btn sm" onClick={() => setEnrol(s)}>{s.enrolled ? 'Re-enrol' : 'Enrol face'}</button>{' '}
                    {s.enrolled && <button className="btn sm ghost" onClick={() => erase(s)}>Erase face</button>}{' '}
                    <button className="btn sm danger" onClick={() => remove(s)}>Delete</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty>No students yet.</Empty>}

      {add && (
        <Modal title="Add student" onClose={() => setAdd(null)}>
          <form className="gap" onSubmit={addStudent}>
            <label className="field">Roll number<input className="input" value={add.roll_no} onChange={(e) => setAdd({ ...add, roll_no: e.target.value })} required /></label>
            <label className="field">Full name<input className="input" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} required minLength={2} /></label>
            <label className="field">Email (optional, for attendance notices)<input className="input" type="email" value={add.email} onChange={(e) => setAdd({ ...add, email: e.target.value })} /></label>
            <button className="btn primary">Add student</button>
          </form>
        </Modal>
      )}
      {thr !== null && (
        <Modal title="Match threshold" onClose={() => setThr(null)}>
          <input type="range" min="0.35" max="0.65" step="0.01" value={thr} onChange={(e) => setThr(Number(e.target.value))} aria-label="Threshold" />
          <p className="stat-value" style={{ fontSize: 28 }}>{Number(thr).toFixed(2)}</p>
          <p className="small muted">Stricter means fewer wrong matches but more “unknown” faces. The default 0.50 suits most rooms.</p>
          <div className="row"><button className="btn primary" onClick={() => saveThr(false)}>Save</button><button className="btn" onClick={() => saveThr(true)}>Use default</button></div>
        </Modal>
      )}
      {enrol && <EnrolModal student={enrol} onClose={() => { setEnrol(null); load(); }} />}
    </div>
  );
}

const TARGET = 5;
const POSES = ['Look straight at the camera', 'Turn your head slightly to the left', 'Turn your head slightly to the right', 'Chin slightly up', 'Neutral face, a small smile'];

function EnrolModal({ student, onClose }) {
  const cam = useRef(null);
  const [consented, setConsented] = useState(Boolean(student.consent_at));
  const [agree, setAgree] = useState(false);
  const [count, setCount] = useState(student.templates || 0);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [auto, setAuto] = useState(false);
  const countRef = useRef(count); countRef.current = count;

  async function consent() {
    setBusy(true);
    try { await api(`/students/${student.id}/consent`, { method: 'POST', body: { agreed: true, note: 'Given by the student in person' } }); setConsented(true); }
    catch (e) { setMsg({ tone: 'bad', text: e.message }); } finally { setBusy(false); }
  }
  async function shot() {
    const image = cam.current?.capture(800, 0.88);
    if (!image) return setMsg({ tone: 'warn', text: 'Camera not ready yet.' });
    setBusy(true);
    try {
      const r = await api(`/students/${student.id}/enroll`, { method: 'POST', body: { image } });
      setCount(r.templates);
      if (r.face) cam.current.draw([{ ...r.face, decision: r.accepted ? 'matched' : 'unknown' }], null);
      setMsg(r.accepted ? { tone: 'good', text: `Shot ${r.templates} saved.` } : { tone: 'warn', text: r.message });
      return r.accepted;
    } catch (e) { setMsg({ tone: 'bad', text: e.message }); setAuto(false); return false; } finally { setBusy(false); }
  }
  useEffect(() => {
    if (!auto) return undefined;
    let stop = false;
    (async () => {
      while (!stop && countRef.current < TARGET) {
        await new Promise((r) => setTimeout(r, 1400));
        if (stop) break;
        await shot();
      }
      setAuto(false);
    })();
    return () => { stop = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto]);

  async function reset() {
    await api(`/students/${student.id}/templates`, { method: 'DELETE' }).catch(() => {});
    setCount(0); setMsg({ tone: 'info', text: 'Old shots erased. Start again.' });
  }

  return (
    <Modal title={`Enrol ${student.name}`} wide onClose={onClose}>
      {!consented ? (
        <div className="gap">
          <div className="alert info">Consent is required before any face data is stored.</div>
          <label className="check"><input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>{CONSENT_TEXT}</span></label>
          {msg && <div className={`alert ${msg.tone}`}>{msg.text}</div>}
          <button className="btn primary" disabled={!agree || busy} onClick={consent}>Record consent</button>
        </div>
      ) : (
        <div className="split">
          <div>
            <Camera ref={cam}><div className="cam-hud"><span className="hud-pill">{count} / {TARGET} shots</span></div></Camera>
            {msg && <div className={`alert ${msg.tone}`} role="status">{msg.text}</div>}
          </div>
          <div className="gap">
            <div>
              <div className="dots" aria-label={`${count} of ${TARGET} shots`}>{Array.from({ length: TARGET }).map((_, i) => <i key={i} className={i < count ? 'on' : ''} />)}</div>
              <p style={{ marginTop: 12 }}><b>{count >= TARGET ? 'All shots captured.' : POSES[Math.min(count, POSES.length - 1)]}</b></p>
              <p className="small muted">Different angles make recognition more reliable. Only 128 numbers are saved per shot, never the photo.</p>
            </div>
            <div className="row">
              <button className="btn primary" disabled={busy || auto || count >= 8} onClick={shot}>{busy ? 'Checking…' : 'Capture shot'}</button>
              <button className="btn" disabled={auto || count >= TARGET} onClick={() => setAuto(true)}>Auto-capture</button>
              {auto && <button className="btn ghost" onClick={() => setAuto(false)}>Stop</button>}
            </div>
            <div className="row">
              <button className="btn ghost sm" onClick={reset} disabled={!count}>Start over</button>
              <button className="btn sm right" onClick={onClose}>{count >= 2 ? 'Done' : 'Close'}</button>
            </div>
          </div>
        </div>
      )}
    </Modal>
  );
}
