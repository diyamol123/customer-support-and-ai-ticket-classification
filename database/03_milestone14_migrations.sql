-- ============================================================================
-- ZENDORA — MILESTONE 14 ENTERPRISE INTELLIGENCE & RECONCILIATION MIGRATION
-- ============================================================================
-- Safe, idempotent migration script for Supabase Hosted PostgreSQL.
-- Preserves all existing tables, rows, and RLS policies while adding:
--   - Payment-to-order reconciliation & idempotent order recovery tables
--   - Predictive support, multi-label issue, SLA policy/event, and fraud tables
--   - Incident lifecycle expansion (detected..closed), evidence & grouping
--   - Customer memory privacy/context & versioned AI evaluation lab tables
--   - Pending payment state support & cross-signal detection_source
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Backward-Compatible Constraint Extensions on Existing Tables
-- ----------------------------------------------------------------------------
DO $$
BEGIN
    -- Allow 'pending' mock payment status alongside existing values
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'payments_status_check') THEN
        ALTER TABLE public.payments DROP CONSTRAINT payments_status_check;
    END IF;
    ALTER TABLE public.payments
        ADD CONSTRAINT payments_status_check CHECK (
            status IN ('initiated', 'pending', 'succeeded', 'failed', 'refunded', 'partially_refunded')
        );

    -- Expand incidents lifecycle statuses (preserving open/acknowledged/mitigated/dismissed)
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'incidents_status_check') THEN
        ALTER TABLE public.incidents DROP CONSTRAINT incidents_status_check;
    END IF;
    ALTER TABLE public.incidents
        ADD CONSTRAINT incidents_status_check CHECK (
            status IN (
                'detected',
                'investigating',
                'confirmed',
                'mitigating',
                'resolved',
                'closed',
                'open',
                'acknowledged',
                'mitigated',
                'dismissed'
            )
        );

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'incidents_investigation_status_check') THEN
        ALTER TABLE public.incidents DROP CONSTRAINT incidents_investigation_status_check;
    END IF;
    ALTER TABLE public.incidents
        ADD CONSTRAINT incidents_investigation_status_check CHECK (
            investigation_status IN (
                'detected',
                'investigating',
                'confirmed',
                'mitigating',
                'false_positive',
                'resolved',
                'closed'
            )
        );

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'incidents_detection_source_check') THEN
        ALTER TABLE public.incidents DROP CONSTRAINT incidents_detection_source_check;
    END IF;
    ALTER TABLE public.incidents
        ADD CONSTRAINT incidents_detection_source_check CHECK (
            detection_source IN ('silent_detector', 'cluster_trigger', 'manual_admin', 'cross_signal')
        );

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'incident_records_record_type_check') THEN
        ALTER TABLE public.incident_records DROP CONSTRAINT incident_records_record_type_check;
    END IF;
    ALTER TABLE public.incident_records
        ADD CONSTRAINT incident_records_record_type_check CHECK (
            record_type IN ('payment', 'order', 'delivery', 'refund', 'system_event', 'ticket')
        );
END $$;

