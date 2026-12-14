# Zendora

**AI-Powered E-Commerce Platform with Integrated Customer Helpdesk, Autonomous Multi-Agent Resolution, Silent Issue Detection, and Semantic Complaint Clustering**

Zendora combines a full customer-facing electronics storefront and Helpdesk (`http://localhost:3000`) with a protected internal Operations Console (`http://localhost:3000/admin`) backed by FastAPI and Supabase Hosted PostgreSQL.

> All payments and refunds in Zendora run strictly in **simulated mode** (`is_mock = true`); no real financial transactions occur.

---

## Core Architecture

- **Frontend (`frontend/`)**: Next.js 14 (App Router), React, TypeScript, Tailwind CSS
  - **Customer Storefront (`/`, `/products/[slug]`, `/cart`, `/checkout`, `/orders`, `/helpdesk`, `/login`)**: Product browsing, backend-validated cart, checkout, order cancellation & delivery tracking, and an integrated multi-channel Helpdesk (Live Chat, Complaint Form, Simulated Email).
  - **Internal Operations Console (`/admin/login`, `/admin`)**: Separate staff-authenticated dashboard with 5 operational tabs:
    1. **Tickets & AI Trace** — full Orchestrator & 6-agent `ai_activity_events` timeline
    2. **Human Approval Queue** — high-value (`>= ₹500`) & uncertain refund approval workflow
    3. **Semantic Clusters** — vector clustering, cluster growth tracking & DB root-cause findings
    4. **Silent & Cluster Incidents** — proactive silent failure detection (`1/2/3/4+` thresholds)
    5. **Refund Monitor** — automatic AI & human-approved simulated refund ledger
- **Backend (`backend/`)**: Python 3.11 + FastAPI
  - **1 Single AI Orchestrator (`ZendoraOrchestrator`)** coordinating **6 functional AI agents**:
    1. `UnderstandAgent` — intent, refs, contextual effort & frustration analysis
    2. `ClassificationAgent` — category, department, priority & urgency triage
    3. `RetrieveAgent` — live support & refund policy lookup from `policies`
    4. `InvestigationAgent` — queries real `payments`, `orders`, `deliveries`, `refunds`, and `system_events`
    5. `ResolutionAgent` — enforces strict `₹500` threshold (`< ₹500` automatic mock refund vs `>= ₹500` human approval)
    6. `ValidationAgent` — independently re-queries PostgreSQL to verify outcomes (`VERIFIED` / `PENDING` / `FAILED` / `INCONCLUSIVE`)
  - **Silent Issue Detector (`silent_detector_service.py`)**: Scans unprocessed failure telemetry (`system_events`) with `1 / 2 / 3 / 4` thresholds and DB evidence verification, detecting multi-customer incidents even with zero complaints.
  - **Semantic Complaint Clustering (`clustering_service.py`)**: Embeds complaints (Gemini `embedContent` / `batchEmbedContents` fused with local domain-concept + n-gram vectors), assigns clusters by cosine similarity (`>= 0.78`), triggers Investigation Agent verification at size `>= 3`, separates confirmed incidents from `no_common_cause` false alarms, and supports policy-safe **Group Resolution** (`POST /api/admin/clusters/{cluster_id}/resolve-group`).
- **Database (`database/`)**: Supabase Hosted PostgreSQL (`01_schema.sql`, `02_seed.sql` — 21 tables with RLS enabled).

---

## Security & Visibility Boundaries

- Customer APIs and `/helpdesk` return **customer-safe fields only** (`ticket_number`, `status`, `customer_safe_status`, `customer_safe_reply`, customer-visible messages).
- Customers never see AI agent names, Orchestrator traces, SQL/evidence snapshots, internal refund rules, semantic clusters, or silent incidents.
- Customer tokens attempting `/api/admin/*` routes and cross-customer access attempts fail cleanly with `403 Forbidden`; malformed/expired tokens fail with `401 Unauthorized`.

---

## Quick Setup & Run

### 1. Database (Supabase Hosted PostgreSQL)
Run once in **Supabase Dashboard -> SQL Editor**:
1. Execute `database/01_schema.sql`
2. Execute `database/02_seed.sql`

### 2. Backend (`http://127.0.0.1:8000`)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Fill SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_ANON_KEY, optional GEMINI_API_KEY
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend (`http://localhost:3000`)
```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

---

## Automated Verification & Live Checks

Run all offline automated tests + TypeScript typecheck + live script syntax verification in one command:
```bash
./verify_all.sh
```

Or run live verification scripts against a running `uvicorn` + Supabase instance:
```bash
cd backend
source .venv/bin/activate
python3 verify_db.py
python3 verify_m2_live.py
python3 verify_m4_live.py
python3 verify_m5_live.py
python3 verify_m6_live.py
python3 verify_m7_live.py
python3 verify_m8_live.py
python3 verify_m9_live.py
python3 verify_m11_live.py
python3 verify_m12_e2e.py
```

See [DEMO_RUNBOOK.md](./DEMO_RUNBOOK.md) for the live browser walkthrough.
