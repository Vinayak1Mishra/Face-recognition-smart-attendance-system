import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import Camera from '../components/Camera.jsx';
import Logo from '../components/Logo.jsx';
import { StatusBadge } from '../components/ui.jsx';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const hhmmss = () => new Date().toLocaleTimeString([], { hour12: false });
const SHOT_HINTS = ['Look straight at the camera', 'Turn your head slightly to one side', 'Turn slightly to the other side'];

function readImage(file, maxW = 800) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onerror = () => reject(new Error('Could not read that file.'));
    fr.onload = () => {
      const im = new Image();
      im.onerror = () => reject(new Error('That file is not an image.'));
      im.onload = () => {
        const s = Math.min(1, maxW / im.width);
        const c = document.createElement('canvas');
        c.width = Math.round(im.width * s); c.height = Math.round(im.height * s);
        c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
        resolve(c.toDataURL('image/jpeg', 0.85));
      };
      im.src = fr.result;
    };
    fr.readAsDataURL(file);
  });
}

export default function Playground() {
  const cam = useRef(null);
  const fileRef = useRef(null);
  const [people, setPeople] = useState([]);
  const [draft, setDraft] = useState({ name: '', embeddings: [] });
  const [marks, setMarks] = useState({});
  const [thr, setThr] = useState(0.5);
  const [msg, setMsg] = useState({ tone: 'info', text: 'Step 1: add the people who should be recognised. Use your camera or upload photos.' });
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState(false);
  const [info, setInfo] = useState(null);
  const [finished, setFinished] = useState(false);
  const peopleRef = useRef([]); peopleRef.current = people;
  const thrRef = useRef(0.5); thrRef.current = thr;

  async function embedImage(image) {
    setBusy(true);
    try {
      const r = await api('/playground/embed', { method: 'POST', auth: false, body: { images: [image] } });
      const x = r.results[0];
      if (x.ok) { setDraft((d) => ({ ...d, embeddings: [...d.embeddings, x.embedding] })); setMsg({ tone: 'good', text: 'Shot saved. It stays in this browser tab only.' }); }
      else setMsg({ tone: 'warn', text: x.message });
    } catch (e) { setMsg({ tone: 'bad', text: e.message }); } finally { setBusy(false); }
  }
  const captureShot = () => { const im = cam.current?.capture(); im ? embedImage(im) : setMsg({ tone: 'warn', text: 'Camera is not ready. Allow it, or upload a photo instead.' }); };
  async function onFile(e) {
    const files = [...(e.target.files || [])]; e.target.value = '';
    for (const f of files.slice(0, 5)) {
      try { await embedImage(await readImage(f)); } catch (x) { setMsg({ tone: 'bad', text: x.message }); }
    }
  }
  function savePerson() {
    const name = draft.name.trim();
    if (!name) return setMsg({ tone: 'warn', text: 'Type a name first.' });
    if (draft.embeddings.length < 2) return setMsg({ tone: 'warn', text: 'Add at least 2 shots (3 is better).' });
    if (people.length >= 8) return setMsg({ tone: 'warn', text: 'The demo supports up to 8 people.' });
    setPeople([...people, { name, embeddings: draft.embeddings }]);
    setDraft({ name: '', embeddings: [] });
    setMsg({ tone: 'good', text: `${name} added. Add another person, or press “Start attendance”.` });
  }

  function recordFaces(faces) {
    faces.forEach((f) => {
      if (f.decision === 'matched') {
        setMarks((m) => (m[f.person_index] ? m : { ...m, [f.person_index]: { time: hhmmss(), thumb: f.thumb } }));
      }
    });
  }
  const label = (f) => (f.decision === 'matched' ? `${f.person} · ${f.distance}` : f.decision === 'unknown' ? 'Unknown' : f.decision === 'ambiguous' ? 'Not sure' : 'Move closer / hold still');

  useEffect(() => {
    if (!live) { cam.current?.clear(); return undefined; }
    let stop = false;
    (async () => {
      while (!stop) {
        const t0 = performance.now();
        const image = cam.current?.capture(640, 0.8);
        if (image) {
          try {
            const r = await api('/playground/identify', { method: 'POST', auth: false, body: { people: peopleRef.current, image, threshold: thrRef.current } });
            if (stop) break;
            cam.current.draw(r.faces, label);
            recordFaces(r.faces);
            setInfo({ faces: r.faces.length, ms: Math.round(performance.now() - t0) });
          } catch (e) { setMsg({ tone: 'bad', text: e.message }); await sleep(1500); }
        }
        await sleep(250);
      }
    })();
    return () => { stop = true; };
  }, [live]);

  async function checkPhoto(e) {
    const f = e.target.files?.[0]; e.target.value = '';
    if (!f) return;
    setBusy(true);
    try {
      const image = await readImage(f);
      const r = await api('/playground/identify', { method: 'POST', auth: false, body: { people, image, threshold: thr } });
      recordFaces(r.faces);
      const names = r.faces.filter((x) => x.decision === 'matched').map((x) => x.person);
      setMsg(names.length ? { tone: 'good', text: `Recognised: ${[...new Set(names)].join(', ')}.` } : { tone: 'warn', text: r.faces.length ? 'A face was found but nobody matched.' : 'No face found in that photo.' });
    } catch (x) { setMsg({ tone: 'bad', text: x.message }); } finally { setBusy(false); }
  }

  async function downloadExcel() {
    const rows = people.map((p, i) => (marks[i] ? { name: p.name, status: 'present', time: marks[i].time, photo: marks[i].thumb } : { name: p.name, status: 'absent' }));
    try {
      const res = await fetch('/api/playground/report', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: 'Visitor demo session', rows }) });
      if (!res.ok) throw new Error('Could not build the Excel file.');
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a'); a.href = url; a.download = 'attendance-demo.xlsx'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { setMsg({ tone: 'bad', text: e.message }); }
  }
  function reset() { setLive(false); setPeople([]); setMarks({}); setDraft({ name: '', embeddings: [] }); setFinished(false); setMsg({ tone: 'info', text: 'Everything cleared. Nothing was ever stored on the server.' }); }

  const presentCount = Object.keys(marks).length;
  const stage = finished ? 3 : people.length && (live || presentCount) ? 2 : 1;

  return (
    <div className="pub">
      <div className="pub-nav">
        <Link to="/" className="brand" style={{ padding: 0 }}><Logo /> AttendAI</Link><span className="grow" />
        <Link to="/login" className="btn sm">Open the full app</Link>
      </div>
      <h2>Try it yourself: a mini attendance session</h2>
      <p className="muted">Add yourself (and a friend if one is nearby), then let the camera take attendance. Nothing is stored on the server. Your face numbers live only in this browser tab.</p>
      <div className="row small" style={{ marginBottom: 14 }}>
        {['1. Add people', '2. Take attendance', '3. Get the Excel report'].map((t, i) => <span key={t} className={`badge ${stage === i + 1 ? 'good' : 'muted'}`}>{t}</span>)}
      </div>

      <div className="split">
        <div>
          <Camera ref={cam}>
            <div className="cam-hud">
              <span className="hud-pill">{live ? 'Recognising…' : `${draft.embeddings.length} shot${draft.embeddings.length === 1 ? '' : 's'} for ${draft.name || 'new person'}`}</span>
              {info && live && <span className="hud-pill">{info.faces} face{info.faces === 1 ? '' : 's'} · {info.ms} ms</span>}
            </div>
          </Camera>
          <div className={`alert ${msg.tone}`} role="status">{msg.text}</div>
          <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={onFile} data-testid="enrol-file" />
          <input id="check-file" type="file" accept="image/*" hidden onChange={checkPhoto} />

          {!live && !finished && (
            <div className="card flat gap">
              <h3 style={{ margin: 0 }}>Add a person</h3>
              <input className="input" placeholder="Name, e.g. Aarav" value={draft.name} maxLength={40} onChange={(e) => setDraft({ ...draft, name: e.target.value })} aria-label="Person name" />
              <div className="small muted">{draft.embeddings.length < 3 ? <>Next: <b>{SHOT_HINTS[draft.embeddings.length]}</b></> : 'Enough shots. Save this person.'}</div>
              <div className="row">
                <button className="btn primary" onClick={captureShot} disabled={busy || draft.embeddings.length >= 6}>{busy ? 'Checking…' : 'Capture shot'}</button>
                <button className="btn" onClick={() => fileRef.current.click()} disabled={busy}>Upload photos instead</button>
                <button className="btn" onClick={savePerson} disabled={draft.embeddings.length < 2 || !draft.name.trim()}>Save person</button>
              </div>
            </div>
          )}

          <div className="row" style={{ marginTop: 12 }}>
            {!live && !finished && <button className="btn primary lg" disabled={!people.length} onClick={() => setLive(true)}>Start attendance (camera)</button>}
            {live && <button className="btn lg" onClick={() => setLive(false)}>Pause</button>}
            {!finished && people.length > 0 && <button className="btn" onClick={() => document.getElementById('check-file').click()} disabled={busy}>Check a photo instead</button>}
            {!finished && people.length > 0 && <button className="btn" onClick={() => { setLive(false); setFinished(true); }}>Finish session</button>}
            <button className="btn ghost" onClick={reset} disabled={!people.length && !draft.embeddings.length}>Clear everything</button>
          </div>
          {!people.length && <p className="small muted" style={{ marginTop: 10 }}>No camera? Use “Upload photos instead”: upload 2 or 3 photos of a person (JPG or PNG), save, then use “Check a photo instead”.</p>}
        </div>

        <div className="gap">
          <div className="card">
            <h3>Class list ({presentCount}/{people.length} present)</h3>
            {!people.length ? <p className="muted small">Nobody added yet.</p> : (
              <div className="roster">
                {people.map((p, i) => (
                  <div className="rrow" key={i}>
                    <div className="row" style={{ gap: 10 }}>
                      {marks[i]?.thumb ? <img src={marks[i].thumb} alt="" width="40" height="40" style={{ borderRadius: 8 }} /> : <div style={{ width: 40, height: 40, borderRadius: 8, background: '#1a2350' }} />}
                      <div><b>{p.name}</b><div className="small muted">{marks[i] ? `Marked at ${marks[i].time}` : `${p.embeddings.length} shots saved`}</div></div>
                    </div>
                    <StatusBadge status={marks[i] ? 'present' : finished ? 'absent' : 'waiting'} />
                  </div>
                ))}
              </div>
            )}
            {finished && (
              <div style={{ marginTop: 14 }}>
                <div className="alert good">Session finished: {presentCount} present, {people.length - presentCount} absent.</div>
                <div className="row"><button className="btn primary" onClick={downloadExcel}>Download Excel with photos</button><button className="btn ghost" onClick={() => setFinished(false)}>Back</button></div>
                <p className="small muted" style={{ marginTop: 8 }}>The full app also emails this report with the photos to your Gmail when a session closes.</p>
              </div>
            )}
          </div>
          <div className="card">
            <h3>Strictness</h3>
            <input type="range" min="0.35" max="0.65" step="0.01" value={thr} onChange={(e) => setThr(Number(e.target.value))} aria-label="Match threshold" />
            <p className="small muted">Threshold <b className="mono">{thr.toFixed(2)}</b>. Lower is stricter: fewer wrong matches, more “unknown”. A stranger in front of the camera should show “Unknown”.</p>
          </div>
          <div className="card">
            <h3>Things to try</h3>
            <ul className="small muted" style={{ margin: 0, paddingLeft: 18, lineHeight: 1.8 }}>
              <li>Add two people and stand in front of the camera together.</li>
              <li>Show an unknown face. It is never marked present.</li>
              <li>Move the strictness slider and watch the labels change.</li>
              <li>Finish the session and open the Excel file.</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
