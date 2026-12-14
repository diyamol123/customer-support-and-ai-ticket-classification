-- ============================================================================
-- ZENDORA — MILESTONE 1 DATABASE SCHEMA (Supabase Hosted PostgreSQL)
-- ============================================================================
-- Execute this file FIRST in the Supabase Dashboard -> SQL Editor.
-- All tables live in the public schema with Row Level Security (RLS) enabled
-- and no public anon policies, ensuring all data access goes strictly through
-- the FastAPI backend using SUPABASE_SERVICE_ROLE_KEY.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Reusable trigger function to keep updated_at current on row edits
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------------
-- 1. Protected Backend Configuration
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.system_config (
    key TEXT PRIMARY KEY,
    value_json JSONB NOT NULL,
    description TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 2. Customers & Internal Admin Staff (Strictly Separated)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    phone TEXT,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.admin_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('support_agent', 'support_lead', 'admin')),
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 3. E-Commerce Catalog & Persistent Cart
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT UNIQUE NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    category_id UUID NOT NULL REFERENCES public.categories(id) ON DELETE RESTRICT,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    description TEXT NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price > 0),
    stock_quantity INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    image_url TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.cart_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES public.products(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (customer_id, product_id)
);

-- ----------------------------------------------------------------------------
-- 4. Orders, Order Items, Mock Payments & Deliveries
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_number TEXT UNIQUE NOT NULL,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    checkout_ref TEXT UNIQUE,
    total_amount NUMERIC(10, 2) NOT NULL CHECK (total_amount >= 0),
    status TEXT NOT NULL CHECK (
        status IN (
            'created',
            'confirmed',
            'packed',
            'shipped',
            'out_for_delivery',
            'delivered',
            'delayed',
            'cancelled',
            'refunded'
        )
    ),
    shipping_address TEXT NOT NULL,
    demo_scenario TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.order_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL REFERENCES public.orders(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES public.products(id) ON DELETE RESTRICT,
    product_name TEXT NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    subtotal NUMERIC(10, 2) NOT NULL CHECK (subtotal >= 0)
);

-- Note: order_id is intentionally NULLABLE so Scenario B (payment succeeded,
-- order creation failed) and Scenario C (duplicate payment) are stored accurately.
CREATE TABLE IF NOT EXISTS public.payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_ref TEXT UNIQUE NOT NULL,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    checkout_ref TEXT NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    payment_method TEXT NOT NULL DEFAULT 'mock_upi' CHECK (
        payment_method IN ('mock_upi', 'mock_card', 'mock_netbanking')
    ),
    status TEXT NOT NULL CHECK (
        status IN ('initiated', 'succeeded', 'failed', 'refunded', 'partially_refunded')
    ),
    is_mock BOOLEAN NOT NULL DEFAULT true,
    failure_reason TEXT,
    demo_scenario TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.deliveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID UNIQUE NOT NULL REFERENCES public.orders(id) ON DELETE CASCADE,
    tracking_number TEXT UNIQUE NOT NULL,
    carrier TEXT NOT NULL DEFAULT 'Zendora Express',
    status TEXT NOT NULL CHECK (
        status IN (
            'pending',
            'dispatched',
            'in_transit',
            'delayed',
            'out_for_delivery',
            'delivered',
            'cancelled'
        )
    ),
    estimated_delivery_at TIMESTAMPTZ,
    actual_delivery_at TIMESTAMPTZ,
    delay_reason TEXT,
    current_hub TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 5. Policies & Knowledge Base (Retrieve Agent)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_code TEXT UNIQUE NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    auto_refund_limit NUMERIC(10, 2),
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 6. Semantic Complaint Clusters & Silent Incidents
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.semantic_clusters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cluster_code TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    summary TEXT NOT NULL,
    category TEXT NOT NULL,
    complaint_count INTEGER NOT NULL DEFAULT 0 CHECK (complaint_count >= 0),
    centroid_embedding JSONB,
    similarity_threshold NUMERIC(4, 3) NOT NULL DEFAULT 0.780,
    investigation_status TEXT NOT NULL DEFAULT 'monitoring' CHECK (
        investigation_status IN (
            'monitoring',
            'investigating',
            'root_cause_verified',
            'no_common_cause',
            'closed'
        )
    ),
    verified_root_cause TEXT,
    incident_id UUID,
    growth_history JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.incidents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_code TEXT UNIQUE NOT NULL,
    incident_type TEXT NOT NULL,
    detection_source TEXT NOT NULL CHECK (
        detection_source IN ('silent_detector', 'cluster_trigger', 'manual_admin')
    ),
    severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'high', 'critical')),
    affected_transaction_count INTEGER NOT NULL DEFAULT 0 CHECK (affected_transaction_count >= 0),
    affected_customer_count INTEGER NOT NULL DEFAULT 0 CHECK (affected_customer_count >= 0),
    evidence_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    investigation_status TEXT NOT NULL DEFAULT 'detected' CHECK (
        investigation_status IN ('detected', 'investigating', 'confirmed', 'false_positive', 'resolved')
    ),
    verified_cause TEXT,
    recommended_action TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'acknowledged', 'mitigated', 'resolved', 'dismissed')
    ),
    cluster_id UUID REFERENCES public.semantic_clusters(id) ON DELETE SET NULL,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_semantic_clusters_incident'
    ) THEN
        ALTER TABLE public.semantic_clusters
            ADD CONSTRAINT fk_semantic_clusters_incident
            FOREIGN KEY (incident_id) REFERENCES public.incidents(id) ON DELETE SET NULL;
    END IF;
