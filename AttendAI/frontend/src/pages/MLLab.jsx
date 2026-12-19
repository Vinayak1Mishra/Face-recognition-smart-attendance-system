import { useEffect, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api.js';
import { Badge, Empty, ErrorBox, Spinner, Stat } from '../components/ui.jsx';

export default function MLLab() {
  const [st, setSt] = useState(null);
  const [cal, setCal] = useState(null);
  const [classes, setClasses] = useState([]);
  const [cid, setCid] = useState('');
  const [thr, setThr] = useState(0.5);
  const [err, setErr] = useState('');
  const [note, setNote] = useState('');

  useEffect(() => { api('/ml/status', { auth: false }).then(setSt).catch((e) => setErr(e.message)); api('/classes').then(setClasses).catch(() => {}); }, []);
  useEffect(() => {
    setCal(null);
    api(`/ml/calibration${cid ? `?class_id=${cid}` : ''}`).then((c) => { setCal(c); if (c.suggested_threshold) setThr(c.suggested_threshold); }).catch((e) => setErr(e.message));
  }, [cid]);

  const rates = useMemo(() => {
    if (!cal?.sweep) return null;
    return cal.sweep.reduce((best, s) => (Math.abs(s.t - thr) < Math.abs(best.t - thr) ? s : best), cal.sweep[0]);
  }, [cal, thr]);

  async function apply() {
    if (!cid) return setNote('Pick a single class first.');
    try { await api(`/classes/${cid}`, { method: 'PATCH', body: { threshold: Number(thr.toFixed(2)) } }); setNote(`Threshold ${thr.toFixed(2)} applied to this class.`); } catch (e) { setErr(e.message); }
  }

  if (!st) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  const e = st.engine, lat = st.latency;
  const hist = cal?.bins?.map((b, i) => ({ d: b.toFixed(2), Genuine: cal.genuine_hist[i], Impostor: cal.impostor_hist[i] }));
  return (
    <div className="gap">
      <div className="topbar"><h1>ML Lab</h1><span className="muted">How the face model behaves, measured on your own data.</span></div>
      <ErrorBox error={err} />
      <div className="grid g4">
        <Stat label="Detect" value={lat.avg_detect_ms ? `${Math.round(lat.avg_detect_ms)} ms` : '–'} sub="HOG + SVM, per frame" />
        <Stat label="Embed" value={lat.avg_embed_ms ? `${Math.round(lat.avg_embed_ms)} ms` : '–'} sub="ResNet, per face" />
        <Stat label="Embedding size" value={e.embedder?.dimensions || 128} sub="numbers per face" />
        <Stat label="Threshold" value={st.settings.match_threshold.toFixed(2)} sub={`margin ${st.settings.match_margin}`} />
      </div>
      <div className="card">
        <h3>Model card</h3>
        <div className="table-wrap"><table><tbody>
          {Object.entries(e).map(([k, v]) => (
            <tr key={k}><td className="muted" style={{ width: 180, textTransform: 'capitalize' }}>{k.replace(/_/g, ' ')}</td>
              <td className="small">{Object.entries(v).map(([a, b]) => <div key={a}><span className="muted">{a.replace(/_/g, ' ')}:</span> <span className="mono">{Array.isArray(b) ? b.join(' to ') : String(b)}</span></div>)}</td></tr>
          ))}
        </tbody></table></div>
        <p className="small muted" style={{ marginTop: 10 }}>Matching: nearest enrolled student by euclidean distance. A face is accepted only if it is under the threshold <i>and</i> clearly closer than the runner-up. Quality gates reject small, blurry, dark or tilted faces.</p>
      </div>

      <div className="card">
        <div className="row"><h3 style={{ margin: 0 }}>Threshold calibration</h3><span className="grow" />
          <select className="select" style={{ width: 240 }} value={cid} onChange={(x) => { setCid(x.target.value); setNote(''); }} aria-label="Class"><option value="">All my classes</option>{classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        {!cal ? <Spinner /> : !cal.ready ? (
          <Empty>Not enough real face data yet. Enrol at least two students with two or more shots each, then come back. Demo students have no face data by design.</Empty>
        ) : (
          <>
            <p className="small muted">{cal.templates} shots from {cal.students_with_templates} students: {cal.genuine_pairs} same-person pairs and {cal.impostor_pairs} different-person pairs.</p>
            <div style={{ height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={hist} margin={{ left: -10, right: 8 }}>
                  <CartesianGrid stroke="#222c58" vertical={false} /><XAxis dataKey="d" stroke="#9aa6d1" fontSize={11} label={{ value: 'distance between two faces', position: 'insideBottom', offset: -2, fill: '#9aa6d1', fontSize: 12 }} height={40} />
                  <YAxis stroke="#9aa6d1" fontSize={11} allowDecimals={false} /><Tooltip contentStyle={{ background: '#121a35', border: '1px solid #263059', borderRadius: 10 }} /><Legend />
                  <Bar dataKey="Genuine" fill="#3ddc97" /><Bar dataKey="Impostor" fill="#ff6b81" />
                  <ReferenceLine x={(Math.floor(thr / 0.05) * 0.05).toFixed(2)} stroke="#ffc857" strokeWidth={2} label={{ value: 'threshold', fill: '#ffc857', fontSize: 12 }} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="small muted">Green = the same person against themselves. Red = different people. Good models keep the two humps far apart. Mean genuine {cal.genuine_mean}, mean impostor {cal.impostor_mean}.</p>
            <div className="split" style={{ marginTop: 14 }}>
              <div>
                <label className="field">Try a threshold: <b className="mono" style={{ color: 'var(--text)' }}>{thr.toFixed(2)}</b>
                  <input type="range" min="0.30" max="0.80" step="0.01" value={thr} onChange={(x) => setThr(Number(x.target.value))} /></label>
                {rates && <div className="row" style={{ marginTop: 10 }}><Badge tone={rates.far === 0 ? 'good' : 'bad'}>False accept {(rates.far * 100).toFixed(1)}%</Badge><Badge tone={rates.frr < 0.1 ? 'good' : 'warn'}>False reject {(rates.frr * 100).toFixed(1)}%</Badge></div>}
                <p className="small muted">False accept: a different person counted as a match (worst case, wrong attendance). False reject: the real person missed (teacher can mark manually).</p>
                <div className="row"><button className="btn" onClick={() => setThr(cal.suggested_threshold)}>Equal-error point {cal.suggested_threshold}</button>
                  {cal.safe_threshold != null && <button className="btn" onClick={() => setThr(cal.safe_threshold)}>Zero false-accept {cal.safe_threshold}</button>}
                  <button className="btn primary" onClick={apply} disabled={!cid}>Apply to class</button></div>
                {note && <div className="alert good">{note}</div>}
              </div>
              <div style={{ height: 200 }}>
                <ResponsiveContainer>
                  <LineChart data={cal.sweep} margin={{ left: -10, right: 8 }}>
                    <CartesianGrid stroke="#222c58" vertical={false} /><XAxis dataKey="t" stroke="#9aa6d1" fontSize={11} /><YAxis stroke="#9aa6d1" fontSize={11} tickFormatter={(v) => `${Math.round(v * 100)}%`} />
                    <Tooltip contentStyle={{ background: '#121a35', border: '1px solid #263059', borderRadius: 10 }} formatter={(v) => `${(v * 100).toFixed(1)}%`} /><Legend />
                    <Line type="monotone" dataKey="far" name="False accept" stroke="#ff6b81" dot={false} strokeWidth={2} /><Line type="monotone" dataKey="frr" name="False reject" stroke="#6ee7c8" dot={false} strokeWidth={2} />
                    <ReferenceLine x={rates?.t} stroke="#ffc857" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