ALTER TABLE public.incidents
    ADD COLUMN IF NOT EXISTS incident_category TEXT,
    ADD COLUMN IF NOT EXISTS confidence_level NUMERIC(4, 3),
    ADD COLUMN IF NOT EXISTS parent_incident_id UUID REFERENCES public.incidents(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS first_observed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS last_observed_at TIMESTAMPTZ;

ALTER TABLE public.policies
    ADD COLUMN IF NOT EXISTS version TEXT NOT NULL DEFAULT '1.0',
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

-- ----------------------------------------------------------------------------
-- 2. Module 3 — Payment-to-Order Reconciliation & Idempotent Order Recovery
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.payment_reconciliation_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_code TEXT UNIQUE NOT NULL,
    payment_id UUID UNIQUE NOT NULL REFERENCES public.payments(id) ON DELETE CASCADE,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    recovered_order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    refund_id UUID REFERENCES public.refunds(id) ON DELETE SET NULL,
    ticket_id UUID REFERENCES public.tickets(id) ON DELETE SET NULL,
    checkout_ref TEXT NOT NULL,
    failure_mode TEXT NOT NULL CHECK (
        failure_mode IN (
            'payment_succeeded_order_creation_failed',
            'payment_succeeded_order_missing',
            'payment_succeeded_order_timeout',
            'payment_succeeded_order_db_failed',
            'duplicate_payment_callback',
            'multiple_succeeded_same_checkout',
            'order_exists_payment_inconsistent',
            'payment_pending_unconfirmed',
            'payment_failed_no_order',
            'reconciled_ok'
        )
    ),
    reconciliation_status TEXT NOT NULL DEFAULT 'payment_verified' CHECK (
        reconciliation_status IN (
            'payment_verified',
            'order_missing',
            'recovery_pending',
            'recovery_in_progress',
            'order_recovered',
            'recovery_failed',
            'refund_pending',
            'human_review_required'
        )
    ),
    idempotency_key TEXT UNIQUE NOT NULL,
    checkout_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    verification_notes TEXT,
    failure_reason TEXT,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    recovered_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.recovery_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reconciliation_case_id UUID REFERENCES public.payment_reconciliation_cases(id) ON DELETE CASCADE,
    payment_id UUID NOT NULL REFERENCES public.payments(id) ON DELETE CASCADE,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    idempotency_key TEXT UNIQUE NOT NULL,
    attempt_number INTEGER NOT NULL DEFAULT 1 CHECK (attempt_number >= 1),
    initiated_by TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (
        outcome IN ('succeeded', 'already_recovered', 'failed', 'escalated_human_review', 'refund_fallback')
    ),
    reason TEXT,
    verification_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 3. Module 1 & 5 — Predictive Support & Multi-Label Classification
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ticket_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID UNIQUE NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    prediction_result TEXT NOT NULL,
    escalation_risk TEXT NOT NULL CHECK (escalation_risk IN ('low', 'elevated', 'high', 'critical')),
    escalation_score NUMERIC(4, 3) NOT NULL CHECK (escalation_score >= 0 AND escalation_score <= 1),
    sla_breach_risk TEXT NOT NULL CHECK (sla_breach_risk IN ('low', 'elevated', 'high')),
    reopen_risk TEXT NOT NULL CHECK (reopen_risk IN ('low', 'elevated', 'high')),
    resolution_complexity TEXT NOT NULL CHECK (resolution_complexity IN ('low', 'medium', 'high')),
    repeat_complaint BOOLEAN NOT NULL DEFAULT false,
    recommended_action TEXT NOT NULL,
    explanation TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    probability_calibrated BOOLEAN NOT NULL DEFAULT false,
    model_type TEXT NOT NULL DEFAULT 'feature_risk_heuristic_v2',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.ticket_issue_labels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    department TEXT NOT NULL,
    label_role TEXT NOT NULL CHECK (label_role IN ('primary', 'secondary', 'additional')),
    confidence NUMERIC(4, 3) CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    cues JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ticket_id, category, label_role)
);

