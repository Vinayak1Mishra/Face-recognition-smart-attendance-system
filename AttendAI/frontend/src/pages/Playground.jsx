import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import Camera from '../components/Camera.jsx';
import Logo from '../components/Logo.jsx';

const PROMPTS = ['Look straight at the camera', 'Turn your head slightly to one side', 'Turn slightly to the other side', 'Optional: smile or tilt a little'];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export default function Playground() {
  const cam = useRef(null);
  const [enrolled, setEnrolled] = useState([]);
  const [thr, setThr] = useState(0.5);
  const [msg, setMsg] = useState({ tone: 'info', text: 'Allow the camera, then capture 3 shots of your face.' });
  const [verifying, setVerifying] = useState(false);
  const [last, setLast] = useState(null);
  const [busy, setBusy] = useState(false);
  const enrolledRef = useRef([]); enrolledRef.current = enrolled;
  const thrRef = useRef(0.5); thrRef.current = thr;

  async function capture() {
    const img = cam.current?.capture();
    if (!img) return setMsg({ tone: 'warn', text: 'The camera is not ready yet.' });
    setBusy(true);
    try {
      const r = await api('/playground/embed', { method: 'POST', auth: false, body: { images: [img] } });
      const x = r.results[0];
      if (x.ok) { setEnrolled((e) => [...e, x.embedding]); setMsg({ tone: 'good', text: `Shot saved (kept only in this browser tab).` }); }
      else setMsg({ tone: 'warn', text: x.message });
    } catch (e) { setMsg({ tone: 'bad', text: e.message }); } finally { setBusy(false); }
  }

  useEffect(() => {
    if (!verifying) { cam.current?.clear(); return undefined; }
    let stop = false;
    const label = (f) => (f.decision === 'match' ? `You · ${f.distance}` : f.decision === 'no_match' ? `Not you · ${f.distance}` : 'Hold still / closer');
    (async () => {
      while (!stop) {
        const t0 = performance.now();
        const image = cam.current?.capture();
        if (image) {
          try {
            const r = await api('/playground/verify', { method: 'POST', auth: false, body: { enrolled: enrolledRef.current, image, threshold: thrRef.current } });
            if (stop) break;
            cam.current.draw(r.faces, label);
            setLast({ faces: r.faces, ms: Math.round(performance.now() - t0) });
          } catch (e) { setMsg({ tone: 'bad', text: e.message }); await sleep(1500); }
        }
        await sleep(200);
      }
    })();
    return () => { stop = true; };
  }, [verifying]);

  const reset = () => { setVerifying(false); setEnrolled([]); setLast(null); setMsg({ tone: 'info', text: 'Cleared. Nothing was ever stored on the server.' }); };
  const f = last?.faces?.[0];

  return (
    <div className="pub">
      <div className="pub-nav">
        <Link to="/" className="brand" style={{ padding: 0 }}><Logo /> AttendAI</Link><span className="grow" />
        <Link to="/login" className="btn sm">Open the demo app</Link>
      </div>
      <h2>Playground: enrol yourself, then get recognised</h2>
      <p className="muted">Step 1: capture 3 shots. Step 2: start recognition. Your photos and face numbers are <b>not stored</b>: the numbers live only in this tab and are sent along with each check.</p>

      <div className="split">
        <div>
          <Camera ref={cam}>
            <div className="cam-hud">
              <span className="hud-pill">{verifying ? 'Recognising…' : `${enrolled.length} shot${enrolled.length === 1 ? '' : 's'} saved`}</span>
              {last && verifying && <span className="hud-pill">{last.ms} ms round trip</span>}
            </div>
          </Camera>
          <div className={`alert ${msg.tone}`} role="status">{msg.text}</div>
          <div className="row">
            {!verifying && <button className="btn primary" onClick={capture} disabled={busy || enrolled.length >= 8}>{busy ? 'Checking…' : `Capture shot ${enrolled.length + 1}`}</button>}
            {!verifying && <button className="btn" onClick={() => setVerifying(true)} disabled={enrolled.length < 2}>Start recognition</button>}
            {verifying && <button className="btn" onClick={() => setVerifying(false)}>Stop</button>}
            <button className="btn ghost" onClick={reset} disabled={!enrolled.length}>Clear everything</button>
          </div>
          {!verifying && enrolled.length < 3 && <p className="small muted" style={{ marginTop: 10 }}>Next: <b>{PROMPTS[Math.min(enrolled.length, PROMPTS.length - 1)]}</b> (at least 2 shots needed, 3 is better).</p>}
        </div>

        <div className="gap">
          <div className="card">
            <h3>What the AI sees</h3>
            {!f && <p className="muted small">Start recognition to see the distance between your live face and your saved shots.</p>}
            {f && f.distance !== undefined && (
              <>
                <div className="stat-value" style={{ color: f.decision === 'match' ? 'var(--good)' : 'var(--bad)' }}>{f.decision === 'match' ? 'Match' : 'No match'}</div>
                <p className="small muted">Distance <b className="mono">{f.distance}</b> · threshold <b className="mono">{thr.toFixed(2)}</b> · lower is closer</p>
                <div className="bar" style={{ height: 12, position: 'relative' }}>
                  <i style={{ width: `${Math.min(100, (f.distance / 1.0) * 100)}%`, background: f.decision === 'match' ? 'var(--good)' : 'var(--bad)' }} />
                </div>
                <div className="small muted" style={{ position: 'relative', height: 18 }}><span style={{ position: 'absolute', left: `${thr * 100}%`, transform: 'translateX(-50%)' }}>▲ threshold</span></div>
              </>
            )}
            {f && f.distance === undefined && <p className="small muted">{f.decision === 'low_quality' ? 'Face too small, blurry or poorly lit. Move closer and hold still.' : ''}</p>}
            {last && <p className="small muted">Faces in frame: {last.faces.length}. Try a friend: they should show “Not you”.</p>}
          </div>
          <div className="card">
            <h3>Strictness</h3>
            <input type="range" min="0.35" max="0.65" step="0.01" value={thr} onChange={(e) => setThr(Number(e.target.value))} aria-label="Match threshold" />
            <p className="small muted">Lower = stricter (fewer false matches, more misses). Typical: 0.50. Real deployments pick this from measured data in the ML Lab.</p>
          </div>
          <div className="card">
            <h3>How it works</h3>
            <ol className="small muted" style={{ paddingLeft: 18, margin: 0, lineHeight: 1.7 }}>
              <li>Server detects your face and checks quality.</li>
              <li>Aligns it using 5 landmarks, then a ResNet outputs 128 numbers.</li>
              <li>Your live numbers are compared with the saved ones. Close enough = match.</li>
            </ol>
          </div>
        </div>
      </div>
    </div>
  );
}
