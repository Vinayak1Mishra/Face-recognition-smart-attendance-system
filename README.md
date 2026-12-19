# Face Recognition Smart Attendance System (AttendAI)

Face-recognition attendance with liveness check, analytics, Gmail reports and Excel export.

A full-stack AI/ML project. A camera sees faces, each face is matched to an enrolled student, attendance is recorded, and notices are emailed. It runs on Vercel (React on the CDN, FastAPI as a serverless function, Neon Postgres) with no server to manage.

**Flow:** camera frame → detect faces → quality gates → 128-number embedding → match against enrolled students → attendance recorded (present / late) → email sent.

## What makes it more than a demo

| Area | What is built |
|---|---|
| **Computer vision** | dlib HOG face detector, 5-point landmark alignment, ResNet 128-d face embeddings, OpenCV image handling |
| **Matching** | Euclidean distance with a tunable threshold (default 0.50) and a margin over the runner-up, so look-alikes become *ambiguous* instead of a wrong guess. A person's score is the mean of their two closest templates |
| **Quality gates** | Minimum face size, sharpness (Laplacian variance), brightness range, head roll. Bad frames are rejected with a reason |
| **Liveness** | Secure mode asks for a random left/right head turn, checks the same person stays in view, and requires the turns in order. A signed, 2-minute challenge token keeps it stateless |
| **Measured accuracy** | The ML Lab plots genuine vs impostor distance histograms from real enrolments, FAR/FRR across thresholds, the equal-error point, and applies a suggested threshold per class |
| **Reports** | On close (or on demand) the teacher gets an email with the attendance list, inline face photos and an Excel attachment (`.xlsx` with the photos embedded). Photos are opt-in per session |
| **Privacy by design** | Consent before enrolment, no photos stored by default, templates encrypted (Fernet), per-student erase, audit log, a stateless public playground, demo templates auto-delete |
| **Full stack** | JWT auth with roles, classes, students, sessions, manual correction, reports, heatmap, at-risk list, CSV export, email outbox |
| **Engineering** | 27 automated tests (API, matching engine, real-photo end-to-end), Postgres advisory lock for safe cold starts, idempotent marking, race handling |

## Try it without signing in

The **visitor demo** (`/playground`) runs a mini attendance session: add yourself and friends (camera or uploaded photos), let the camera take attendance, then download an Excel report with photos. It is fully stateless: embeddings live in the browser tab and nothing is stored on the server. The full app has synthetic demo students with attendance history for the dashboards, reports and ML Lab.

## Architecture

```
Browser (React + Vite)  ──/api/*──►  Vercel Python function (FastAPI)  ──►  Neon Postgres
  webcam, canvas overlay               face_engine (dlib + OpenCV)           students, sessions,
  charts (Recharts)                    attendance, reports, mailer           encrypted templates
```

* `frontend/` React 18 app (landing, playground, dashboard, classes and enrolment, live session, reports, ML Lab, outbox, privacy)
* `backend/app/` FastAPI app: `services/face_engine.py` is the ML core
* `api/index.py` Vercel entry point; `vercel.json` routes `/api/*` to it
* `backend/tests/` pytest suite

## How the face pipeline works

1. **Detect**: dlib's HOG + linear SVM detector finds faces.
2. **Align**: five landmarks give a similarity transform to a 150×150 face chip.
3. **Embed**: a ResNet maps the chip to 128 numbers. Same person gives close vectors, different people give far vectors.
4. **Match**: nearest enrolled student by Euclidean distance. Accepted only if under the threshold *and* clearly closer than the next person.
5. **Decide**: `matched`, `unknown` or `ambiguous`. Only `matched` marks attendance.

Measured on sample portraits: same person 0.34–0.44, different people 0.82–0.86, against a 0.50 threshold. About 45 ms detection and 100 ms embedding per frame on two CPU cores. Calibrate on your own camera and room in the ML Lab before relying on it.

## Honest limitations

* Face recognition is imperfect. Poor light, extreme angles, glasses and similar-looking people cause errors. That is why the system reports unknown/ambiguous and lets a teacher correct any record.
* The head-turn check blocks simple photo replays. It is **basic active liveness, not certified anti-spoofing**, and a determined attacker with a video or mask may defeat it.
* Use it only with informed consent and a lawful basis under your institution's rules.
* Accuracy differs across demographic groups for most public face models. Test on your own population.

## Model files and licence note

`backend/app/ml/models/` holds two dlib model files (`dlib_face_recognition_resnet_model_v1.dat`, `shape_predictor_5_face_landmarks.dat`). They come from the dlib-models project by Davis King, distributed through the `face_recognition_models` Python package. Check their current terms before commercial use. The larger 68-point landmark model is deliberately **not** used because of its training-data licence. The code in this repository is yours to license as you choose. No photos of people are included.

## Run locally

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env                                # optional
uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm ci
npm run dev                                            # http://localhost:5173
```

Without `DATABASE_URL` it uses a local SQLite file. Demo logins: `teacher@attendai.demo` / `Teacher@123`, `admin@attendai.demo` / `Admin@123`.
The camera needs HTTPS or `localhost`.

## Tests

```bash
cd backend
pytest                       # 14 tests: API + matching engine
ATTENDAI_TEST_FACES=/path/to/photos pytest   # +8 end-to-end tests with real faces
```

The photo tests need a folder with `obama.jpg`, `obama2.jpg`, `obama3.jpg` (three photos of one person) and `biden.jpg` (a different person). Any photos you have the right to use will work if you rename them. No photos are shipped in this repository.

## Deploy

See [VERCEL_DEPLOY.md](VERCEL_DEPLOY.md).

## Configuration

See `.env.example`. Optional face photos in reports are small 120 px encrypted snapshots, kept `SNAPSHOT_TTL_HOURS` (48, or 2 in demo mode), then deleted. `REPORT_TO` sends reports to a fixed address instead of the signed-in teacher's. Email goes through Resend, else Gmail SMTP (App Password), else it is only recorded in the in-app outbox. Messages to `@example.com` demo students are never sent.