-- ----------------------------------------------------------------------------
-- 4. Module 2 — Structured Incident Evidence & Audit Timeline
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.incident_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id UUID NOT NULL REFERENCES public.incidents(id) ON DELETE CASCADE,
    evidence_kind TEXT NOT NULL CHECK (
        evidence_kind IN ('confirmed_fact', 'observed_correlation', 'suspected_root_cause', 'verified_root_cause', 'status_change')
    ),
    source_table TEXT,
    source_ref TEXT,
    summary TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    recorded_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 5. Module 6 — Configurable SLA Policies & Deterministic SLA Audit Events
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sla_policies (
    priority TEXT PRIMARY KEY CHECK (priority IN ('critical', 'high', 'medium', 'low')),
    response_target_minutes INTEGER NOT NULL CHECK (response_target_minutes >= 5),
    resolution_target_minutes INTEGER NOT NULL CHECK (resolution_target_minutes >= 5),
    warning_ratio NUMERIC(3, 2) NOT NULL DEFAULT 0.75,
    auto_escalate_on_breach BOOLEAN NOT NULL DEFAULT true,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO public.sla_policies (priority, response_target_minutes, resolution_target_minutes) VALUES
    ('critical', 5, 15),
    ('high', 15, 60),
    ('medium', 60, 240),
    ('low', 240, 1440)
ON CONFLICT (priority) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.sla_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK (
        event_type IN ('response_warning', 'response_breach', 'resolution_warning', 'resolution_breach', 'deterministic_escalation', 'ai_escalation_recommended')
    ),
    priority TEXT NOT NULL,
    elapsed_minutes INTEGER NOT NULL DEFAULT 0,
    target_minutes INTEGER NOT NULL DEFAULT 60,
    triggered_by TEXT NOT NULL,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 6. Module 7 — Scoped Customer Memory & Conversation Intelligence
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.customer_support_context (
    customer_id UUID PRIMARY KEY REFERENCES public.customers(id) ON DELETE CASCADE,
    communication_preference TEXT NOT NULL DEFAULT 'standard_concise',
    retention_opt_out BOOLEAN NOT NULL DEFAULT false,
    corrected_notes TEXT NOT NULL DEFAULT '',
    last_resolution_summary TEXT,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 7. Module 9 — Neutral Fraud & Abuse Risk Signals
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.fraud_risk_signals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_id UUID UNIQUE NOT NULL REFERENCES public.tickets(id) ON DELETE CASCADE,
    customer_id UUID NOT NULL REFERENCES public.customers(id) ON DELETE RESTRICT,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('none', 'low', 'medium', 'high')),
    risk_score INTEGER NOT NULL DEFAULT 0 CHECK (risk_score >= 0 AND risk_score <= 100),
    indicators JSONB NOT NULL DEFAULT '[]'::jsonb,
    recommended_investigation TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending_review' CHECK (
        review_status IN ('pending_review', 'cleared', 'escalated')
    ),
    reviewed_by_admin_id UUID REFERENCES public.admin_users(id) ON DELETE SET NULL,
    review_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 8. Module 10 — Versioned AI Evaluation Lab Cases
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.ai_evaluation_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_code TEXT UNIQUE NOT NULL,
    dataset_version TEXT NOT NULL DEFAULT 'v1.0-zendora-regression',
    suite_tag TEXT NOT NULL DEFAULT 'custom',
    title TEXT NOT NULL,
    subject TEXT NOT NULL,
    description TEXT NOT NULL,
    scenario TEXT NOT NULL DEFAULT 'clean_account',
    expected_category TEXT,
    expected_department TEXT,
    expected_priority TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ----------------------------------------------------------------------------
-- 9. Performance Indexes, Triggers & Row Level Security
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_reconciliation_status
    ON public.payment_reconciliation_cases(reconciliation_status);
CREATE INDEX IF NOT EXISTS idx_reconciliation_customer
    ON public.payment_reconciliation_cases(customer_id);
CREATE INDEX IF NOT EXISTS idx_reconciliation_checkout
    ON public.payment_reconciliation_cases(checkout_ref);
CREATE INDEX IF NOT EXISTS idx_recovery_attempts_payment
    ON public.recovery_attempts(payment_id);
CREATE INDEX IF NOT EXISTS idx_ticket_predictions_escalation
    ON public.ticket_predictions(escalation_risk);
CREATE INDEX IF NOT EXISTS idx_ticket_issue_labels_ticket
    ON public.ticket_issue_labels(ticket_id);
CREATE INDEX IF NOT EXISTS idx_incident_evidence_incident
    ON public.incident_evidence(incident_id);
CREATE INDEX IF NOT EXISTS idx_sla_events_ticket
    ON public.sla_events(ticket_id);
CREATE INDEX IF NOT EXISTS idx_fraud_signals_status
    ON public.fraud_risk_signals(review_status, risk_level);

DROP TRIGGER IF EXISTS trg_reconciliation_updated_at ON public.payment_reconciliation_cases;
CREATE TRIGGER trg_reconciliation_updated_at
    BEFORE UPDATE ON public.payment_reconciliation_cases
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_ticket_predictions_updated_at ON public.ticket_predictions;
CREATE TRIGGER trg_ticket_predictions_updated_at
    BEFORE UPDATE ON public.ticket_predictions
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_fraud_signals_updated_at ON public.fraud_risk_signals;
CREATE TRIGGER trg_fraud_signals_updated_at
    BEFORE UPDATE ON public.fraud_risk_signals
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.payment_reconciliation_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recovery_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_predictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_issue_labels ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.incident_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sla_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sla_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.customer_support_context ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fraud_risk_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_evaluation_cases ENABLE ROW LEVEL SECURITY;
