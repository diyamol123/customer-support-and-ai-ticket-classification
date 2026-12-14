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
  status: "open" | "acknowledged" | "mitigated" | "resolved" | "dismissed";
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
