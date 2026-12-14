# Zendora Live Demo Runbook

Open **two browser tabs** side by side:
- **Tab 1 — Customer Storefront & Helpdesk:** `http://localhost:3000`
- **Tab 2 — Protected Internal Operations Console:** `http://localhost:3000/admin`

---

## Demo Credentials

- **Customer Accounts (password: `demo1234`)**
  - `aarav@zendora.demo` (Aarav Menon — includes Demo 1 ₹450 & Demo 3 ₹750 payments)
  - `diya@zendora.demo` (Diya Nair — includes Scenario C duplicate payment & Scenario D delayed shipment)
  - `sneha@zendora.demo`, `karthik@zendora.demo`, `meera@zendora.demo`, `vikram@zendora.demo`
- **Internal Staff Accounts (password: `admin1234`)**
  - `admin@zendora.demo` (Ananya Iyer · `admin`)
  - `support.lead@zendora.demo` (Siddharth Rao · `support_lead`)

---

## Live Demo Flow

### 1. Customer Sign-In & Strict Portal Separation
1. In **Tab 1**, visit `http://localhost:3000/login` and sign in as **Aarav Menon** (`aarav@zendora.demo`).
2. Note the customer header shows only **Shop**, **Orders**, **Helpdesk**, **Cart**, and **Aarav** — zero internal admin links or AI terminology.
3. In **Tab 2**, visit `http://localhost:3000/admin` -> redirects to `/admin/login`. Sign in as **Ananya Iyer** (`admin@zendora.demo`).

### 2. Demo 1: Autonomous `< ₹500` Refund + Independent Verification
1. In **Tab 1** (`http://localhost:3000/helpdesk`), submit in chat:
   > `I paid ₹450 but my order isn't showing.`
2. Customer immediately sees ticket creation, safe review status, and verified simulated refund completion — with **no** agent names or internal DB details exposed.
3. Switch to **Tab 2** -> **Tickets & AI Trace** -> click **Refresh All** -> select the ticket to inspect the full 8+ event timeline (`orchestrator`, `understand_agent`, `classification_agent`, `retrieve_agent`, `investigation_agent`, `resolution_agent`, `validation_agent`, `clustering_engine`).

### 3. Demo 3: High-Value `>= ₹500` Refund Blocked -> Human Approval Queue
1. In **Tab 1** (`http://localhost:3000/helpdesk`), submit a ₹750 SmartWatch missing-order complaint (or run Scenario B checkout via `http://localhost:3000/checkout?demo=1` with SmartWatch Active S2 `₹750`).
2. Customer sees only: *"Your refund request is awaiting final approval."* (No automatic payout occurs).
3. In **Tab 2** -> **Human Approval Queue**, inspect `POL-REF-02` and the backend `evidence_snapshot`, enter an optional audit note, and click **Approve Simulated Refund**.
4. Check **Refund Monitor** (`validation_status: verified`) and refresh **Tab 1** to see the customer's resolved update.

### 4. Demo 2: Proactive Silent Issue Detection & Zero-Complaint Self-Healing
1. In **Tab 2** -> **Silent & Cluster Incidents**, inspect the silent incident covering `ZND-PAY-SIL-01..04` (or click **Scan Silent Issues**; new checkout failures at `>= 4` also trigger detection automatically).
2. Click **Auto-Remediate Silent Customers** -> Zendora proactively processes all 4 silent payments before any customer files a complaint:
   - `₹450` & `₹399` (`< ₹500`) are auto-refunded and `ValidationAgent`-verified.
   - `₹899` & `₹649` (`>= ₹500`) are safely held in the **Human Approval Queue**.
3. Log into **Tab 1** (`http://localhost:3000/helpdesk`) as `sneha@zendora.demo` -> Sneha already sees a customer-safe resolved refund waiting for her without ever filing a complaint.

### 5. Semantic Complaint Clustering -> 2D Map, Root-Cause Verification & Group Resolution
1. In **Tab 2** -> **Semantic Clusters**, explore the **2D Semantic Embedding Projection** scatter map and click any dot or cluster card (`ZND-CLU-...`) to view member complaint similarity scores, growth sparkline, and verified backend root-cause findings.
2. For a verified cluster with unresolved member complaints, click **Auto-Resolve Verified Group** to batch-resolve all eligible `< ₹500` members via `ValidationAgent`, route `>= ₹500` members to the **Human Approval Queue**, and update cluster/incident status cleanly.
3. Keep **Live Sync: ON (5s)** active in the `/admin` header so Tab 2 updates automatically whenever actions happen in Tab 1.

### 6. Evidence-Corrected & Explainable Ticket Classification
1. In **Tab 1** (`http://localhost:3000/helpdesk`) as a customer with an unlinked payment (e.g., `ZND-PAY-B101` `₹450`), submit a misleading symptom:
   > `My parcel delivery hasn't arrived yet — any update on shipping?`
2. In **Tab 2** -> **Tickets & AI Trace**, select the ticket to show judges:
   - Initial NLP guess (`delivery` / `logistics_support`) was **auto-corrected** after `InvestigationAgent` inspected live PostgreSQL tables (`payment_captured_order_missing`).
   - Badge shows **`Evidence-Corrected: delivery -> order_creation`** (`orders_fulfillment`, SLA minutes, confidence `%`, rationale), plus the persisted `evidence_based_reclassification` trace event.
   - Customer sees only their safe refund resolution with zero internal trace terms.

### 7. 1-Click Save-Sale Missing-Order Recovery (`>= ₹500` Approval Queue)
1. On any `>= ₹500` captured orphan payment (`payment_captured_order_missing`, such as `₹750` SmartWatch `ZND-PAY-H101` or `₹899` Smart Desk Lamp `ZND-PAY-SIL-02`) in **Tab 2** -> **Human Approval Queue**, click **Recover Missing Order (Save Sale)** instead of refunding.
2. Zendora atomically creates the `orders`, `order_items`, and `deliveries` (`ZND-TRK-...`) records, decrements inventory, links `payments.order_id`, marks the pending refund `rejected` (superseded), runs independent `ValidationAgent` verification, updates **Save-Sale Revenue Retained (₹)** in the Guardrail Scorecard, and sends the customer their real tracking number in **Tab 1**.

### 8. Read-Only Policy Threshold "What-If" ROI Simulator
1. In **Tab 2** (`/admin` header card), click **Adjust Policy Threshold** on **Policy Threshold "What-If" ROI Simulator** and drag the slider from `₹250` -> `₹500` -> `₹1,000`.
2. Show real-time counterfactual automation rate (`%`), human queue load, autonomous financial exposure (`₹`), and estimated Ops hours saved computed directly from live PostgreSQL refunds with zero DB mutations.
