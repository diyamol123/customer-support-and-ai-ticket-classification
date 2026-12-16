import type {
  AdminAuthResponse,
  AdminKnowledgeQueryResponse,
  AdminOrderSummary,
  AdminOverviewResponse,
  AdminTicket,
  AdminTicketMessage,
  AdminTicketPredictionsResponse,
  AdminUser,
  AIActivityEvent,
  ApprovalDecisionResponse,
  ClusterDetailResponse,
  ClusterGroupResolveResponse,
  ClusterRunResponse,
  CrossSignalResponse,
  CustomerIntelligenceDetailResponse,
  CustomerIntelligenceDirectoryResponse,
  EvalLabRunResponse,
  HumanApprovalRequest,
  Incident,
  IncidentDetailResponse,
  OrderRecoveryResponse,
  PolicySimulationResponse,
  ReconciliationDetailResponse,
  ReconciliationListResponse,
  Refund,
  RiskSignalTicket,
  SemanticCluster,
  SilentRemediateResponse,
  SilentScanResponse,
  SlaSummaryResponse,
  TicketAttachment,
  TicketCopilotBrief,
} from "./types";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export const ADMIN_TOKEN_KEY = "zendora_admin_token";
export const ADMIN_USER_KEY = "zendora_admin_user";

export class AdminApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function getStoredAdminAuth(): { token: string; user: AdminUser } | null {
  if (typeof window === "undefined") return null;
  const token = localStorage.getItem(ADMIN_TOKEN_KEY);
  const rawUser = localStorage.getItem(ADMIN_USER_KEY);
  if (!token || !rawUser) return null;
  try {
    const user = JSON.parse(rawUser) as AdminUser;
    if (!user?.id || !user?.email) return null;
    return { token, user };
  } catch {
    return null;
  }
}

export function saveStoredAdminAuth(auth: AdminAuthResponse): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(ADMIN_TOKEN_KEY, auth.access_token);
  localStorage.setItem(ADMIN_USER_KEY, JSON.stringify(auth.user));
}

export function clearStoredAdminAuth(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(ADMIN_TOKEN_KEY);
  localStorage.removeItem(ADMIN_USER_KEY);
}

async function adminRequest<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new AdminApiError(
      "Unable to reach Zendora backend API. Ensure the backend service is running and NEXT_PUBLIC_API_URL is configured.",
      0
    );
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const msg =
      typeof data?.detail === "string"
        ? data.detail
        : `Request failed (${response.status})`;
    throw new AdminApiError(msg, response.status);
  }
  return data as T;
}

export async function loginAdmin(
  email: string,
  password: string
): Promise<AdminAuthResponse> {
  return adminRequest<AdminAuthResponse>("/api/auth/admin/login", {
    method: "POST",
    body: { email, password },
  });
}

export async function fetchAdminTickets(token: string): Promise<AdminTicket[]> {
  const res = await adminRequest<{ tickets: AdminTicket[] }>("/api/admin/tickets", {
    token,
  });
  return res.tickets;
}

export async function fetchAdminTicketEvents(
  token: string,
  ticketId: string
): Promise<{
  ticket_id: string;
  ticket_number: string;
  ticket_status: string;
  events: AIActivityEvent[];
  messages?: AdminTicketMessage[];
  customer_attachments?: TicketAttachment[];
  transaction_reference?: string | null;
  linked_order?: AdminOrderSummary | null;
  customer_orders?: AdminOrderSummary[];
}> {
  return adminRequest(`/api/admin/tickets/${ticketId}/events`, { token });
}

export async function rerunTicketOrchestrator(
  token: string,
  ticketId: string,
  forceRerun = true
): Promise<{ orchestrator_run_id: string; status: string; ticket: AdminTicket }> {
  return adminRequest(
    `/api/admin/tickets/${ticketId}/orchestrate?force_rerun=${forceRerun ? "true" : "false"}`,
    { method: "POST", token }
  );
}

export async function fetchAdminApprovals(
  token: string
): Promise<HumanApprovalRequest[]> {
  const res = await adminRequest<{ approvals: HumanApprovalRequest[] }>(
    "/api/admin/approvals",
    { token }
  );
  return res.approvals;
}

export async function decideAdminApproval(
  token: string,
  approvalId: string,
  decision: "approved" | "rejected",
  adminNotes: string
): Promise<ApprovalDecisionResponse> {
  return adminRequest<ApprovalDecisionResponse>(
    `/api/admin/approvals/${approvalId}/decision`,
    {
      method: "POST",
      token,
      body: { decision, admin_notes: adminNotes },
    }
  );
}

export async function recoverAdminApprovalOrder(
  token: string,
  approvalId: string,
  adminNotes = ""
): Promise<OrderRecoveryResponse> {
  return adminRequest<OrderRecoveryResponse>(
    `/api/admin/approvals/${approvalId}/recover-order`,
    {
      method: "POST",
      token,
      body: { admin_notes: adminNotes },
    }
  );
}

