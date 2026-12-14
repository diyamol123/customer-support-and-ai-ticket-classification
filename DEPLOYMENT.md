# Zendora Deployment Guide (Vercel + Render / Railway + Supabase)

This guide deploys **Zendora's unified Next.js application** (serving both the **Customer Website** at `/` and the **Internal Admin Operations Console** at `/admin`) to **Vercel**, and the **FastAPI backend** to **Render** or **Railway**, connected to your **Supabase Hosted PostgreSQL** database.

> **Security reminder:** Keep `.env` and `.env.local` untracked. Never put `SUPABASE_SERVICE_ROLE_KEY`, `AUTH_SECRET`, or `GEMINI_API_KEY` into Vercel (`frontend/`). Those secrets belong **only** on the Render / Railway backend.

---

## 1. Confirm Database Setup (Supabase)

In your **Supabase Dashboard -> SQL Editor**, confirm you have already executed:
1. `database/01_schema.sql`
2. `database/02_seed.sql`

Collect from **Supabase Dashboard -> Project Settings -> API**:
- `SUPABASE_URL` (e.g. `https://<project-ref>.supabase.co`)
- `SUPABASE_SERVICE_ROLE_KEY` (`sb_secret_...` or service_role JWT)
- `SUPABASE_ANON_KEY` (`sb_publishable_...` or anon JWT)

---

## 2. Deploy the FastAPI Backend (Choose Render OR Railway)

### Option A: Render (using root `render.yaml` or manual Web Service)
1. Push this repository to **GitHub**.
2. In Render Dashboard:
   - **Blueprint** flow: Click **New + -> Blueprint**, select your repo (Render detects `render.yaml` automatically).
   - **Or Manual** flow: **New + -> Web Service** -> select repo with:
     - **Root Directory:** `backend`
     - **Runtime:** `Python 3`
     - **Build Command:** `pip install -r requirements.txt`
     - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
     - **Health Check Path:** `/health`
3. Set Environment Variables on the Render service:
   - `APP_NAME`: `Zendora API`
   - `APP_ENV`: `production`
   - `SUPABASE_URL`: `<your Supabase project URL>`
   - `SUPABASE_SERVICE_ROLE_KEY`: `<your Supabase service_role/secret key>`
   - `SUPABASE_ANON_KEY`: `<your Supabase anon/publishable key>`
   - `AUTH_SECRET`: `<strong random secret string>` (auto-generated via Blueprint)
   - `TOKEN_TTL_HOURS`: `24`
   - `CORS_ORIGINS`: `http://localhost:3000` (we will add your Vercel URL in Step 4)
   - `CORS_ORIGIN_REGEX`: `https://.*\.vercel\.app`
   - `GEMINI_API_KEY`: `<optional Gemini API key>`
   - `GEMINI_MODEL`: `gemini-3-flash-preview`
4. Deploy and verify in your browser:
   - `https://<your-backend>.onrender.com/health` -> `{"status": "ok", ...}`
   - `https://<your-backend>.onrender.com/health/db` -> `{"status": "connected", ...}`

### Option B: Railway (using `backend/railway.json` + `backend/Procfile`)
1. In Railway Dashboard -> **New Project -> Deploy from GitHub Repo**.
2. Open **Service Settings -> General -> Root Directory** and set it to **`backend`**.
3. Railway automatically picks up `backend/railway.json` (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`).
4. Add the exact same backend Environment Variables listed above under **Variables**, generate a public domain under **Settings -> Networking -> Generate Domain**, and test `/health` and `/health/db`.

---

## 3. Deploy the Frontend (Customer Website + Admin Console) on Vercel

1. In **Vercel Dashboard -> Add New... -> Project**, import your GitHub repo.
2. Under **Configure Project**:
   - **Framework Preset:** `Next.js`
   - **Root Directory:** `frontend` *(click Edit and select `frontend`)*
3. Under **Environment Variables**, add:
   - `NEXT_PUBLIC_API_URL`: `https://<your-backend-url>` *(no trailing slash, e.g. `https://zendora-api.onrender.com`)*
4. Click **Deploy**.

Wait for build completion. Vercel will assign your live URL, e.g. `https://zendora-store.vercel.app`.

---

## 4. Lock Down Production CORS

Once you have your live Vercel URL (e.g. `https://zendora-store.vercel.app`):
1. Go back to **Render / Railway -> Environment Variables**.
2. Update `CORS_ORIGINS` to include your exact Vercel domain:
   ```text
   https://zendora-store.vercel.app,http://localhost:3000
   ```
   *(Keep `CORS_ORIGIN_REGEX=https://.*\.vercel\.app` if you also want Vercel preview branches to connect, or clear it in strict production once `CORS_ORIGINS` holds your final domain.)*
3. Redeploy/restart the backend service so updated CORS settings apply.

---

## 5. Verify Both Live Dashboards

1. **Customer Website Dashboard (`https://<your-vercel-domain>/`):**
   - Catalog loads live products from Supabase via your backend API.
   - Sign in at `/login` (`aarav@zendora.demo` / `demo1234`), browse `/orders`, test `/checkout`, and test `/helpdesk` (Support Chat, Complaint Form, Email Support, screenshot upload, UTR/Ref lookup).
2. **Admin Operations Console (`https://<your-vercel-domain>/admin/login`):**
   - Sign in with an admin account (`admin@zendora.demo` / `admin1234`).
   - Verify **Tickets & AI Trace** (including customer screenshots & delivery addresses), **Human Approval Queue**, **Semantic Clusters**, **Silent Incidents**, and **Refund Monitor** all load live data.

> **Free-tier cold-start note:** If using Render's free tier, the backend spins down after ~15 minutes of inactivity and takes ~30–50s to wake on the first request. Zendora's standby fallback automatically serves cached responses while `/health/db` wakes up.
