# Deploy AttendAI on Vercel (simple steps)

## 1. Put the code on GitHub
1. On github.com click **New repository**, name it `Face-recognition-smart-attendance-system`, keep it empty (no README).
2. In this folder run:
```
git init
git add .
git commit -m "AttendAI: face recognition attendance"
git branch -M main
git remote add origin https://github.com/Vinayak1Mishra/Face-recognition-smart-attendance-system.git
git push -u origin main
```

## 2. Import into Vercel
1. Open vercel.com and make sure you are in the right account.
2. **Add New → Project → Import** the `AttendAI` repo.
3. Leave all settings as they are (they come from `vercel.json`). Do not deploy yet if you want to add variables first; deploying first is also fine.

## 3. Add environment variables (Settings → Environment Variables)
| Name | Value |
|---|---|
| `SECRET_KEY` | any long random text (32+ characters) |

Optional, for real emails: `GMAIL_USER` and `GMAIL_APP_PASSWORD` (a Google App Password), or `RESEND_API_KEY`.

## 4. Add the database
1. In the project open **Storage → Create Database → Neon (Postgres)** and connect it to this project.
2. Vercel adds `DATABASE_URL` automatically.

## 5. Redeploy
**Deployments → ⋯ on the latest → Redeploy.**

## 6. Check it works
* `https://YOUR-SITE.vercel.app/api/health` shows `"status":"ok"` and `"database":"PostgreSQL"`.
* `https://YOUR-SITE.vercel.app/api/ml/status` shows the model card.
* Open the site, click **Open the demo app**, then **Sign in as Teacher**.
* Open **Try it with your camera**, type a name, take 3 shots, press **Save person**, then **Start attendance**. Your name should turn present.

## If something fails
* Build error about size: open the build log and send it.
* `/api/health` says database error: Storage step (4) is missing, then redeploy.
* Camera blocked: allow it in the browser address bar. Vercel sites use HTTPS, so it works.
* First request after idle is slow (about 5 to 10 seconds) while the face models load.

## Why the build has a "large functions" setting
The face-recognition libraries (OpenCV, NumPy, dlib, models) make the Python function about 290 MB, above the default 250 MB limit. `vercel.json` sets `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` for the build so Vercel allows up to 500 MB. Nothing to do on your side.
