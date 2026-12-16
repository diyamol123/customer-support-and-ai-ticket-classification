"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Clock,
  Copy,
  Cpu,
  History,
  Send,
  ShieldAlert,
  Sparkles,
  Tag,
} from "lucide-react";
import {
  sendCopilotReply,
  updateCustomerMemory,
} from "@/lib/adminApi";
import { formatDate } from "@/lib/api";
import type { AdminTicket, TicketCopilotBrief } from "@/lib/types";

interface Props {
  token: string;
  ticket: AdminTicket;
  copilot: TicketCopilotBrief | null;
  loadingCopilot: boolean;
  onRefreshAll: () => Promise<void>;
  onReloadCopilot: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

export function TicketIntelligencePanels({
  token,
  ticket,
  copilot,
  loadingCopilot,
  onRefreshAll,
  onReloadCopilot,
  onNotify,
  onAuthError,
}: Props) {
  const [replyDraft, setReplyDraft] = useState("");
  const [nextStatus, setNextStatus] = useState<string>("");
  const [sendingReply, setSendingReply] = useState(false);
  const [copiedReply, setCopiedReply] = useState(false);

  const [memoryOpen, setMemoryOpen] = useState(false);
  const [commPref, setCommPref] = useState("standard_concise");
  const [memoryNotes, setMemoryNotes] = useState("");
  const [savingMemory, setSavingMemory] = useState(false);

  useEffect(() => {
    setReplyDraft(copilot?.suggested_customer_reply || "");
    setNextStatus("");
    if (copilot?.customer_memory) {
      setCommPref(copilot.customer_memory.communication_preference || "standard_concise");
      setMemoryNotes(copilot.customer_memory.corrected_notes || "");
    }
  }, [ticket.id, copilot]);

  async function handleCopyReply() {
    if (!replyDraft.trim()) return;
    try {
      await navigator.clipboard.writeText(replyDraft);
      setCopiedReply(true);
      onNotify("Suggested customer reply copied to clipboard.");
      setTimeout(() => setCopiedReply(false), 2000);
    } catch {
      onNotify("Clipboard copy failed in browser; copy manually from box.", true);
    }
  }

  async function handleSendReviewedReply() {
    if (!replyDraft.trim()) return;
    setSendingReply(true);
    try {
      await sendCopilotReply(
        token,
        ticket.id,
        replyDraft.trim(),
        nextStatus || null
      );
      onNotify(
        `Sent human-reviewed Copilot reply to ${ticket.ticket_number}.`
      );
      await Promise.all([onRefreshAll(), onReloadCopilot()]);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to send Copilot reply",
        true
      );
    } finally {
      setSendingReply(false);
    }
  }

