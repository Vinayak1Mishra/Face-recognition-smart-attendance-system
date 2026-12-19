import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { api, download, fmtDateTime, fmtTime } from '../api.js';
import Camera from '../components/Camera.jsx';
import { Badge, ErrorBox, Spinner, StatusBadge } from '../components/ui.jsx';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function LiveStart() {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [classes, setClasses] = useState(null);
  const [open, setOpen] = useState([]);
  const [f, setF] = useState({ class_id: '', title: '', mode: 'classroom', late_after_min: 10, notify: true, capture_photos: false });
  const [err, setErr] = useState('');
  useEffect(() => {
    Promise.all([api('/classes'), api('/sessions?status=open')]).then(([c, o]) => {
      setClasses(c); setOpen(o);
      const pre = sp.get('class') || (c[0] && String(c[0].id)) || '';
      setF((x) => ({ ...x, class_id: pre, title: `Lecture ${new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}` }));
    }).catch((e) => setErr(e.message));
  }, [sp]);
  async function go(e) {
    e.preventDefault(); setErr('');
    try { const s = await api('/sessions', { method: 'POST', body: { ...f, class_id: Number(f.class_id), late_after_min: Number(f.late_after_min) } }); nav(`/app/sessions/${s.id}`); }
    catch (x) { setErr(x.message); }
  }
  if (!classes) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  const cur = classes.find((c) => String(c.id) === String(f.class_id));
  return (
    <div className="gap">
      <div className="topbar"><h1>Live attendance</h1></div>
      {open.length > 0 && (
        <div className="card flat"><h3>Sessions still open</h3>
          {open.map((s) => <div key={s.id} className="row" style={{ padding: '6px 0' }}><div className="grow"><b>{s.title}</b> <span className="muted small">{s.class_name} · {fmtDateTime(s.started_at)}</span></div><Link className="btn sm" to={`/app/sessions/${s.id}`}>Resume</Link></div>)}
        </div>
      )}
      <div className="split">
        <form className="card gap" onSubmit={go}>
          <h3>Start a session</h3>
          <label className="field">Class
            <select className="select" value={f.class_id} onChange={(e) => setF({ ...f, class_id: e.target.value })} required>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
            </select></label>
          <label className="field">Title<input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required minLength={2} /></label>
          <label className="field">Mode
            <select className="select" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}>
              <option value="classroom">Classroom: camera sees everyone, marks automatically</option>
              <option value="secure">Secure check-in: one student at a time, with head-turn liveness</option>
            </select></label>
          <label className="field">Mark “late” after (minutes)<input className="input" type="number" min="0" max="240" value={f.late_after_min} onChange={(e) => setF({ ...f, late_after_min: e.target.value })} /></label>
          <label className="check"><input type="checkbox" checked={f.notify} onChange={(e) => setF({ ...f, notify: e.target.checked })} /><span>Email students when marked, and a summary to me when the session closes</span></label>
          <label className="check"><input type="checkbox" checked={f.capture_photos} onChange={(e) => setF({ ...f, capture_photos: e.target.checked })} /><span>Attach face photos to the report. A small snapshot is saved when each student is marked, kept encrypted for a few hours, and shown in the Excel sheet and email. Only enable this where students agreed.</span></label>
          <ErrorBox error={err} />
          <button className="btn primary lg" disabled={!f.class_id}>Start session</button>
          {cur && cur.enrolled === 0 && <div className="alert warn">No faces are enrolled in this class yet. Enrol a student face under Classes, mark attendance manually, or <Link to="/playground">try the visitor demo</Link>.</div>}
        </form>
        <div className="card flat">
          <h3>Which mode?</h3>
          <p className="small"><b>Classroom</b> suits a camera at the front of the room. Everyone visible is identified in each frame. Fast, but a photo held up to the camera could fool it.</p>
          <p className="small"><b>Secure</b> suits a check-in desk. The student turns their head left then right on request and the system confirms it is the same live person before marking. This blocks simple photo replays.</p>
          <p className="small muted">The liveness test is a basic active check, not certified anti-spoofing.</p>
        </div>
      </div>
    </div>
  );
}

