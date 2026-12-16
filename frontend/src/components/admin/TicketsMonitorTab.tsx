"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Bot,
  CheckCircle2,
  Flame,
  Image as ImageIcon,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import {
  fetchAdminTicketEvents,
  fetchTicketCopilot,
  rerunTicketOrchestrator,
} from "@/lib/adminApi";
import { formatDate, formatINR } from "@/lib/api";
import {
  MessageEvidenceView,
  ScreenshotLightboxModal,
} from "@/components/TicketEvidenceControls";
import type {
  AdminOrderSummary,
  AdminTicket,
  AdminTicketMessage,
  AIActivityEvent,
  TicketAttachment,
  TicketCopilotBrief,
} from "@/lib/types";
import { AdminBadge, AgentNameBadge } from "./AdminBadges";
import { TicketIntelligencePanels } from "./TicketIntelligencePanels";

const PIPELINE_STEPS: { agent: string; label: string }[] = [
  { agent: "orchestrator", label: "Orchestrator" },
  { agent: "understand_agent", label: "Understand" },
  { agent: "classification_agent", label: "Classify" },
  { agent: "retrieve_agent", label: "Retrieve" },
  { agent: "investigation_agent", label: "Investigate" },
  { agent: "resolution_agent", label: "Resolve" },
  { agent: "validation_agent", label: "Validate" },
  { agent: "clustering_engine", label: "Cluster" },
];

