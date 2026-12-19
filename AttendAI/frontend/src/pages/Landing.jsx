import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import Logo from '../components/Logo.jsx';

const GITHUB = import.meta.env.VITE_GITHUB_URL || 'https://github.com/Vinayak1Mishra';

const STEPS = [
  ['Detect', 'Finds every face in the camera frame (HOG + SVM detector) and rejects blurry, dark or tiny faces.'],
  ['Align', 'Five facial landmarks straighten and crop each face so tilt and distance stop mattering.'],
  ['Embed', 'A ResNet turns the face into 128 numbers. Same person: numbers are close. Different people: far apart.'],
  ['Match', 'Closest enrolled student wins only if under the threshold and clearly ahead of the runner-up. Otherwise: unknown.'],
];
const FEATURES = [
  ['Liveness check', 'Secure mode asks for a random left/right head turn and checks identity stays the same, so a held-up photo does not count.'],
  ['Privacy by design', 'Consent first. No photos stored by default, only encrypted 128-number templates. One click erases a student. Demo data auto-deletes.'],
  ['Honest ML', 'The ML Lab plots real genuine vs impostor distances from your own enrolments and suggests a threshold, with false-accept and false-reject rates.'],
  ['Analytics', 'Attendance heatmap, trends, at-risk students under 75%, CSV export.'],
  ['Email reports', 'When a session closes, Gmail or Resend sends you the attendance list, an Excel sheet and, if enabled, each person\'s face photo. Students get present/absent notices.'],
  ['Serverless ready', 'React on a CDN, FastAPI as a Vercel function, Neon Postgres. Nothing to run or patch.'],
];

export default function Landing() {
  const [ml, setMl] = useState(null);
  useEffect(() => { api('/ml/status', { auth: false }).then(setMl).catch(() => {}); }, []);
  const lat = ml?.latency;

  return (
    <div className="pub">
      <div className="pub-nav">
        <Link to="/" className="brand" style={{ padding: 0 }}><Logo /> AttendAI</Link>
        <span className="grow" />
        <Link to="/playground" className="btn ghost sm">Playground</Link>
        <a href={GITHUB} className="btn ghost sm" target="_blank" rel="noopener noreferrer">GitHub</a>
        <Link to="/login" className="btn sm">Sign in</Link>
      </div>

      <section className="hero">
        <div>
          <span className="chip">AI/ML · Computer vision · Full stack</span>
          <h1>Attendance that <span>recognises faces</span>, not just ticks boxes.</h1>
          <p className="lead">Point a camera at a classroom. AttendAI detects each face, matches it to an enrolled student, marks them present or late, and emails the results. Built with privacy, liveness and measurable accuracy in mind.</p>
          <div className="row">
            <Link to="/playground" className="btn primary lg">Try it with your camera</Link>
            <Link to="/login" className="btn lg">Open the demo app</Link>
          </div>
          <p className="small muted" style={{ marginTop: 14 }}>Add yourself, take attendance, download the Excel. No sign-up, and nothing is stored. No camera? Upload photos instead.</p>
        </div>
        <div className="card demo-card">
          <svg viewBox="0 0 400 300" className="face-art" role="img" aria-label="Illustration of a face being detected and turned into 128 numbers">
            <rect width="400" height="300" rx="14" fill="#0a1226" />
            <circle cx="140" cy="130" r="52" fill="none" stroke="#6ee7c8" strokeWidth="3" />
            <circle cx="122" cy="120" r="5" fill="#6ee7c8" /><circle cx="158" cy="120" r="5" fill="#6ee7c8" /><circle cx="140" cy="140" r="4" fill="#6ee7c8" />
            <path d="M118 158c12 12 32 12 44 0" stroke="#6ee7c8" strokeWidth="3" fill="none" strokeLinecap="round" />
            <path d="M92 190c10-34 86-34 96 0" stroke="#8b7bff" strokeWidth="3" fill="none" />
            <rect x="76" y="70" width="128" height="140" rx="8" fill="none" stroke="#3ddc97" strokeWidth="3" strokeDasharray="10 6" />
            <path d="M214 140h40" stroke="#8b7bff" strokeWidth="3" markerEnd="url(#a)" />
            <defs><marker id="a" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto"><path d="M0 0l8 4-8 4z" fill="#8b7bff" /></marker></defs>
            {Array.from({ length: 28 }).map((_, i) => <rect key={i} x={266 + (i % 4) * 30} y={70 + Math.floor(i / 4) * 20} width="24" height="12" rx="3" fill={i % 3 ? '#1f2c63' : '#2b3d8a'} />)}
            <text x="266" y="226" fill="#9aa6d1" fontSize="13" fontFamily="monospace">[0.12, -0.04, 0.31, …]</text>
            <text x="266" y="246" fill="#6ee7c8" fontSize="13" fontFamily="monospace">128 numbers = one face</text>
          </svg>
          {lat?.avg_embed_ms ? <p className="small muted" style={{ textAlign: 'center', margin: '10px 0 0' }}>Live from the server: ~{Math.round((lat.avg_detect_ms || 0) + lat.avg_embed_ms)} ms per frame</p> : null}
        </div>
      </section>

      <section className="section">
        <h2>How one frame becomes attendance</h2>
        <div className="pipeline">
          {STEPS.map(([t, d], i) => <div className="step" key={t}><div className="n">{i + 1}</div><h3>{t}</h3><p className="small muted" style={{ margin: 0 }}>{d}</p></div>)}
        </div>
      </section>

      <section className="section">
        <h2>What makes it more than a demo</h2>
        <div className="grid g3">
          {FEATURES.map(([t, d]) => <div className="card flat" key={t}><h3>{t}</h3><p className="small muted" style={{ margin: 0 }}>{d}</p></div>)}
        </div>
      </section>

      <section className="section">
        <h2>Stack</h2>
        {['Python', 'FastAPI', 'dlib ResNet (128-d)', 'OpenCV', 'NumPy', 'SQLAlchemy', 'PostgreSQL (Neon)', 'JWT + bcrypt', 'Fernet encryption', 'React 18', 'Vite', 'Recharts', 'Vercel serverless', 'pytest'].map((s) => <span className="chip" key={s}>{s}</span>)}
      </section>

      <p className="small muted" style={{ marginTop: 50 }}>
        Limits, stated plainly: face recognition is not perfect. Lighting, angle, glasses and similar-looking people cause errors, which is why AttendAI reports unknown / ambiguous instead of guessing and lets a teacher correct any record. The head-turn check is a basic active-liveness gate, not certified anti-spoofing.
      </p>
    </div>
  );
}