export function SessionPage() {
  const { id } = useParams();
  const cam = useRef(null);
  const [s, setS] = useState(null);
  const [err, setErr] = useState('');
  const [running, setRunning] = useState(false);
  const [info, setInfo] = useState(null);
  const [feed, setFeed] = useState([]);
  const [flash, setFlash] = useState({});
  const [busy, setBusy] = useState(false);
  const [mailMsg, setMailMsg] = useState(null);
  const runRef = useRef(false);
  const sRef = useRef(null); sRef.current = s;

  const load = useCallback(async () => {
    try { setS(await api(`/sessions/${id}`)); } catch (e) { setErr(e.message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (!running) return undefined; const t = setInterval(load, 3000); return () => clearInterval(t); }, [running, load]);

  const label = (f) => (f.student ? `${f.student.name}${f.marked ? ' ✓' : ''}` : f.decision === 'unknown' ? 'Unknown' : f.decision === 'ambiguous' ? 'Not sure' : f.decision === 'low_quality' ? 'Move closer / hold still' : '');

  // classroom loop
  useEffect(() => {
    runRef.current = running && s?.mode === 'classroom' && s?.status === 'open';
    if (!runRef.current) { cam.current?.clear(); return undefined; }
    let stop = false;
    (async () => {
      while (!stop && runRef.current) {
        const image = cam.current?.capture(640, 0.8);
        if (image) {
          try {
            const r = await api(`/sessions/${id}/recognize`, { method: 'POST', body: { image } });
            if (stop) break;
            cam.current?.draw(r.faces, label);
            setInfo({ faces: r.faces.length, ms: r.latency_ms, templates: r.enrolled_templates });
            r.faces.filter((f) => f.marked).forEach((f) => {
              setFeed((x) => [{ t: new Date().toISOString(), name: f.student.name, status: f.status, d: f.distance }, ...x].slice(0, 12));
              setFlash((x) => ({ ...x, [f.student.id]: Date.now() }));
              setS((cur) => cur && { ...cur, roster: cur.roster.map((rr) => (rr.student_id === f.student.id ? { ...rr, status: f.status, method: 'face', marked_at: new Date().toISOString(), distance: f.distance } : rr)) });
            });
          } catch (e) { setErr(e.message); if (/closed/i.test(e.message)) setRunning(false); await sleep(1500); }
        }
        await sleep(450);
      }
    })();
    return () => { stop = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, s?.mode, s?.status]);

  async function setStatus(sid, status) {
    try { await api(`/sessions/${id}/attendance/${sid}`, { method: 'PATCH', body: { status } }); load(); } catch (e) { setErr(e.message); }
  }
  async function closeIt() {
    if (!window.confirm('Close this session? Everyone not marked becomes absent and notices are sent.')) return;
    setBusy(true); setRunning(false);
    try { setS(await api(`/sessions/${id}/close`, { method: 'POST' })); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  async function emailReport() {
    setMailMsg({ tone: 'info', text: 'Sending…' });
    try {
      const r = await api(`/sessions/${id}/report/email`, { method: 'POST' });
      setMailMsg(r.status === 'sent' ? { tone: 'good', text: `Report sent to ${r.to} with the Excel sheet${s.capture_photos ? ' and face photos' : ''}.` }
        : r.status === 'failed' ? { tone: 'bad', text: `Email failed: ${r.error}` }
          : { tone: 'warn', text: r.status === 'skipped' ? `Not sent: ${r.to} is a demo address. Sign in with your real email, or set REPORT_TO. It is saved in the Email outbox.` : 'No mail provider is configured (Gmail or Resend), so it is saved in the Email outbox instead.' });
    } catch (e) { setMailMsg({ tone: 'bad', text: e.message }); }
  }

  if (!s) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  const c = s.counts || {};
  const closed = s.status === 'closed';
  return (
    <div className="gap">
      <div className="topbar">
        <div><div className="muted small"><Link to="/app/live">Live attendance</Link> / {s.class_code}</div><h1>{s.title}</h1></div>
        <Badge tone={closed ? 'muted' : 'good'}>{closed ? 'closed' : 'open'}</Badge><Badge tone={s.mode === 'secure' ? 'info' : 'muted'}>{s.mode}</Badge>
        <span className="grow" />
        <button className="btn" onClick={() => download(`/sessions/${id}/report.xlsx`, `attendance-${id}.xlsx`).catch((e) => setErr(e.message))}>Download Excel</button>
        <button className="btn" onClick={emailReport}>Email me the report</button>
        {!closed && <button className="btn danger" onClick={closeIt} disabled={busy}>Close session</button>}
      </div>
      {mailMsg && <div className={`alert ${mailMsg.tone}`} role="status">{mailMsg.text}</div>}
      {s.capture_photos && <div className="alert info">Face photos are on for this session. Snapshots are deleted automatically after a few hours.</div>}
      <ErrorBox error={err} />
      <div className="row small muted">
        <span>Started {fmtDateTime(s.started_at)}</span><span>·</span>
        <span><b style={{ color: 'var(--good)' }}>{c.present ?? 0}</b> present</span><span><b style={{ color: 'var(--warn)' }}>{c.late ?? 0}</b> late</span>
        <span><b style={{ color: 'var(--bad)' }}>{c.absent ?? 0}</b> absent</span><span>{c.waiting ?? 0} waiting</span>
      </div>
      <div className="split">
        <div className="gap">
          {!closed ? (
            <>
              <Camera ref={cam}>
                <div className="cam-hud"><span className="hud-pill">{running ? 'Recognising…' : 'Camera preview'}</span>{info && running && <span className="hud-pill">{info.faces} face{info.faces === 1 ? '' : 's'} · {info.ms} ms</span>}</div>
              </Camera>
              {s.mode === 'classroom' ? (
                <div className="row">
                  <button className={`btn ${running ? '' : 'primary'}`} onClick={() => setRunning(!running)}>{running ? 'Pause recognition' : 'Start recognition'}</button>
                  {info && info.templates === 0 && <span className="alert warn" style={{ margin: 0 }}>No enrolled faces in this class.</span>}
                </div>
              ) : <SecurePanel sid={id} cam={cam} onMarked={load} />}
              {feed.length > 0 && (
                <div className="card flat"><h3>Just marked</h3>
                  {feed.map((x, i) => <div key={i} className="row small" style={{ padding: '3px 0' }}><span className="mono muted">{fmtTime(x.t)}</span><b>{x.name}</b><StatusBadge status={x.status} />{x.d != null && <span className="muted">dist {x.d}</span>}</div>)}
                </div>
              )}
            </>
          ) : <div className="alert info">This session is closed. Statuses can still be corrected in the list.</div>}
        </div>
        <div className="card">
          <h3>Roster ({s.roster.length})</h3>
          <div className="roster">
            {s.roster.map((r) => (
              <div key={r.student_id} className={`rrow ${flash[r.student_id] && Date.now() - flash[r.student_id] < 1500 ? 'flash' : ''}`}>
                <div><b>{r.name}</b> <span className="muted small">{r.roll_no}</span>
                  <div className="small muted">{r.marked_at ? `${fmtTime(r.marked_at)} · ${r.method}${r.liveness ? ' · live ✓' : ''}${r.distance != null ? ` · ${r.distance}` : ''}` : ' '}</div></div>
                <select className="select" style={{ minHeight: 32, width: 112, fontSize: 13 }} value={r.status === 'waiting' ? '' : r.status} onChange={(e) => e.target.value && setStatus(r.student_id, e.target.value)} aria-label={`Status for ${r.name}`}>
                  <option value="" disabled>waiting</option>
                  {['present', 'late', 'absent', 'excused'].map((x) => <option key={x}>{x}</option>)}
                </select>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function SecurePanel({ sid, cam, onMarked }) {
  const [phase, setPhase] = useState('idle');
  const [prompt, setPrompt] = useState('');
  const [result, setResult] = useState(null);
  const [left, setLeft] = useState(0);

  async function run() {
    setResult(null); setPhase('challenge');
    try {
      const ch = await api(`/sessions/${sid}/secure/challenge`, { method: 'POST' });
      const first = ch.steps[0], second = ch.steps[1];
      const frames = [];
      const plan = [['Look at the camera', 1500], [`Turn your head to your ${first}`, 2200], ['Back to the middle', 900], [`Now turn to your ${second}`, 2200], ['Back to the middle', 800]];
      setPhase('capture');
      for (const [text, ms] of plan) {
        setPrompt(text);
        const end = Date.now() + ms;
        while (Date.now() < end) {
          const img = cam.current?.capture(480, 0.8);
          if (img && frames.length < 16) frames.push(img);
          setLeft(Math.max(0, end - Date.now()));
          await sleep(380);
        }
      }
      // keep at most 16 frames, evenly spread
      const pick = frames.length > 16 ? frames.filter((_, i) => i % Math.ceil(frames.length / 16) === 0).slice(0, 16) : frames;
      setPhase('verify'); setPrompt('Checking…');
      const r = await api(`/sessions/${sid}/secure/verify`, { method: 'POST', body: { token: ch.token, frames: pick } });
      setResult(r); if (r.marked) onMarked();
    } catch (e) { setResult({ passed: false, reason: e.message }); } finally { setPhase('idle'); setPrompt(''); }
  }
  return (
    <div className="gap">
      {phase === 'capture' && <div className="alert info" role="status" style={{ fontSize: 20, fontWeight: 800, textAlign: 'center' }}>{prompt}</div>}
      <div className="row">
        <button className="btn primary lg" onClick={run} disabled={phase !== 'idle'}>{phase === 'idle' ? 'Start check-in (head-turn test)' : phase === 'verify' ? 'Checking…' : 'Follow the prompts'}</button>
      </div>
      {result && (
        <div className={`alert ${result.matched ? 'good' : result.passed ? 'warn' : 'bad'}`} role="status">
          {result.matched ? <><b>{result.student.name}</b> marked <b>{result.status}</b>{result.marked ? '' : ' (already marked)'}. Live check passed.</> : <>{result.reason}</>}
        </div>
      )}
      <p className="small muted">The student faces the camera, then turns their head to the left and right as prompted, so a still photo cannot pass.</p>
    </div>
  );
}