END $$;

-- ----------------------------------------------------------------------------
-- 7. Helpdesk Tickets, Customer-Safe Messages & Cluster Links
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_number TEXT UNIQUE NOT NULL,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    payment_id UUID REFERENCES public.payments(id) ON DELETE SET NULL,
    channel TEXT NOT NULL CHECK (channel IN ('chat', 'email_sim')),
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT,
    department TEXT,
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (
        priority IN ('low', 'medium', 'high', 'critical')
    ),
    urgency TEXT NOT NULL DEFAULT 'normal' CHECK (
        urgency IN ('low', 'normal', 'high', 'urgent')
    ),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN (
            'open',
            'in_progress',
            'awaiting_customer',
            'pending_approval',
            'escalated',
            'resolved',
            'closed'
        )
    ),
    -- Customer-facing safe text ONLY (never exposes agent names or SQL/AI traces)
    customer_safe_status TEXT NOT NULL DEFAULT 'Your complaint has been received.',
    customer_safe_reply TEXT,
    -- Internal-only AI assessment & embeddings (never returned on customer APIs)
    frustration_score NUMERIC(3, 2),
    frustration_signals JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding JSONB,
    cluster_id UUID REFERENCES public.semantic_clusters(id) ON DELETE SET NULL,
    incident_id UUID REFERENCES public.incidents(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.ticket_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    sender_type TEXT NOT NULL CHECK (sender_type IN ('customer', 'support', 'admin')),
    message TEXT NOT NULL,
    is_customer_visible BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.cluster_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cluster_id UUID NOT NULL REFERENCES public.semantic_clusters(id) ON DELETE CASCADE,
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    similarity_score NUMERIC(5, 4) NOT NULL CHECK (similarity_score >= 0 AND similarity_score <= 1),
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (cluster_id, ticket_id)
);

-- ----------------------------------------------------------------------------
-- 8. Mock Refunds & Human Approval Queue
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.refunds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    refund_ref TEXT UNIQUE NOT NULL,
    payment_id UUID NOT NULL REFERENCES public.payments(id) ON DELETE RESTRICT,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    ticket_id UUID REFERENCES public.tickets(id) ON DELETE SET NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    reason TEXT NOT NULL,
    refund_type TEXT NOT NULL CHECK (
        refund_type IN ('automatic_ai', 'human_approved', 'manual_admin')
    ),
    status TEXT NOT NULL CHECK (
        status IN ('pending_approval', 'initiated', 'pending', 'completed', 'rejected', 'failed')
    ),
    validation_status TEXT NOT NULL DEFAULT 'not_validated' CHECK (
        validation_status IN ('not_validated', 'verified', 'failed', 'pending', 'inconclusive')
    ),
    idempotency_key TEXT UNIQUE NOT NULL,
    approved_by_admin_id UUID REFERENCES public.admin_users(id) ON DELETE SET NULL,
    is_mock BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS public.human_approval_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    refund_id UUID REFERENCES public.refunds(id) ON DELETE SET NULL,
    payment_id UUID REFERENCES public.payments(id) ON DELETE SET NULL,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    requested_amount NUMERIC(10, 2) NOT NULL CHECK (requested_amount >= 0),
    reason TEXT NOT NULL,
    ai_recommendation TEXT NOT NULL,
    evidence_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    policy_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by_admin_id UUID REFERENCES public.admin_users(id) ON DELETE SET NULL,
    admin_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ
);