  async function handleSaveMemory() {
    setSavingMemory(true);
    try {
      await updateCustomerMemory(token, ticket.customer_id, {
        communication_preference: commPref,
        corrected_notes: memoryNotes,
      });
      onNotify("Customer memory preferences and notes saved cleanly.");
      await onReloadCopilot();
      setMemoryOpen(false);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to save customer memory",
        true
      );
    } finally {
      setSavingMemory(false);
    }
  }

  const summaryObj =
    ticket.ai_summary && typeof ticket.ai_summary === "object"
      ? (ticket.ai_summary as Record<string, unknown>)
      : {};
  const clsMeta =
    summaryObj.classification && typeof summaryObj.classification === "object"
      ? (summaryObj.classification as Record<string, unknown>)
      : {};
  const secondaryIssues = Array.isArray(clsMeta.secondary_issues)
    ? (clsMeta.secondary_issues as string[])
    : [];
  const additionalDepartments = Array.isArray(clsMeta.additional_departments)
    ? (clsMeta.additional_departments as string[])
    : [];
  const escalationRecommendation =
    typeof clsMeta.escalation_recommendation === "string"
      ? clsMeta.escalation_recommendation
      : null;
  const needsLowConfReview = clsMeta.needs_low_confidence_review === true;

  const pred = copilot?.predictive_intelligence;
  const sla = copilot?.sla;
  const mem = copilot?.customer_memory;
  const fraud = copilot?.fraud_signals;
  const rag = copilot?.rag;

  return (
    <div className="space-y-3">
      {/* Multi-Label + Predictive Ticket Intelligence + Live SLA Countdown */}
      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
              <Tag className="h-3.5 w-3.5 text-[#14B8A6]" />
              Multi-Label &amp; Predictive Intelligence
            </p>
            {needsLowConfReview && (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                Low-Confidence Review
              </span>
            )}
          </div>

          <div className="mt-2 flex flex-wrap gap-1.5">
            {ticket.category && (
              <span className="rounded-md bg-[#0B1733] px-2 py-0.5 text-[10px] font-semibold text-white">
                Primary: {ticket.category}
              </span>
            )}
            {secondaryIssues.map((lbl) => (
              <span
                key={lbl}
                className="rounded-md border border-[#D8DEE8] bg-white px-2 py-0.5 text-[10px] font-semibold text-[#0B1733]"
              >
                +{lbl}
              </span>
            ))}
            {additionalDepartments.map((dept) => (
              <span
                key={dept}
                className="rounded-md bg-slate-200 px-2 py-0.5 text-[10px] font-semibold text-[#0B1733]"
              >
                Dept: {dept}
              </span>
            ))}
            {escalationRecommendation && (
              <span
                className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${
                  escalationRecommendation === "required"
                    ? "bg-rose-100 text-rose-800"
                    : escalationRecommendation === "recommended"
                    ? "bg-amber-100 text-amber-800"
                    : "bg-slate-100 text-[#64748B]"
                }`}
              >
                Esc: {escalationRecommendation}
              </span>
            )}
          </div>

          {pred && (
            <div className="mt-2.5 space-y-1 text-[11px] text-[#0B1733]">
              <div className="flex flex-wrap gap-1.5">
                <span
                  className={`rounded px-1.5 py-0.5 font-semibold ${
                    pred.escalation_risk === "critical" || pred.escalation_risk === "high"
                      ? "bg-rose-100 text-rose-800"
                      : pred.escalation_risk === "elevated"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-emerald-100 text-emerald-800"
                  }`}
                >
                  Escalation: {pred.escalation_risk}
                </span>
                <span className="rounded bg-white px-1.5 py-0.5 font-medium text-[#0B1733]">
                  Breach Risk: {pred.sla_breach_risk}
                </span>
                <span className="rounded bg-white px-1.5 py-0.5 font-medium text-[#0B1733]">
                  Reopen Risk: {pred.reopen_risk}
                </span>
                {pred.resolution_complexity && (
                  <span className="rounded bg-white px-1.5 py-0.5 font-medium text-[#0B1733]">
                    Complexity: {pred.resolution_complexity}
                  </span>
                )}
                {pred.repeat_complaint && (
                  <span className="rounded bg-fuchsia-100 px-1.5 py-0.5 font-semibold text-fuchsia-800">
                    Repeat Complaint
                  </span>
                )}
              </div>
              {pred.prediction_result && (
                <p className="text-[#0B1733]">
                  <span className="font-semibold">Prediction:</span> {pred.prediction_result}
                </p>
              )}
              <p className="text-[#0B1733]">
                <span className="font-semibold">Recommended:</span> {pred.recommended_action}
              </p>
              {pred.explanation && (
                <p className="text-[10px] text-[#475569]">{pred.explanation}</p>
              )}
              <p className="text-[10px] text-[#64748B]" title={pred.calibration_note}>
                Drivers: {pred.risk_drivers.join(" · ")} ({pred.historical_outcome_sample_size} historical tickets · heuristic tier)
              </p>
            </div>
          )}
        </div>

        {/* Live SLA Countdown & Customer Memory Summary */}
        <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
              <Clock className="h-3.5 w-3.5 text-[#14B8A6]" />
              SLA Countdown &amp; Customer Memory
            </p>
            {sla && (
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                  sla.sla_state === "breached"
                    ? "bg-rose-100 text-rose-800"
                    : sla.sla_state === "at_risk"
                    ? "bg-amber-100 text-amber-800"
                    : "bg-emerald-100 text-emerald-800"
                }`}
              >
                {sla.sla_state.replace(/_/g, " ")}
              </span>
            )}
          </div>

          {sla && (
            <div className="mt-2 text-[11px] text-[#0B1733]">
              <p>
                <span className="font-semibold">Target:</span> {sla.target_minutes}m &middot;{" "}
                <span className="font-semibold">Elapsed:</span> {sla.elapsed_minutes}m &middot;{" "}
                <span className="font-semibold">Remaining:</span>{" "}
                <span className={sla.remaining_minutes <= 0 ? "font-bold text-rose-700" : "font-bold text-[#0F766E]"}>
                  {sla.remaining_minutes}m
                </span>
              </p>
              {sla.escalation_history.length > 0 && (
                <p className="mt-0.5 text-[10px] text-amber-800">
                  Escalations ({sla.escalation_history.length}):{" "}
                  {sla.escalation_history[sla.escalation_history.length - 1]?.reason}
                </p>
              )}
            </div>
          )}

          {mem && (
            <div className="mt-2.5 border-t border-[#D8DEE8] pt-2 text-[11px] text-[#0B1733]">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1 font-semibold">
                  <History className="h-3 w-3 text-[#14B8A6]" />
                  Prior Tickets: {mem.prior_ticket_count}
                  {mem.reopened_complaint_detected ? " · Reopen Signal" : ""}
                </span>
                <button
                  type="button"
                  onClick={() => setMemoryOpen((v) => !v)}
                  className="text-[10px] font-semibold text-[#0F766E] hover:underline"
                >
                  {memoryOpen ? "Close" : "Edit Memory / Prefs"}
                </button>
              </div>
              <p className="text-[10px] text-[#64748B]">
                Pref: {mem.communication_preference}
                {mem.corrected_notes ? ` · Note: ${mem.corrected_notes}` : ""}
              </p>
              {mem.recent_tickets.length > 0 && (
                <p className="mt-0.5 truncate text-[10px] text-[#64748B]">
                  Recent: {mem.recent_tickets.map((rt) => `${rt.ticket_number} (${rt.status})`).join(", ")}
                </p>
              )}
              {mem.previously_attempted_resolutions &&
                mem.previously_attempted_resolutions.length > 0 && (
                  <p className="mt-0.5 text-[10px] text-[#64748B]">
                    Prior Outcomes:{" "}
                    {mem.previously_attempted_resolutions
                      .slice(0, 3)
                      .map((r) => `${r.ticket_number}: ${r.resolution_outcome}`)
                      .join(" · ")}
                  </p>
                )}
              {memoryOpen && (
                <div className="mt-2 space-y-1.5 rounded-lg border border-[#D8DEE8] bg-white p-2">
                  <select
                    value={commPref}
                    onChange={(e) => setCommPref(e.target.value)}
                    className="w-full rounded border border-[#D8DEE8] px-2 py-1 text-[11px]"
                  >
                    <option value="standard_concise">Standard Concise</option>
                    <option value="detailed_updates">Detailed Step-by-Step</option>
                    <option value="priority_callback">Priority Follow-Up</option>
                  </select>
                  <input
                    type="text"
                    value={memoryNotes}
                    onChange={(e) => setMemoryNotes(e.target.value)}
                    placeholder="Correct or annotate customer memory..."
                    className="w-full rounded border border-[#D8DEE8] px-2 py-1 text-[11px]"
                  />
                  <button
                    type="button"
                    disabled={savingMemory}
                    onClick={() => void handleSaveMemory()}
                    className="rounded bg-[#0B1733] px-2.5 py-1 text-[10px] font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
                  >
                    {savingMemory ? "Saving..." : "Save Memory Correction"}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Risk Indicators (Neutral — Human Review Only) */}
      {fraud && fraud.indicators.length > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-1.5 font-bold">
              <ShieldAlert className="h-4 w-4 text-amber-700" />
              Neutral Risk Indicators ({fraud.risk_level} · score {fraud.risk_score}/100)
            </p>
            <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-amber-900">
              Requires Human Review Only
            </span>
          </div>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px]">
            {fraud.indicators.map((ind, idx) => (
              <li key={`${ind.code}-${idx}`}>
                <span className="font-semibold">[{ind.severity}]</span> {ind.detail}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-[10px] text-amber-800">{fraud.review_notice}</p>
        </div>
      )}

      {/* Intelligent AI Support Copilot */}
      <div className="rounded-xl border border-[#14B8A6]/40 bg-white p-3.5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D8DEE8] pb-2.5">
          <p className="flex items-center gap-1.5 text-xs font-bold text-[#0B1733]">
            <Cpu className="h-4 w-4 text-[#14B8A6]" />
            AI Support Copilot
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-[#64748B]">
              Advisory Only · Requires Agent Review
            </span>
          </p>
          {loadingCopilot && (
            <span className="text-[11px] text-[#64748B]">Generating brief...</span>
          )}
        </div>

        {copilot && (
          <div className="mt-3 space-y-3 text-xs">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                Evidence-Grounded Case Summary
              </p>
              <p className="mt-0.5 text-[#0B1733]">{copilot.case_summary}</p>
              {copilot.customer_history_summary && (
                <p className="mt-1 text-[11px] text-[#475569]">
                  <span className="font-semibold text-[#0B1733]">Customer History:</span>{" "}
                  {copilot.customer_history_summary}
                </p>
              )}
            </div>

            {copilot.evidence_breakdown && (
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-2 text-[10px]">
                  <p className="font-bold uppercase text-emerald-900">Verified DB Facts</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-3.5 text-emerald-950">
                    {copilot.evidence_breakdown.verified_database_facts.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-[10px]">
                  <p className="font-bold uppercase text-[#0B1733]">Customer Statements</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-3.5 text-[#334155]">
                    {copilot.evidence_breakdown.customer_statements.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-teal-200 bg-teal-50/70 p-2 text-[10px]">
                  <p className="font-bold uppercase text-teal-900">AI Recommendations</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-3.5 text-teal-950">
                    {copilot.evidence_breakdown.ai_recommendations.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-2 text-[10px]">
                  <p className="font-bold uppercase text-amber-900">Actions Requiring Approval</p>
                  {copilot.evidence_breakdown.actions_requiring_approval.length === 0 ? (
                    <p className="mt-1 text-amber-800">None flagged for this case.</p>
                  ) : (
                    <ul className="mt-1 list-disc space-y-0.5 pl-3.5 text-amber-950">
                      {copilot.evidence_breakdown.actions_requiring_approval.map((a, i) => (
                        <li key={i}>{a}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}

            <div className="grid gap-2.5 sm:grid-cols-2">
              <div className="rounded-lg bg-[#F3F6FA] p-2.5 text-[11px]">
                <p className="font-bold uppercase tracking-wide text-[#64748B]">
                  Verified Backend Records
                </p>
                <ul className="mt-1 space-y-0.5 text-[#0B1733]">
                  <li>
                    <span className="font-semibold">Payment:</span>{" "}
                    {copilot.verified_evidence.payment_ref || "—"} ({copilot.verified_evidence.payment_status})
                  </li>
                  <li>
                    <span className="font-semibold">Order:</span>{" "}
                    {copilot.verified_evidence.order_number || "—"} ({copilot.verified_evidence.order_status})
                  </li>
                  <li>
                    <span className="font-semibold">Refund:</span>{" "}
                    {copilot.verified_evidence.refund_ref || "—"} ({copilot.verified_evidence.refund_status})
                  </li>
                  <li>
                    <span className="font-semibold">Issue:</span>{" "}
                    {copilot.verified_evidence.confirmed_issue}
                  </li>
                </ul>
              </div>

              <div className="rounded-lg bg-[#F3F6FA] p-2.5 text-[11px]">
                <p className="flex items-center gap-1 font-bold uppercase tracking-wide text-[#64748B]">
                  <Sparkles className="h-3 w-3 text-[#14B8A6]" />
                  Suggested Next Steps
                </p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[#0B1733]">
                  {copilot.suggested_next_steps.map((st, idx) => (
                    <li key={idx}>{st}</li>
                  ))}
                </ul>
              </div>
            </div>

            {((copilot.previous_similar_incidents && copilot.previous_similar_incidents.length > 0) ||
              (copilot.suggested_followup_questions &&
                copilot.suggested_followup_questions.length > 0)) && (
              <div className="grid gap-2.5 sm:grid-cols-2">
                {copilot.previous_similar_incidents &&
                  copilot.previous_similar_incidents.length > 0 && (
                    <div className="rounded-lg bg-[#F3F6FA] p-2.5 text-[11px]">
                      <p className="font-bold uppercase tracking-wide text-[#64748B]">
                        Previous Similar Incidents
                      </p>
                      <ul className="mt-1 space-y-1 text-[#0B1733]">
                        {copilot.previous_similar_incidents.map((inc) => (
                          <li key={inc.id} className="rounded bg-white px-2 py-1 text-[10px]">
                            <span className="font-mono font-bold">{inc.incident_code}</span> ({inc.status}) —{" "}
                            {inc.incident_type.replace(/_/g, " ")}
                            {inc.verified_cause ? ` · ${inc.verified_cause}` : ""}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                {copilot.suggested_followup_questions &&
                  copilot.suggested_followup_questions.length > 0 && (
                    <div className="rounded-lg bg-[#F3F6FA] p-2.5 text-[11px]">
                      <p className="font-bold uppercase tracking-wide text-[#64748B]">
                        Suggested Follow-Up Questions
                      </p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[#0B1733]">
                        {copilot.suggested_followup_questions.map((q, idx) => (
                          <li key={idx}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  )}
              </div>
            )}

            {/* Verified RAG Citations */}
            {rag && rag.citations.length > 0 && (
              <div className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <p className="flex items-center gap-1 font-bold uppercase tracking-wide text-[#0B1733]">
                    <BookOpen className="h-3 w-3 text-[#14B8A6]" />
                    Traceable RAG Policy &amp; Knowledge Sources
                  </p>
                  <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#0F766E]">
                    {rag.evidence_sufficiency} ({Math.round(rag.confidence * 100)}%)
                  </span>
                </div>
                <div className="mt-1.5 space-y-1">
                  {rag.citations.map((c) => (
                    <div key={c.doc_id} className="rounded bg-white px-2 py-1 text-[10px] text-[#0B1733]">
                      <span className="font-bold">{c.source_title}</span> &middot; {c.section}{" "}
                      <span className="text-[#64748B]">
                        (Updated {formatDate(c.last_updated).split(",")[0]} · score {c.relevance_score})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Agent-Reviewed Draft Reply */}
            <div>
              <label className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                Suggested Customer Reply (Review / Edit Before Sending)
              </label>
              <textarea
                rows={3}
                value={replyDraft}
                onChange={(e) => setReplyDraft(e.target.value)}
                className="mt-1 w-full rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2.5 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:bg-white focus:outline-none"
              />
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                <select
                  value={nextStatus}
                  onChange={(e) => setNextStatus(e.target.value)}
                  className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1.5 text-xs text-[#0B1733]"
                >
                  <option value="">Keep status ({ticket.status})</option>
                  <option value="awaiting_customer">Set Awaiting Customer</option>
                  <option value="in_progress">Set In Progress</option>
                  <option value="escalated">Set Escalated</option>
                  <option value="resolved">Set Resolved</option>
                </select>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={!replyDraft.trim()}
                    onClick={() => void handleCopyReply()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs font-semibold text-[#0B1733] transition-colors hover:border-[#14B8A6] disabled:opacity-50"
                  >
                    {copiedReply ? (
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="h-3.5 w-3.5 text-[#14B8A6]" />
                    )}
                    {copiedReply ? "Copied" : "Copy Response"}
                  </button>
                  <button
                    type="button"
                    disabled={sendingReply || !replyDraft.trim()}
                    onClick={() => void handleSendReviewedReply()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#13254F] disabled:opacity-50"
                  >
                    <Send className="h-3.5 w-3.5 text-[#14B8A6]" />
                    {sendingReply ? "Sending..." : "Send Reviewed Reply to Customer"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
