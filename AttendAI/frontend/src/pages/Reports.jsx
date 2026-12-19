import { useEffect, useState } from 'react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, download, fmtDate } from '../api.js';
import { Badge, Empty, ErrorBox, Spinner } from '../components/ui.jsx';

export default function Reports() {
  const [classes, setClasses] = useState(null);
  const [cid, setCid] = useState('');
  const [rep, setRep] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api('/classes').then((c) => { setClasses(c); if (c[0]) setCid(String(c[0].id)); }).catch((e) => setErr(e.message)); }, []);
  useEffect(() => { if (!cid) return; setRep(null); api(`/reports/class/${cid}`).then(setRep).catch((e) => setErr(e.message)); }, [cid]);

  if (!classes) return <><ErrorBox error={err} />{!err && <Spinner />}</>;
  if (!classes.length) return <Empty>Create a class first.</Empty>;
  return (
    <div className="gap">
      <div className="topbar">
        <h1>Reports</h1><span className="grow" />
        <select className="select" style={{ width: 260 }} value={cid} onChange={(e) => setCid(e.target.value)} aria-label="Class">{classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <button className="btn" onClick={() => download(`/reports/class/${cid}/export.csv`, 'attendance.csv').catch((e) => setErr(e.message))}>Export CSV</button>
      </div>
      <ErrorBox error={err} />
      {!rep ? <Spinner /> : !rep.sessions.length ? <Empty>No closed sessions for this class yet.</Empty> : (
        <>
          <div className="card">
            <h3>Class attendance per session</h3>
            <div style={{ height: 220 }}>
              <ResponsiveContainer>
                <AreaChart data={rep.trend.map((t) => ({ ...t, label: fmtDate(t.date) }))} margin={{ left: -18, right: 8, top: 8 }}>
                  <defs><linearGradient id="g2" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8b7bff" stopOpacity=".5" /><stop offset="100%" stopColor="#8b7bff" stopOpacity="0" /></linearGradient></defs>
                  <CartesianGrid stroke="#222c58" vertical={false} /><XAxis dataKey="label" stroke="#9aa6d1" fontSize={12} /><YAxis domain={[0, 100]} unit="%" stroke="#9aa6d1" fontSize={12} />
                  <Tooltip contentStyle={{ background: '#121a35', border: '1px solid #263059', borderRadius: 10 }} formatter={(v) => [`${v}%`, 'Present or late']} labelFormatter={(_, p) => p?.[0]?.payload?.title} />
                  <Area type="monotone" dataKey="rate" stroke="#8b7bff" strokeWidth={2.5} fill="url(#g2)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="card">
            <h3>Attendance heatmap</h3>
            <div className="legend" style={{ marginBottom: 10 }}>
              {[['present', '#1f9d6f'], ['late', '#c79a2e'], ['absent', '#b6455c'], ['excused', '#3b73b8']].map(([k, c]) => <span key={k}><i style={{ background: c }} />{k}</span>)}
            </div>
            <div className="table-wrap">
              <table className="heat">
                <thead><tr><th style={{ textAlign: 'left', paddingRight: 12 }}>Student</th>{rep.sessions.map((x) => <th key={x.id} className="small muted" title={x.title} style={{ fontWeight: 500, fontSize: 10, width: 26 }}>{fmtDate(x.date).replace(' ', '\u00a0')}</th>)}<th style={{ paddingLeft: 12 }}>Rate</th></tr></thead>
                <tbody>
                  {rep.rows.map((r) => (
                    <tr key={r.student_id}>
                      <td style={{ paddingRight: 12, whiteSpace: 'nowrap' }}>{r.name} <span className="muted small">{r.roll_no}</span></td>
                      {r.cells.map((c, i) => <td key={i} className={`cell ${c}`} title={`${rep.sessions[i].title}: ${c}`} />)}
                      <td style={{ paddingLeft: 12 }}><Badge tone={r.at_risk ? 'bad' : 'good'}>{r.rate == null ? '–' : `${r.rate}%`}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted" style={{ marginTop: 10 }}>Rate = present or late, out of sessions that counted (excused is ignored). Below {rep.low_threshold}% is flagged at risk.</p>
          </div>
        </>
      )}
    </div>
  );
}
