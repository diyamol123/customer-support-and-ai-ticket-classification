export interface Category {
  id: string;
  name: string;
  slug: string;
  description: string | null;
}

export interface Product {
  id: string;
  category_id: string;
  category_name: string | null;
  category_slug: string | null;
  sku: string;
  name: string;
  slug: string;
  description: string;
  price: number;
  stock_quantity: number;
  image_url: string | null;
  is_active: boolean;
  currency: string;
}

export interface CustomerUser {
  id: string;
  full_name: string;
  email: string;
  phone?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  actor_type: string;
  role: string;
  user: CustomerUser;
}

export interface CartItem {
  id: string;
  product_id: string;
  sku: string;
  name: string;
  slug: string;
  image_url: string | null;
  unit_price: number;
  quantity: number;
  subtotal: number;
  stock_quantity: number;
  currency: string;
}

export interface CartResponse {
  valid: boolean;
  issues: string[];
  items: CartItem[];
  item_count: number;
  total_amount: number;
  currency: string;
}

export interface OrderItem {
  id: string;
  order_id: string;
  product_id: string;
  product_name: string;
  unit_price: number;
  quantity: number;
  subtotal: number;
}

export interface Delivery {
  id: string;
  order_id: string;
  tracking_number: string;
  carrier: string;
  status: string;
  estimated_delivery_at: string | null;
  actual_delivery_at: string | null;
  delay_reason: string | null;
  current_hub: string | null;
  updated_at: string;
}

export interface Payment {
  id: string;
  payment_ref: string;
  customer_id: string;
  order_id: string | null;
  checkout_ref: string;
  amount: number;
  currency: string;
  payment_method: string;
  status: string;
  is_mock: boolean;
  mock_notice?: string;
  failure_reason: string | null;
  demo_scenario: string | null;
  created_at: string;
}

export interface Refund {
  id: string;
  refund_ref: string;
  payment_id: string;
  order_id: string | null;
  customer_id: string;
  ticket_id: string | null;
  amount: number;
  currency: string;
  reason: string;
  refund_type: string;
  status: string;
  validation_status: string;
  is_mock: boolean;
  mock_notice?: string;
  created_at: string;
  completed_at: string | null;
}

export interface Order {
  id: string;
  order_number: string;
  customer_id: string;
  checkout_ref: string | null;
  total_amount: number;
  status: string;
  shipping_address: string;
  demo_scenario: string | null;
  created_at: string;
  updated_at: string;
  items?: OrderItem[];
  delivery?: Delivery | null;
  payments?: Payment[];
  refunds?: Refund[];
}

export type DemoScenarioCode =
  | "scenario_a"
  | "scenario_b"
  | "scenario_c"
  | "scenario_d"
  | "scenario_e";

export type PaymentMethodCode = "mock_upi" | "mock_card" | "mock_netbanking";

export interface CheckoutResponse {
  outcome: string;
  demo_scenario: DemoScenarioCode;
  checkout_ref: string;
  payment_status: string;
  order_created: boolean;
  message: string;
  is_mock: boolean;
  mock_notice: string;
  payments: Payment[];
  order: Order | null;
  refund: Refund | null;
}

export interface DemoScenarioInfo {
  code: DemoScenarioCode;
  title: string;
  description: string;
}

export interface RecommendedProduct {
  id: string;
  sku: string;
  name: string;
  slug: string;
  price: number;
  stock_quantity: number;
  image_url: string | null;
  currency: string;
}

export interface TicketAttachment {
  name: string;
  mime_type: "image/png" | "image/jpeg" | "image/webp";
  size_bytes?: number;
  data_url: string;
}

export interface TicketMessage {
  id: string;
  ticket_id: string;
  sender_type: "customer" | "support" | "admin";
  message: string;
  created_at: string;
  recommended_products?: RecommendedProduct[];
  attachments?: TicketAttachment[];
  transaction_reference?: string | null;
}

export interface AdminTicketMessage extends TicketMessage {
  is_customer_visible?: boolean;
}