interface Props {
  token: string;
  tickets: AdminTicket[];
  initialSelectedTicketId?: string | null;
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

const TICKETS_PAGE_SIZE = 12;

export function TicketsMonitorTab({
  token,
  tickets,
  initialSelectedTicketId,
  onRefreshAll,
  onNotify,
  onAuthError,
}: Props) {
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [sortByFrustration, setSortByFrustration] = useState<boolean>(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedTicketId || null);
  const [events, setEvents] = useState<AIActivityEvent[]>([]);
  const [ticketMessages, setTicketMessages] = useState<AdminTicketMessage[]>([]);
  const [customerAttachments, setCustomerAttachments] = useState<TicketAttachment[]>([]);
  const [ticketTxRef, setTicketTxRef] = useState<string | null>(null);
  const [linkedOrder, setLinkedOrder] = useState<AdminOrderSummary | null>(null);
  const [customerOrders, setCustomerOrders] = useState<AdminOrderSummary[]>([]);
  const [previewAttachment, setPreviewAttachment] = useState<TicketAttachment | null>(null);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [copilotBrief, setCopilotBrief] = useState<TicketCopilotBrief | null>(null);
  const [loadingCopilot, setLoadingCopilot] = useState(false);
  const [rerunning, setRerunning] = useState(false);
  const [expandedEvidenceId, setExpandedEvidenceId] = useState<string | null>(null);

  const filteredTickets = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    const list = tickets.filter((t) => {
      if (statusFilter !== "all" && t.status !== statusFilter) return false;
      if (!q) return true;
      return (
        t.ticket_number.toLowerCase().includes(q) ||
        t.subject.toLowerCase().includes(q) ||
        (t.category || "").toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q)
      );
    });
    if (sortByFrustration) {
      return [...list].sort(
        (a, b) => Number(b.frustration_score || 0) - Number(a.frustration_score || 0)
      );
    }
    return list;
  }, [tickets, statusFilter, sortByFrustration, searchTerm]);

  useEffect(() => {
    if (initialSelectedTicketId) {
      setSelectedId(initialSelectedTicketId);
    }
  }, [initialSelectedTicketId]);

  useEffect(() => {
    setPage(1);
  }, [statusFilter, sortByFrustration, searchTerm]);

  const totalPages = Math.max(1, Math.ceil(filteredTickets.length / TICKETS_PAGE_SIZE));
  const pagedTickets = filteredTickets.slice(
    (page - 1) * TICKETS_PAGE_SIZE,
    page * TICKETS_PAGE_SIZE
  );

  const activeTicket =
    tickets.find((t) => t.id === selectedId) || pagedTickets[0] || null;

  useEffect(() => {
    if (!activeTicket) {
      setEvents([]);
      setTicketMessages([]);
      setCustomerAttachments([]);
      setTicketTxRef(null);
      setLinkedOrder(null);
      setCustomerOrders([]);
      setCopilotBrief(null);
      return;
    }
    let cancelled = false;
    setLoadingEvents(true);
    setLoadingCopilot(true);
    fetchAdminTicketEvents(token, activeTicket.id)
      .then((res) => {
        if (!cancelled) {
          setEvents(res.events);
          setTicketMessages(res.messages || []);
          setCustomerAttachments(res.customer_attachments || []);
          setTicketTxRef(res.transaction_reference || null);
          setLinkedOrder(res.linked_order || null);
          setCustomerOrders(res.customer_orders || []);
        }
      })
      .catch((err) => {
        if (!cancelled) onAuthError(err);
      })
      .finally(() => {
        if (!cancelled) setLoadingEvents(false);
      });
    fetchTicketCopilot(token, activeTicket.id)
      .then((res) => {
        if (!cancelled) setCopilotBrief(res);
      })
      .catch((err) => {
        if (!cancelled) onAuthError(err);
      })
      .finally(() => {
        if (!cancelled) setLoadingCopilot(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTicket?.id, token, onAuthError]);

  async function reloadCopilotBrief() {
    if (!activeTicket) return;
    setLoadingCopilot(true);
    try {
      const res = await fetchTicketCopilot(token, activeTicket.id);
      setCopilotBrief(res);
    } catch (err) {
      onAuthError(err);
    } finally {
      setLoadingCopilot(false);
    }
  }

  async function handleRerunOrchestrator() {
    if (!activeTicket) return;
    setRerunning(true);
    try {
      const res = await rerunTicketOrchestrator(token, activeTicket.id, true);
      onNotify(
        `Orchestrator run finished for ${activeTicket.ticket_number} -> status: ${res.status}`
      );
      await onRefreshAll();
      const evRes = await fetchAdminTicketEvents(token, activeTicket.id);
      setEvents(evRes.events);
      setTicketMessages(evRes.messages || []);
      setCustomerAttachments(evRes.customer_attachments || []);
      setTicketTxRef(evRes.transaction_reference || null);
      setLinkedOrder(evRes.linked_order || null);
      setCustomerOrders(evRes.customer_orders || []);
      await reloadCopilotBrief();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to re-run orchestrator",
        true
      );
    } finally {
      setRerunning(false);
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      {/* Left pane: Internal Ticket Queue */}
      <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-[#0B1733]">
            All Support Tickets ({filteredTickets.length})
          </h2>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSortByFrustration((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold transition-colors ${
                sortByFrustration
                  ? "border-rose-300 bg-rose-50 text-rose-700"
                  : "border-[#D8DEE8] bg-[#F3F6FA] text-[#64748B]"
              }`}
              title="Prioritize highest customer effort / frustration scores first"
            >
              <Flame className="h-3 w-3" />
              Frustration
            </button>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1 text-xs font-medium text-[#0B1733]"
            >
            <option value="all">All Statuses</option>
            <option value="pending_approval">Pending Approval</option>
            <option value="escalated">Escalated</option>
            <option value="in_progress">In Progress</option>
            <option value="resolved">Resolved</option>
            <option value="open">Open</option>
            <option value="closed">Closed</option>
          </select>
          </div>
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter by ticket #, subject, category..."
            className="w-full rounded-lg border border-[#D8DEE8] py-1.5 pl-8 pr-3 text-xs focus:border-[#14B8A6] focus:outline-none"
          />
        </div>

        <div className="max-h-[620px] space-y-2 overflow-y-auto pr-1">
          {pagedTickets.length === 0 ? (
            <p className="py-8 text-center text-xs text-[#64748B]">
              No matching support tickets.
            </p>
          ) : (
            pagedTickets.map((t) => {
              const selected = activeTicket?.id === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setSelectedId(t.id)}
                  className={`w-full rounded-xl border p-3 text-left transition-colors ${
                    selected
                      ? "border-[#14B8A6] bg-[#14B8A6]/5"
                      : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-mono text-xs font-bold text-[#0B1733]">
                      {t.ticket_number}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <AdminBadge value={t.status} />
                    </div>
                  </div>
                  <p className="mt-1 line-clamp-1 text-xs font-semibold text-[#0B1733]">
                    {t.subject}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-[#64748B]">
                    {t.category && (
                      <span className="rounded bg-[#F3F6FA] px-1.5 py-0.5 font-medium text-[#0B1733]">
                        {t.category}
                      </span>
                    )}
                    {t.priority && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5">
                        prio: {t.priority}
                      </span>
                    )}
                    {typeof t.frustration_score === "number" && (
                      <span
                        className={`rounded px-1.5 py-0.5 font-medium ${
                          t.frustration_score >= 0.7
                            ? "bg-rose-50 text-rose-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        frustration: {t.frustration_score.toFixed(2)}
                      </span>
                    )}
                    {t.cluster_id && (
                      <span className="rounded bg-fuchsia-50 px-1.5 py-0.5 font-medium text-fuchsia-700">
                        clustered
                      </span>
                    )}
                    {Boolean(
                      (
                        t.ai_summary as {
                          classification?: { corrected_by_evidence?: boolean };
                        } | null
                      )?.classification?.corrected_by_evidence
                    ) && (
                      <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-medium text-indigo-700">
                        reclassified
                      </span>
                    )}
                    {(() => {
                      const sum = t.ai_summary as {
                        classification?: { secondary_issues?: string[] };
                        fraud_signals?: { requires_human_review?: boolean };
                      } | null;
                      const secLen = sum?.classification?.secondary_issues?.length || 0;
                      return (
                        <>
                          {secLen > 0 && (
                            <span className="rounded bg-teal-50 px-1.5 py-0.5 font-medium text-teal-800">
                              +{secLen} labels
                            </span>
                          )}
                          {sum?.fraud_signals?.requires_human_review && (
                            <span className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-800">
                              risk review
                            </span>
                          )}
                        </>
                      );
                    })()}
                  </div>
                </button>
              );
            })
          )}
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-between pt-1 text-xs text-[#64748B]">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded border border-[#D8DEE8] px-2.5 py-1 disabled:opacity-40"
            >
              Previous
            </button>
            <span>
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="rounded border border-[#D8DEE8] px-2.5 py-1 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        )}
      </div>

      {/* Right pane: Ticket AI Summary & Real Agent Activity Timeline */}
      <div className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-5 shadow-sm lg:col-span-7">
        {!activeTicket ? (
          <div className="flex h-64 items-center justify-center text-sm text-[#64748B]">
            Select a ticket on the left to inspect its AI Agent Activity timeline.
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#D8DEE8] pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-bold text-[#0B1733]">
                    {activeTicket.ticket_number}
                  </span>
                  <AdminBadge value={activeTicket.status} />
                  <span className="rounded bg-[#F3F6FA] px-2 py-0.5 text-[11px] font-medium text-[#64748B]">
                    {activeTicket.channel}
                  </span>
                </div>
                <h3 className="mt-1 text-base font-bold text-[#0B1733]">
                  {activeTicket.subject}
                </h3>
                <p className="mt-1 text-xs text-[#64748B]">
                  {activeTicket.description}
                </p>
              </div>

              <button
                type="button"
                disabled={
                  rerunning ||
                  activeTicket.status === "resolved" ||
                  activeTicket.status === "closed"
                }
                onClick={() => void handleRerunOrchestrator()}
                className="flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs font-semibold text-[#0B1733] transition-colors hover:border-[#14B8A6] disabled:opacity-40"
                title="Completed or closed tickets are guarded against duplicate runs"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${rerunning ? "animate-spin" : ""}`}
                />
                {rerunning ? "Running..." : "Re-run Orchestrator"}
              </button>
            </div>

            {/* Internal Classification & Customer-Safe Output Comparison */}
            {(() => {
              const summaryObj =
                activeTicket.ai_summary &&
                typeof activeTicket.ai_summary === "object"
                  ? (activeTicket.ai_summary as Record<string, unknown>)
                  : null;
              const clsMeta =
                summaryObj?.classification &&
                typeof summaryObj.classification === "object"
                  ? (summaryObj.classification as Record<string, unknown>)
                  : null;
              const confidence =
                typeof clsMeta?.confidence === "number"
                  ? clsMeta.confidence
                  : null;
              const slaMinutes =
                typeof clsMeta?.sla_target_minutes === "number"
                  ? clsMeta.sla_target_minutes
                  : null;
              const rationale =
                typeof clsMeta?.rationale === "string" ? clsMeta.rationale : null;
              const correctedByEvidence = clsMeta?.corrected_by_evidence === true;
              const initialCategory =
                typeof clsMeta?.initial_category === "string"
                  ? clsMeta.initial_category
                  : null;
              const correctionReason =
                typeof clsMeta?.evidence_correction_reason === "string"
                  ? clsMeta.evidence_correction_reason
                  : null;

              return (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <p className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                    Internal Classification &amp; Signals
                  </p>
                  {correctedByEvidence && initialCategory && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-bold text-indigo-800">
                      <Sparkles className="h-3 w-3" />
                      Evidence-Corrected: {initialCategory} &rarr; {activeTicket.category}
                    </span>
                  )}
                </div>
                <div className="mt-2 space-y-1 text-xs text-[#0B1733]">
                  <p>
                    <span className="font-semibold">Category / Dept:</span>{" "}
                    {activeTicket.category || "—"} / {activeTicket.department || "—"}
                  </p>
                  <p>
                    <span className="font-semibold">Priority / Urgency:</span>{" "}
                    {activeTicket.priority} / {activeTicket.urgency}
                    {slaMinutes !== null && (
                      <span className="ml-2 rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#0B1733]">
                        SLA {slaMinutes}m
                      </span>
                    )}
                    {confidence !== null && (
                      <span className="ml-1.5 rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-800">
                        {Math.round(confidence * 100)}% conf
                      </span>
                    )}
                  </p>
                  <p>
                    <span className="font-semibold">Frustration:</span>{" "}
                    {typeof activeTicket.frustration_score === "number"
                      ? `${activeTicket.frustration_score.toFixed(2)} (${(
                          activeTicket.frustration_signals || []
                        ).join(", ") || "none"})`
                      : "—"}
                  </p>
                  {correctionReason && (
                    <p className="rounded-lg bg-indigo-50 px-2 py-1 text-[11px] text-indigo-900">
                      {correctionReason}
                    </p>
                  )}
                  {rationale && (
                    <p className="text-[11px] text-[#64748B]">
                      <span className="font-semibold text-[#0B1733]">Rationale:</span>{" "}
                      {rationale}
                    </p>
                  )}
                </div>
              </div>
              <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                <p className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                  Customer-Safe Status Shown
                </p>
                <p className="mt-2 text-xs font-semibold text-[#0B1733]">
                  {activeTicket.customer_safe_status}
                </p>
                {activeTicket.customer_safe_reply && (
                  <p className="mt-1 line-clamp-3 text-xs text-[#64748B]">
                    {activeTicket.customer_safe_reply}
                  </p>
                )}
              </div>
            </div>
              );
            })()}

            {/* Order & Delivery Address Details */}
            {(() => {
              const summaryObj =
                activeTicket.ai_summary && typeof activeTicket.ai_summary === "object"
                  ? (activeTicket.ai_summary as Record<string, unknown>)
                  : null;
              const resMeta =
                summaryObj?.resolution_result &&
                typeof summaryObj.resolution_result === "object"
                  ? (summaryObj.resolution_result as Record<string, unknown>)
                  : null;
              const updatedAddr =
                typeof resMeta?.updated_shipping_address === "string"
                  ? resMeta.updated_shipping_address
                  : null;
              const prevAddr =
                typeof resMeta?.previous_shipping_address === "string"
                  ? resMeta.previous_shipping_address
                  : null;
              const ordersToShow = linkedOrder ? [linkedOrder] : customerOrders.slice(0, 3);
              if (ordersToShow.length === 0 && !updatedAddr) return null;

              return (
                <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                  <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
                    <MapPin className="h-3.5 w-3.5 text-[#14B8A6]" />
                    {linkedOrder ? "Linked Order & Delivery Address" : "Customer Orders & Delivery Addresses"}
                  </p>
                  {updatedAddr && (
                    <div className="mt-2 rounded-lg border border-teal-200 bg-teal-50 p-2 text-xs text-[#0B1733]">
                      <p className="font-semibold text-[#0F766E]">
                        Address Updated via Helpdesk: {updatedAddr}
                      </p>
                      {prevAddr && prevAddr !== updatedAddr && (
                        <p className="mt-0.5 text-[11px] text-[#64748B]">
                          Previous: {prevAddr}
                        </p>
                      )}
                    </div>
                  )}
                  <div className="mt-2 space-y-1.5">
                    {ordersToShow.map((ord) => (
                      <div
                        key={ord.id}
                        className="rounded-lg border border-[#D8DEE8] bg-white p-2.5 text-xs text-[#0B1733]"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-bold">{ord.order_number}</span>
                          <div className="flex items-center gap-2">
                            <span className="font-semibold">{formatINR(ord.total_amount)}</span>
                            <AdminBadge value={ord.status} />
                          </div>
                        </div>
                        <p className="mt-1 text-[11px] text-[#64748B]">
                          <span className="font-semibold text-[#0B1733]">Shipping to:</span>{" "}
                          {ord.shipping_address || "—"}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })()}

            {/* Predictive Intelligence, SLA Countdown, Customer Memory, Fraud Risk & AI Copilot */}
            <TicketIntelligencePanels
              token={token}
              ticket={activeTicket}
              copilot={copilotBrief}
              loadingCopilot={loadingCopilot}
              onRefreshAll={onRefreshAll}
              onReloadCopilot={reloadCopilotBrief}
              onNotify={onNotify}
              onAuthError={onAuthError}
            />

            {/* Customer Submitted Evidence (Transaction / UTR Refs & Screenshots) */}
            {(ticketTxRef || customerAttachments.length > 0 || ticketMessages.some((m) => m.sender_type === "customer")) && (
              <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
                    <ImageIcon className="h-3.5 w-3.5 text-[#14B8A6]" />
                    Customer Submitted Evidence &amp; Messages
                  </p>
                  {ticketTxRef && (
                    <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] font-bold text-[#0B1733]">
                      Ref / UTR: {ticketTxRef}
                    </span>
                  )}
                </div>

                {customerAttachments.length > 0 && (
                  <div className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {customerAttachments.map((att, idx) => (
                      <button
                        key={`adm-att-${idx}-${att.name}`}
                        type="button"
                        onClick={() => setPreviewAttachment(att)}
                        className="overflow-hidden rounded-lg border border-[#D8DEE8] bg-white text-left hover:border-[#14B8A6]"
                        title="Click to inspect full screenshot"
                      >
                        <img
                          src={att.data_url}
                          alt={att.name}
                          className="h-20 w-full object-cover"
                        />
                        <p className="truncate px-2 py-1 text-[10px] font-medium text-[#0B1733]">
                          {att.name}
                        </p>
                      </button>
                    ))}
                  </div>
                )}

                {ticketMessages.filter((m) => m.sender_type === "customer").length > 0 && (
                  <div className="mt-2.5 space-y-2">
                    {ticketMessages
                      .filter((m) => m.sender_type === "customer")
                      .map((m) => (
                        <div
                          key={m.id}
                          className="rounded-lg border border-[#D8DEE8] bg-white p-2.5 text-xs text-[#0B1733]"
                        >
                          <p className="whitespace-pre-wrap">{m.message}</p>
                          <MessageEvidenceView
                            attachments={m.attachments}
                            transactionReference={m.transaction_reference}
                            onPreview={setPreviewAttachment}
                          />
                        </div>
                      ))}
                  </div>
                )}
              </div>
            )}

            {/* Visual Multi-Agent Execution Pipeline Graph */}
            {events.length > 0 && (
              <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
                    Live Orchestrator Execution Flow
                  </p>
                  {events.some(
                    (e) =>
                      e.decision === "requires_human_approval" ||
                      e.decision === "escalate_uncertain" ||
                      e.decision === "escalate_to_human"
                  ) && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold text-amber-800">
                      <ShieldAlert className="h-3 w-3" />
                      POLICY GUARDRAIL ENFORCED
                    </span>
                  )}
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  {PIPELINE_STEPS.map((step, idx) => {
                    const matched = events.filter((e) => e.agent_name === step.agent);
                    const latest = matched[matched.length - 1];
                    const hasRetry = matched.some((e) => e.decision === "retry_scheduled");
                    let pillCls =
                      "border-[#D8DEE8] bg-white text-[#64748B] opacity-70";
                    if (latest) {
                      if (
                        latest.validation_outcome === "FAILED" ||
                        latest.decision === "escalate_uncertain" ||
                        latest.decision === "escalate_to_human"
                      ) {
                        pillCls = "border-rose-300 bg-rose-50 text-rose-800";
                      } else if (latest.human_handover) {
                        pillCls = "border-amber-300 bg-amber-50 text-amber-800";
                      } else {
                        pillCls = "border-emerald-300 bg-emerald-50 text-emerald-800";
                      }
                    }
                    return (
                      <React.Fragment key={step.agent}>
                        <div
                          className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold ${pillCls}`}
                          title={latest?.findings || `${step.label} step`}
                        >
                          {latest && <CheckCircle2 className="h-3 w-3" />}
                          <span>{step.label}</span>
                          {hasRetry && (
                            <span className="rounded bg-amber-200 px-1 text-[9px] text-amber-900">
                              retry
                            </span>
                          )}
                        </div>
                        {idx < PIPELINE_STEPS.length - 1 && (
                          <ArrowRight className="h-3 w-3 text-[#64748B]" />
                        )}
                      </React.Fragment>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Real Persisted AI Activity Event Timeline */}
            <div>
              <div className="flex items-center justify-between">
                <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                  <Activity className="h-4 w-4 text-[#14B8A6]" />
                  AI Activity Trace ({events.length} events)
                </h4>
                <span className="text-[11px] text-[#64748B]">
                  {formatDate(activeTicket.created_at)}
                </span>
              </div>

              {loadingEvents ? (
                <p className="py-6 text-center text-xs text-[#64748B]">
                  Loading AI trace events...
                </p>
              ) : events.length === 0 ? (
                <div className="mt-2 rounded-xl border border-dashed border-[#D8DEE8] p-6 text-center text-xs text-[#64748B]">
                  No AI activity events logged for this ticket yet.
                </div>
              ) : (
                <div className="mt-3 max-h-[420px] space-y-2.5 overflow-y-auto pr-1">
                  {events.map((ev) => {
                    const isOpen = expandedEvidenceId === ev.id;
                    return (
                      <div
                        key={ev.id}
                        className="rounded-xl border border-[#D8DEE8] bg-white p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <AgentNameBadge agentName={ev.agent_name} />
                            <span className="font-semibold text-[#0B1733]">
                              {ev.operation}
                            </span>
                          </div>
                          <div className="flex items-center gap-1.5">
                            {ev.validation_outcome && (
                              <AdminBadge value={ev.validation_outcome} />
                            )}
                            {ev.human_handover && (
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                                HANDOVER
                              </span>
                            )}
                          </div>
                        </div>

                        {ev.findings && (
                          <p className="mt-2 text-[#0B1733]">{ev.findings}</p>
                        )}

                        <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-[#64748B]">
                          {ev.decision && (
                            <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-medium text-[#0B1733]">
                              decision: {ev.decision}
                            </span>
                          )}
                          {ev.tool_invoked && (
                            <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 font-mono text-[10px]">
                              <Bot className="h-3 w-3" />
                              {ev.tool_invoked}
                            </span>
                          )}
                          {ev.retrieved_record_refs?.map((ref) => (
                            <span
                              key={ref}
                              className="rounded border border-[#14B8A6]/30 bg-[#14B8A6]/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#0F766E]"
                            >
                              {ref}
                            </span>
                          ))}
                        </div>

                        {ev.evidence && Object.keys(ev.evidence).length > 0 && (
                          <div className="mt-2">
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedEvidenceId(isOpen ? null : ev.id)
                              }
                              className="text-[11px] font-semibold text-[#0D9488] hover:underline"
                            >
                              {isOpen ? "Hide raw evidence" : "Inspect raw evidence"}
                            </button>
                            {isOpen && (
                              <pre className="mt-1.5 max-h-48 overflow-auto rounded-lg bg-[#0B1733] p-2.5 text-[11px] text-slate-100">
                                {JSON.stringify(ev.evidence, null, 2)}
                              </pre>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </>
        )}
      </div>
      <ScreenshotLightboxModal
        attachment={previewAttachment}
        onClose={() => setPreviewAttachment(null)}
      />
    </div>
  );
}