export async function fetchAdminRefunds(token: string): Promise<Refund[]> {
  const res = await adminRequest<{ refunds: Refund[] }>("/api/admin/refunds", {
    token,
  });
  return res.refunds;
}

export async function fetchAdminClusters(token: string): Promise<SemanticCluster[]> {
  const res = await adminRequest<{ clusters: SemanticCluster[] }>(
    "/api/admin/clusters",
    { token }
  );
  return res.clusters;
}

export async function fetchAdminClusterDetail(
  token: string,
  clusterId: string
): Promise<ClusterDetailResponse> {
  return adminRequest<ClusterDetailResponse>(`/api/admin/clusters/${clusterId}`, {
    token,
  });
}

export async function runAdminClustering(token: string): Promise<ClusterRunResponse> {
  return adminRequest<ClusterRunResponse>("/api/admin/clusters/run", {
    method: "POST",
    token,
  });
}

export async function resolveAdminClusterGroup(
  token: string,
  clusterId: string,
  resolutionNote = ""
): Promise<ClusterGroupResolveResponse> {
  return adminRequest<ClusterGroupResolveResponse>(
    `/api/admin/clusters/${clusterId}/resolve-group`,
    {
      method: "POST",
      token,
      body: { resolution_note: resolutionNote },
    }
  );
}

export async function fetchAdminIncidents(token: string): Promise<Incident[]> {
  const res = await adminRequest<{ incidents: Incident[] }>("/api/admin/incidents", {
    token,
  });
  return res.incidents;
}

export async function fetchAdminIncidentDetail(
  token: string,
  incidentId: string
): Promise<IncidentDetailResponse> {
  return adminRequest<IncidentDetailResponse>(`/api/admin/incidents/${incidentId}`, {
    token,
  });
}

export async function scanAdminSilentIncidents(
  token: string
): Promise<SilentScanResponse> {
  return adminRequest<SilentScanResponse>("/api/admin/incidents/scan", {
    method: "POST",
    token,
  });
}

export async function updateAdminIncidentStatus(
  token: string,
  incidentId: string,
  status: Incident["status"],
  notes: string
): Promise<{ incident: Incident; notes_recorded: string; updated_by: string }> {
  return adminRequest(`/api/admin/incidents/${incidentId}/status`, {
    method: "PATCH",
    token,
    body: { status, notes },
  });
}

export async function remediateAdminSilentIncident(
  token: string,
  incidentId: string,
  remediationNote = ""
): Promise<SilentRemediateResponse> {
  return adminRequest<SilentRemediateResponse>(
    `/api/admin/incidents/${incidentId}/remediate`,
    {
      method: "POST",
      token,
      body: { remediation_note: remediationNote },
    }
  );
}

export async function fetchAdminOverview(
  token: string
): Promise<AdminOverviewResponse> {
  return adminRequest<AdminOverviewResponse>("/api/admin/overview", { token });
}

export async function fetchPolicySimulation(
  token: string,
  threshold: number
): Promise<PolicySimulationResponse> {
  return adminRequest<PolicySimulationResponse>(
    `/api/admin/policy-simulation?threshold=${encodeURIComponent(threshold)}`,
    { token }
  );
}

export async function fetchTicketCopilot(
  token: string,
  ticketId: string
): Promise<TicketCopilotBrief> {
  return adminRequest<TicketCopilotBrief>(`/api/admin/tickets/${ticketId}/copilot`, {
    token,
  });
}

export async function sendCopilotReply(
  token: string,
  ticketId: string,
  replyText: string,
  nextStatus?: string | null
): Promise<{ ticket: AdminTicket; sent_reply: string; sent_by: string }> {
  return adminRequest(`/api/admin/tickets/${ticketId}/copilot/send-reply`, {
    method: "POST",
    token,
    body: {
      reply_text: replyText,
      next_status: nextStatus || null,
    },
  });
}

