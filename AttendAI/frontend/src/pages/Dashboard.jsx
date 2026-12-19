import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, fmtDate, fmtDateTime } from '../api.js';
import { Badge, Empty, ErrorBox, Spinner, Stat } from '../components/ui.jsx';

export default function Dashboard() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  const [demo, setDemo] = useState(false);
  useEffect(() => { api('/reports/overview').then(setD).catch((e) => setErr(e.message)); api('/health', { auth: false }).then((h) => setDemo(Boolean(h.demo_mode))).catch(() => {}); }, []);
  if (err) return <ErrorBox error={err} />;
  if (!d) return <Spinner />;
  const k = d.kpis;
  return (
    <div className="gap">
      {demo && <div className="alert info">Demo data: the students here are synthetic and have no faces, so live recognition needs a face. <Link to="/playground">Try the visitor demo</Link> (add yourself, take attendance, download the Excel), or enrol your own face under Classes.</div>}
      <div className="topbar"><h1>Dashboard</h1><span className="grow" /><Link to="/app/live" className="btn primary">Start live attendance</Link></div>
      <div className="grid g4">
        <Stat label="Classes" value={k.classes} sub={`${k.students} students`} />
        <Stat label="Avg attendance" value={k.avg_rate == null ? '–' : `${k.avg_rate}%`} sub="last closed sessions" tone={k.avg_rate >= 85 ? 'good' : k.avg_rate >= 75 ? 'warn' : 'bad'} />
        <Stat label="Faces enrolled" value={`${k.enrolment_coverage}%`} sub={`${k.enrolled_faces} of ${k.students} students`} />
        <Stat label="Sessions" value={k.sessions} sub="all time (latest 40)" />
      </div>
      <div className="split">
        <div className="card">
          <h3>Attendance trend</h3>
          {d.trend.length ? (
            <div style={{ height: 260 }}>
              <ResponsiveContainer>
                <AreaChart data={d.trend.map((t) => ({ ...t, label: fmtDate(t.date) }))} margin={{ left: -18, right: 8, top: 8 }}>
                  <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#6ee7c8" stopOpacity=".5" /><stop offset="100%" stopColor="#6ee7c8" stopOpacity="0" /></linearGradient></defs>
                  <CartesianGrid stroke="#222c58" vertical={false} /><XAxis dataKey="label" stroke="#9aa6d1" fontSize={12} /><YAxis domain={[0, 100]} stroke="#9aa6d1" fontSize={12} unit="%" />
                  <Tooltip contentStyle={{ background: '#121a35', border: '1px solid #263059', borderRadius: 10 }} formatter={(v) => [`${v}%`, 'Attendance']} labelFormatter={(_, p) => p?.[0]?.payload?.title} />
                  <Area type="monotone" dataKey="rate" stroke="#6ee7c8" strokeWidth={2.5} fill="url(#g)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty>No closed sessions yet. Start one from “Live attendance”.</Empty>}
        </div>
        <div className="card">
          <h3>At-risk students <span className="muted small">(below 75%)</span></h3>
          {d.at_risk.length ? d.at_risk.map((s) => (
            <div key={s.student_id} className="row" style={{ padding: '6px 0', borderBottom: '1px solid #1d2750' }}>
              <div className="grow"><b>{s.name}</b><div className="small muted">{s.roll_no} · {s.class}</div></div><Badge tone="bad">{s.rate}%</Badge>
            </div>
          )) : <Empty>Nobody is below 75%.</Empty>}
        </div>
      </div>
      <div className="card">
        <h3>Recent sessions</h3>
        {d.recent.length ? (
          <div className="table-wrap"><table><thead><tr><th>Session</th><th>Class</th><th>When</th><th>Mode</th><th>Present</th><th /></tr></thead><tbody>
            {d.recent.map((s) => (
              <tr key={s.id}><td><b>{s.title}</b></td><td className="muted">{s.class}</td><td className="muted">{fmtDateTime(s.date)}</td>
                <td><Badge tone={s.mode === 'secure' ? 'info' : 'muted'}>{s.mode}</Badge></td>
                <td>{s.present}/{s.total} <span className="muted">({s.rate}%)</span></td>
                <td><Link to={`/app/sessions/${s.id}`}>{s.status === 'open' ? <Badge tone="good">open</Badge> : 'View'}</Link></td></tr>
            ))}
          </tbody></table></div>
        ) : <Empty>Nothing yet.</Empty>}
      </div>
    </div>
  );
}