-- ----------------------------------------------------------------------------
-- 9. Internal AI Activity Monitor, System Monitoring Events & Incident Links
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ai_activity_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID REFERENCES public.tickets(id) ON DELETE CASCADE,
    incident_id UUID REFERENCES public.incidents(id) ON DELETE CASCADE,
    orchestrator_run_id UUID NOT NULL,
    agent_name TEXT NOT NULL CHECK (
        agent_name IN (
            'orchestrator',
            'understand_agent',
            'classification_agent',
            'retrieve_agent',
            'investigation_agent',
            'resolution_agent',
            'validation_agent',
            'clustering_engine',
            'silent_detector'
        )
    ),
    operation TEXT NOT NULL,
    input_summary TEXT,
    tool_invoked TEXT,
    retrieved_record_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    findings TEXT,
    decision TEXT,
    action_attempted TEXT,
    action_result TEXT,
    validation_outcome TEXT CHECK (
        validation_outcome IS NULL OR validation_outcome IN ('VERIFIED', 'FAILED', 'PENDING', 'INCONCLUSIVE')
    ),
    human_handover BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.system_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info' CHECK (
        severity IN ('info', 'warning', 'error', 'critical')
    ),
    customer_id UUID REFERENCES public.customers(id) ON DELETE SET NULL,
    payment_id UUID REFERENCES public.payments(id) ON DELETE SET NULL,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    checkout_ref TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_for_incident BOOLEAN NOT NULL DEFAULT false,
    incident_id UUID REFERENCES public.incidents(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.incident_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id UUID NOT NULL REFERENCES public.incidents(id) ON DELETE CASCADE,
    record_type TEXT NOT NULL CHECK (
        record_type IN ('payment', 'order', 'system_event', 'ticket')
    ),
    record_id UUID NOT NULL,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (incident_id, record_type, record_id)
);

-- ----------------------------------------------------------------------------
-- 10. Indexes for Performance
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_products_category ON public.products(category_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON public.orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON public.orders(status);
CREATE INDEX IF NOT EXISTS idx_payments_customer ON public.payments(customer_id);
CREATE INDEX IF NOT EXISTS idx_payments_order ON public.payments(order_id);
CREATE INDEX IF NOT EXISTS idx_payments_checkout_ref ON public.payments(checkout_ref);
CREATE INDEX IF NOT EXISTS idx_payments_status ON public.payments(status);
CREATE INDEX IF NOT EXISTS idx_refunds_payment ON public.refunds(payment_id);
CREATE INDEX IF NOT EXISTS idx_refunds_customer ON public.refunds(customer_id);
CREATE INDEX IF NOT EXISTS idx_tickets_customer ON public.tickets(customer_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON public.tickets(status);
CREATE INDEX IF NOT EXISTS idx_tickets_cluster ON public.tickets(cluster_id);
CREATE INDEX IF NOT EXISTS idx_ai_events_ticket ON public.ai_activity_events(ticket_id);
CREATE INDEX IF NOT EXISTS idx_ai_events_incident ON public.ai_activity_events(incident_id);
CREATE INDEX IF NOT EXISTS idx_system_events_type_unprocessed
    ON public.system_events(event_type, processed_for_incident);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON public.human_approval_requests(status);

-- ----------------------------------------------------------------------------
-- 11. Automatic updated_at Triggers
-- ----------------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_cart_items_updated_at ON public.cart_items;
CREATE TRIGGER trg_cart_items_updated_at
    BEFORE UPDATE ON public.cart_items
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_orders_updated_at ON public.orders;
CREATE TRIGGER trg_orders_updated_at
    BEFORE UPDATE ON public.orders
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_deliveries_updated_at ON public.deliveries;
CREATE TRIGGER trg_deliveries_updated_at
    BEFORE UPDATE ON public.deliveries
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_semantic_clusters_updated_at ON public.semantic_clusters;
CREATE TRIGGER trg_semantic_clusters_updated_at
    BEFORE UPDATE ON public.semantic_clusters
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_tickets_updated_at ON public.tickets;
CREATE TRIGGER trg_tickets_updated_at
    BEFORE UPDATE ON public.tickets
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 12. Row Level Security (Deny Direct Anon Browser Access)
-- ----------------------------------------------------------------------------
-- Backend uses SUPABASE_SERVICE_ROLE_KEY which bypasses RLS safely.
-- Frontend NEVER accesses Supabase tables directly.
ALTER TABLE public.system_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.products ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cart_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.semantic_clusters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cluster_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.human_approval_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_activity_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.incident_records ENABLE ROW LEVEL SECURITY;