export async function updateCustomerMemory(
  token: string,
  customerId: string,
  payload: {
    communication_preference?: string;
    corrected_notes?: string;
    retention_opt_out?: boolean;
  }
): Promise<{ customer_id: string; communication_preference: string; corrected_notes: string }> {
  return adminRequest(`/api/admin/customers/${customerId}/memory`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export async function fetchCrossSignalIncidents(
  token: string
): Promise<CrossSignalResponse> {
  return adminRequest<CrossSignalResponse>("/api/admin/cross-signal-incidents", {
    token,
  });
}

export async function promoteCrossSignalIncident(
  token: string,
  signature: string
): Promise<{ created_new: boolean; incident: Incident }> {
  return adminRequest("/api/admin/cross-signal-incidents/promote", {
    method: "POST",
    token,
    body: { signature },
  });
}

export async function fetchSlaSummary(token: string): Promise<SlaSummaryResponse> {
  return adminRequest<SlaSummaryResponse>("/api/admin/sla/summary", { token });
}

export async function updateSlaConfig(
  token: string,
  targets: {
    critical: number;
    high: number;
    medium: number;
    low: number;
    response_critical?: number;
    response_high?: number;
    response_medium?: number;
    response_low?: number;
  }
): Promise<{ sla_targets_minutes: SlaSummaryResponse["sla_targets_minutes"] }> {
  return adminRequest("/api/admin/sla/config", {
    method: "PATCH",
    token,
    body: targets,
  });
}

export async function runSlaEscalationSweep(
  token: string
): Promise<{ escalated_count: number; escalated_tickets: { ticket_number: string; reason: string }[] }> {
  return adminRequest("/api/admin/sla/check-escalations", {
    method: "POST",
    token,
  });
}

export async function fetchRiskSignals(
  token: string
): Promise<{ risk_signals: RiskSignalTicket[]; count: number }> {
  return adminRequest("/api/admin/risk-signals", { token });
}

export async function reviewFraudRiskSignal(
  token: string,
  ticketId: string,
  reviewStatus: "pending_review" | "cleared" | "escalated",
  reviewNotes = ""
): Promise<{ ticket_id: string; review_status: string; review_notes: string }> {
  return adminRequest(`/api/admin/risk-signals/${ticketId}/review`, {
    method: "PATCH",
    token,
    body: { review_status: reviewStatus, review_notes: reviewNotes },
  });
}

export async function runAdminEvalLab(
  token: string,
  customCase?: {
    subject?: string;
    description: string;
    scenario?: string;
    expected_category?: string | null;
    expected_department?: string | null;
    expected_priority?: string | null;
    use_live_llm?: boolean;
  }
): Promise<EvalLabRunResponse> {
  return adminRequest<EvalLabRunResponse>("/api/admin/eval-lab/run", {
    method: "POST",
    token,
    body: customCase || {},
  });
}

export async function saveAdminEvalCase(
  token: string,
  payload: {
    title: string;
    subject: string;
    description: string;
    scenario?: string;
    expected_category?: string | null;
    expected_department?: string | null;
    expected_priority?: string | null;
  }
): Promise<{ case: Record<string, unknown> }> {
  return adminRequest("/api/admin/eval-lab/cases", {
    method: "POST",
    token,
    body: payload,
  });
}

export async function fetchReconciliationCases(
  token: string,
  statusFilter?: string
): Promise<ReconciliationListResponse> {
  const qs = statusFilter && statusFilter !== "all" ? `?status=${encodeURIComponent(statusFilter)}` : "";
  return adminRequest<ReconciliationListResponse>(`/api/admin/reconciliation${qs}`, {
    token,
  });
}

export async function runReconciliationScan(
  token: string
): Promise<ReconciliationListResponse> {
  return adminRequest<ReconciliationListResponse>("/api/admin/reconciliation/scan", {
    method: "POST",
    token,
  });
}

export async function fetchReconciliationDetail(
  token: string,
  paymentId: string
): Promise<ReconciliationDetailResponse> {
  return adminRequest<ReconciliationDetailResponse>(`/api/admin/reconciliation/${paymentId}`, {
    token,
  });
}

export async function triggerPaymentOrderRecovery(
  token: string,
  paymentId: string
): Promise<{
  ok: boolean;
  idempotent_hit?: boolean;
  reconciliation_status: string;
  order?: { order_number: string };
  reason?: string;
}> {
  return adminRequest(`/api/admin/reconciliation/${paymentId}/recover`, {
    method: "POST",
    token,
  });
}

export async function triggerReconciliationRefundFallback(
  token: string,
  paymentId: string,
  reason = ""
): Promise<{
  ok: boolean;
  reconciliation_status: string;
  refund?: { refund_ref: string; status: string };
  reason?: string;
}> {
  return adminRequest(`/api/admin/reconciliation/${paymentId}/refund-fallback`, {
    method: "POST",
    token,
    body: { reason },
  });
}

export async function queryAdminKnowledge(
  token: string,
  query: string,
  includeInternal = true
): Promise<AdminKnowledgeQueryResponse> {
  return adminRequest<AdminKnowledgeQueryResponse>("/api/admin/knowledge/query", {
    method: "POST",
    token,
    body: { query, include_internal: includeInternal },
  });
}

export async function fetchTicketPredictionsList(
  token: string
): Promise<AdminTicketPredictionsResponse> {
  return adminRequest<AdminTicketPredictionsResponse>("/api/ticket-predictions", {
    token,
  });
}

export async function fetchCustomerIntelligenceDirectory(
  token: string
): Promise<CustomerIntelligenceDirectoryResponse> {
  return adminRequest<CustomerIntelligenceDirectoryResponse>(
    "/api/customer-intelligence",
    { token }
  );
}

export async function fetchCustomerIntelligenceDetail(
  token: string,
  customerId: string
): Promise<CustomerIntelligenceDetailResponse> {
  return adminRequest<CustomerIntelligenceDetailResponse>(
    `/api/customer-intelligence/${customerId}`,
    { token }
  );
}