export interface SupportGuidance {
  handling_complexity: string;
  attention_tier: string;
  handling_window: string;
  guidance_note: string;
}

export interface HelpdeskTicket {
  id: string;
  ticket_number: string;
  channel: "chat" | "email_sim";
  subject: string;
  description: string;
  order_id: string | null;
  payment_id: string | null;
  status: string;
  customer_safe_status: string;
  customer_safe_reply: string | null;
  support_guidance?: SupportGuidance;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  messages: TicketMessage[];
  attachments?: TicketAttachment[];
  transaction_reference?: string | null;
}

export interface HelpdeskContextResponse {
  orders: {
    id: string;
    order_number: string;
    total_amount: number;
    status: string;
    created_at: string;
  }[];
  payments: Payment[];
  refunds: Refund[];
}

export interface AdminUser {
  id: string;
  full_name: string;
  email: string;
  role: string;
}

export interface AdminAuthResponse {
  access_token: string;
  token_type: string;
  actor_type: string;
  role: string;
  user: AdminUser;
}

export interface AdminOrderSummary {
  id: string;
  order_number: string;
  status: string;
  total_amount: number;
  shipping_address: string;
  created_at: string;
}

export interface AdminTicket {
  id: string;
  ticket_number: string;
  customer_id: string;
  order_id: string | null;
  payment_id: string | null;
  channel: "chat" | "email_sim";
  subject: string;
  description: string;
  category: string | null;
  department: string | null;
  priority: string;
  urgency: string;
  status: string;
  customer_safe_status: string;
  customer_safe_reply: string | null;
  frustration_score: number | null;
  frustration_signals: string[];
  ai_summary: Record<string, unknown>;
  cluster_id: string | null;
  incident_id: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface AIActivityEvent {
  id: string;
  ticket_id: string | null;
  incident_id: string | null;
  orchestrator_run_id: string;
  agent_name: string;
  operation: string;
  input_summary: string | null;
  tool_invoked: string | null;
  retrieved_record_refs: string[];
  evidence: Record<string, unknown>;
  findings: string | null;
  decision: string | null;
  action_attempted: string | null;
  action_result: string | null;
  validation_outcome: "VERIFIED" | "FAILED" | "PENDING" | "INCONCLUSIVE" | null;
  human_handover: boolean;
  created_at: string;
}

export interface HumanApprovalRequest {
  id: string;
  ticket_id: string;
  refund_id: string | null;
  payment_id: string | null;
  customer_id: string;
  requested_amount: number;
  reason: string;
  ai_recommendation: string;
  evidence_snapshot: Record<string, unknown>;
  policy_references: string[];
  status: "pending" | "approved" | "rejected";
  reviewed_by_admin_id: string | null;
  admin_notes: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface ApprovalDecisionResponse {
  decision: "approved" | "rejected";
  approval: HumanApprovalRequest;
  refund: Refund | null;
  ticket: AdminTicket;
  validation_outcome: string | null;
}

export interface ClusterGrowthPoint {
  timestamp: string;
  complaint_count: number;
  ticket_number: string;
  similarity_score: number;
}

export interface SemanticCluster {
  id: string;
  cluster_code: string;
  label: string;
  summary: string;
  category: string;
  complaint_count: number;
  similarity_threshold: number;
  investigation_status:
    | "monitoring"
    | "investigating"
    | "root_cause_verified"
    | "no_common_cause"
    | "closed";
  verified_root_cause: string | null;
  incident_id: string | null;
  growth_history: ClusterGrowthPoint[];
  created_at: string;
  updated_at: string;
}

export interface ClusterMemberTicket {
  id: string;
  ticket_number: string;
  subject: string;
  description: string;
  channel: string;
  status: string;
  category: string | null;
  customer_id: string;
  customer_name: string;
  customer_email: string;
  similarity_score: number;
  created_at: string;
}

export interface Incident {
  id: string;
  incident_code: string;
  incident_type: string;
  detection_source: "silent_detector" | "cluster_trigger" | "manual_admin";
  severity: "info" | "warning" | "high" | "critical";
  affected_transaction_count: number;
  affected_customer_count: number;
  evidence_summary: Record<string, unknown>;
  investigation_status: string;
  verified_cause: string | null;
  recommended_action: string | null;
  status:
    | "detected"
    | "investigating"
    | "confirmed"
    | "mitigating"
    | "resolved"
    | "closed"
    | "open"
    | "acknowledged"
    | "mitigated"
    | "dismissed";
  cluster_id: string | null;
  detected_at: string;
  resolved_at: string | null;
}

export interface ClusterDetailResponse {
  cluster: SemanticCluster;
  member_tickets: ClusterMemberTicket[];
  linked_incident: Incident | null;
  ai_events: AIActivityEvent[];
}

export interface ClusterGroupResolveResponse {
  cluster: SemanticCluster;
  total_member_tickets: number;
  resolved_count: number;
  already_resolved_count: number;
  pending_approval_count: number;
  escalated_count: number;
  resolution_note: string;
  executed_by: string;
}

export interface ClusterRunResponse {
  orchestrator_run_id: string;
  thresholds: {
    similarity_threshold: number;
    auto_investigate_cluster_size: number;
  };
  processed_ticket_count: number;
  clusters_created_count: number;
  clusters_updated_count: number;
  incidents_created: Incident[];
  incident_count: number;
  no_common_cause_count: number;
  clusters: SemanticCluster[];
}

export interface IncidentRecordLink {
  id: string;
  incident_id: string;
  record_type: "payment" | "order" | "system_event" | "ticket";
  record_id: string;
  notes: string | null;
  created_at: string;
}

export interface IncidentDetailResponse {
  incident: Incident;
  affected_records: IncidentRecordLink[];
  affected_payments: Payment[];
  affected_customers: CustomerUser[];
  linked_tickets: {
    id: string;
    ticket_number: string;
    customer_id: string;
    subject: string;
    status: string;
    created_at: string;
  }[];
  ai_events: AIActivityEvent[];
}

export interface SilentScanGroupSummary {
  event_type: string;
  candidate_count: number;
  confirmed_count: number;
  tier: string;
  incident_created: boolean;
  incident_code?: string;
}

export interface SilentScanResponse {
  detector_mode: string;
  orchestrator_run_id: string;
  thresholds: {
    individual: number;
    monitor: number;
    warning: number;
    incident: number;
  };
  scanned_unprocessed_events: number;
  groups: SilentScanGroupSummary[];
  incidents_created: Incident[];
  incident_count: number;
}

export interface SilentRemediateResponse {
  incident: Incident;
  total_affected_payments: number;
  proactive_tickets_created: number;
  auto_refunded_count: number;
  pending_approval_count: number;
  already_handled_count: number;
  escalated_count: number;
  executed_by: string;
}

export interface GuardrailScorecard {
  total_tickets: number;
  resolved_tickets: number;
  escalated_tickets: number;
  high_frustration_tickets: number;
  validation_verified_rate: number;
  verified_refund_count: number;
  completed_refund_count: number;
  high_value_approvals_enforced: number;
  unauthorized_high_value_auto_payouts: number;
  silent_incidents_caught: number;
  cluster_incidents_caught: number;
  silent_customers_protected: number;
  recovered_orders_count?: number;
  revenue_saved_inr?: number;
  reclassified_tickets_count?: number;
}

export interface ClusterMapPoint {
  ticket_id: string;
  ticket_number: string;
  subject: string;
  category: string | null;
  status: string;
  cluster_id: string;
  cluster_code: string;
  cluster_label: string;
  x: number;
  y: number;
}

export interface AdminOverviewResponse {
  guardrail_scorecard: GuardrailScorecard;
  cluster_map_points: ClusterMapPoint[];
}

export interface OrderRecoveryResponse {
  decision: "order_recovered";
  approval: HumanApprovalRequest;
  order: {
    id: string;
    order_number: string;
    total_amount: number;
    status: string;
  };
  delivery: {
    id: string;
    tracking_number: string;
    carrier: string;
    status: string;
  };
  refund: Refund;
  ticket: AdminTicket;
  validation_outcome: string | null;
  revenue_saved_inr: number;
}

export interface PolicySimulationResponse {
  simulated_threshold_inr: number;
  current_configured_threshold_inr: number;
  total_refund_cases_analyzed: number;
  would_auto_resolve_count: number;
  would_require_human_count: number;
  automation_rate_pct: number;
  autonomous_exposure_inr: number;
  human_gated_exposure_inr: number;
  estimated_agent_hours_saved: number;
  current_auto_resolve_count: number;
  delta_auto_resolved_vs_current: number;
  superseded_recovered_orders_count: number;
  read_only_simulation: boolean;
}

export interface PredictiveIntelligence {
  prediction_result?: string;
  escalation_risk: "low" | "elevated" | "high" | "critical";
  escalation_score: number;
  sla_breach_risk: "low" | "elevated" | "high";
  reopen_risk: "low" | "elevated" | "high";
  resolution_complexity?: "low" | "medium" | "high";
  repeat_complaint: boolean;
  recommended_action: string;
  explanation?: string;
  risk_drivers: string[];
  historical_outcome_sample_size: number;
  historical_escalation_rate_observed: number | null;
  probability_calibrated: boolean;
  model_type: string;
  calibration_note: string;
}

export interface TicketSlaState {
  priority: string;
  target_minutes: number;
  resolution_target_minutes?: number;
  response_target_minutes?: number;
  response_remaining_minutes?: number;
  response_deadline_at?: string;
  response_sla_state?: string;
  elapsed_minutes: number;
  remaining_minutes: number;
  deadline_at: string;
  sla_state: "on_track" | "at_risk" | "breached" | "met" | "breached_resolved";
  breach_warning: boolean;
  deterministic_escalation_triggered: boolean;
  ai_escalation_recommended: boolean;
  escalation_history: {
    timestamp: string;
    trigger: string;
    reason: string;
  }[];
}

export interface CustomerMemoryContext {
  retention_opt_out: boolean;
  prior_ticket_count: number;
  matching_prior_count?: number;
  recent_tickets: {
    ticket_number: string;
    category: string | null;
    status: string;
    subject: string;
    customer_safe_status: string;
    created_at: string;
  }[];
  repeat_issue_detected: boolean;
  reopened_complaint_detected: boolean;
  previous_resolutions: {
    refund_ref: string;
    amount: number;
    status: string;
    refund_type: string;
    created_at: string;
  }[];
  previously_attempted_resolutions?: {
    ticket_number: string;
    category: string | null;
    status: string;
    resolution_outcome: string;
    created_at: string;
  }[];
  communication_preference: string;
  corrected_notes: string;
}

export interface FraudIndicator {
  code: string;
  severity: "low" | "medium" | "high";
  detail: string;
}

export interface FraudSignalsSummary {
  risk_level: "none" | "low" | "medium" | "high";
  risk_score: number;
  indicators: FraudIndicator[];
  requires_human_review: boolean;
  recommended_investigation?: string;
  review_status?: "pending_review" | "cleared" | "escalated";
  auto_labeled_fraud: boolean;
  review_notice: string;
}

export interface RagCitation {
  doc_id: string;
  source_title: string;
  section: string;
  last_updated: string;
  version?: string;
  relevance_score: number;
  source_type: string;
  snippet: string;
}

export interface RagResult {
  citations: RagCitation[];
  evidence_sufficiency: "sufficient" | "partial" | "insufficient";
  confidence: number;
  needs_escalation: boolean;
}

export interface TicketCopilotBrief {
  ticket_id: string;
  ticket_number: string;
  case_summary: string;
  customer_history_summary?: string;
  verified_evidence: {
    confirmed_issue: string;
    payment_ref: string | null;
    payment_status: string;
    payment_amount: number | null;
    order_number: string | null;
    order_status: string;
    delivery_tracking: string | null;
    delivery_status: string | null;
    refund_ref: string | null;
    refund_status: string;
    conflicts_detected: boolean;
    policy_codes: string[];
  };
  evidence_breakdown?: {
    verified_database_facts: string[];
    customer_statements: string[];
    ai_recommendations: string[];
    actions_requiring_approval: string[];
  };
  previous_similar_incidents?: {
    id: string;
    incident_code: string;
    incident_type: string;
    severity: string;
    status: string;
    verified_cause: string | null;
  }[];
  suggested_followup_questions?: string[];
  suggested_next_steps: string[];
  suggested_customer_reply: string;
  requires_agent_review: boolean;
  execution_status: string;
  llm_used: boolean;
  predictive_intelligence: PredictiveIntelligence;
  sla: TicketSlaState;
  customer_memory: CustomerMemoryContext;
  fraud_signals: FraudSignalsSummary;
  rag: RagResult;
}

export interface CrossSignalCorrelation {
  correlation_id: string;
  signature: string;
  title: string;
  incident_category?: string;
  confidence_level?: number;
  certainty_type: "confirmed_technical_cause" | "suspected_correlation";
  certainty_label: string;
  confirmed_facts?: string[];
  observed_correlations?: string[];
  suspected_root_causes?: string[];
  verified_root_causes?: string[];
  related_incident_ids?: string[];
  severity: string;
  signal_sources: string[];
  affected_customer_count: number;
  affected_customers: { id: string; full_name: string; email: string }[];
  related_transactions: {
    payment_refs: string[];
    order_numbers: string[];
    refund_refs: string[];
    ticket_numbers: string[];
  };
  common_system_events: { event_type: string; severity: string; count: number }[];
  connecting_evidence: string[];
  first_observed_at: string | null;
  latest_observed_at: string | null;
  possible_root_cause: string;
  recommended_investigation: string;
  linked_incident_id: string | null;
  linked_incident_code: string | null;
}

export interface CrossSignalResponse {
  correlations: CrossSignalCorrelation[];
  summary: {
    total_correlations: number;
    confirmed_technical_causes: number;
    suspected_correlations: number;
    signals_evaluated: Record<string, number>;
  };
}

export interface SlaSummaryResponse {
  sla_targets_minutes: {
    critical: number;
    high: number;
    medium: number;
    low: number;
  };
  response_targets_minutes?: {
    critical: number;
    high: number;
    medium: number;
    low: number;
  };
  summary: {
    total_tickets: number;
    active_tickets: number;
    breached_active: number;
    at_risk_active: number;
  };
  department_workloads: {
    department: string;
    active_tickets: number;
    resolved_tickets: number;
    escalated_tickets: number;
    breached_count: number;
    at_risk_count: number;
  }[];
  sla_watch_tickets: (TicketSlaState & {
    ticket_id: string;
    ticket_number: string;
    subject: string;
    department: string;
    status: string;
  })[];
}

export interface RiskSignalTicket {
  ticket_id: string;
  ticket_number: string;
  customer_id: string;
  subject: string;
  status: string;
  risk_level: string;
  risk_score: number;
  requires_human_review: boolean;
  review_status?: "pending_review" | "cleared" | "escalated";
  recommended_investigation?: string;
  indicators: FraudIndicator[];
  created_at: string;
}

export interface EvalCaseResult {
  case_id: string;
  suite_tag: string;
  title: string;
  subject: string;
  description: string;
  scenario: string;
  expected_category: string | null;
  predicted_category: string;
  initial_category: string;
  expected_department?: string | null;
  actual_department?: string;
  additional_departments?: string[];
  predicted_secondary_issues: string[];
  expected_priority: string | null;
  predicted_priority: string;
  extracted_entities?: Record<string, unknown>;
  confidence: number | null;
  needs_low_confidence_review: boolean;
  corrected_by_evidence: boolean;
  evidence_used: {
    confirmed_issue: string | null;
    refs: string[];
    policy_codes: string[];
    conflicts_detected: boolean;
  };
  agent_decisions: {
    agent_name: string;
    operation: string;
    decision: string | null;
    findings: string | null;
    validation_outcome: string | null;
    retrieved_record_refs: string[];
  }[];
  final_result: {
    plan: string;
    escalated: boolean;
    validation_outcome: string | null;
  };
  checks: {
    metric: string;
    expected: unknown;
    actual: unknown;
    ok: boolean;
  }[];
  passed: boolean;
}

export interface EvalLabRunResponse {
  dataset_version: string;
  read_only_dry_run: boolean;
  total_cases: number;
  passed_count: number;
  failed_count: number;
  pass_rate_pct: number;
  results: EvalCaseResult[];
}

export interface ReconciliationAttempt {
  id: string;
  payment_id: string;
  order_id: string | null;
  attempt_number: number;
  initiated_by: string;
  outcome: string;
  reason: string | null;
  created_at: string;
}

export interface ReconciliationCase {
  payment_id: string;
  payment_ref: string;
  customer_id: string;
  customer_name?: string;
  customer_email?: string;
  checkout_ref: string;
  amount: number;
  payment_status: string;
  order_id: string | null;
  order_number: string | null;
  refund_id: string | null;
  refund_ref: string | null;
  refund_status: string | null;
  failure_mode: string;
  reconciliation_status:
    | "payment_verified"
    | "order_missing"
    | "recovery_pending"
    | "recovery_in_progress"
    | "order_recovered"
    | "recovery_failed"
    | "refund_pending"
    | "human_review_required";
  eligible_for_recovery: boolean;
  checkout_snapshot: Record<string, unknown>;
  failure_reason: string | null;
  verification_notes: string | null;
  case_code: string;
  case_id: string | null;
  recovered_at: string | null;
  created_at: string | null;
  recovery_attempts?: ReconciliationAttempt[];
}

export interface ReconciliationListResponse {
  cases: ReconciliationCase[];
  summary: {
    total_payments_scanned: number;
    unmatched_succeeded_payments: number;
    orders_recovered: number;
    recovery_failures: number;
    pending_reconciliation: number;
    refund_fallback_cases: number;
    human_review_required: number;
  };
}

export interface ReconciliationDetailResponse {
  case: ReconciliationCase;
  payment: Payment | null;
  order: Order | null;
  system_events: Record<string, unknown>[];
  recovery_attempts: ReconciliationAttempt[];
  linked_tickets: {
    id: string;
    ticket_number: string;
    subject: string;
    status: string;
    created_at: string;
  }[];
}

export interface AdminKnowledgeQueryResponse extends RagResult {
  query: string;
  passages_scanned: number;
}

export interface CustomerPrivacyPreferences {
  communication_preference: "standard_concise" | "detailed_updates" | "priority_callback";
  retention_opt_out: boolean;
  updated_at: string | null;
}

export interface AdminTicketPredictionRow {
  ticket_id: string;
  ticket_number: string;
  customer_id?: string | null;
  subject?: string | null;
  category: string | null;
  department: string | null;
  priority: string | null;
  frustration_score?: number | null;
  status: string;
  created_at?: string | null;
  prediction: PredictiveIntelligence;
}

export interface AdminTicketPredictionsResponse {
  predictions: AdminTicketPredictionRow[];
  count: number;
  requested_by: string;
}

export interface CustomerIntelligenceDirectoryItem {
  id: string;
  full_name: string;
  email: string;
  ticket_count: number;
  order_count: number;
  refund_count: number;
  repeat_signal: boolean;
  created_at?: string | null;
}

export interface CustomerIntelligenceDirectoryResponse {
  customers: CustomerIntelligenceDirectoryItem[];
  count: number;
  requested_by: string;
}

export interface CustomerIntelligenceDetailResponse {
  customer: {
    id: string;
    full_name: string;
    email: string;
  };
  memory_context: CustomerMemoryContext;
  requested_by: string;
}
