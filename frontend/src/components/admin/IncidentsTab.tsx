"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Radar, ShieldCheck, Sparkles } from "lucide-react";
import {
  fetchAdminIncidentDetail,
  remediateAdminSilentIncident,
  scanAdminSilentIncidents,
  updateAdminIncidentStatus,
} from "@/lib/adminApi";
import { formatDate, formatINR } from "@/lib/api";
import type { Incident, IncidentDetailResponse } from "@/lib/types";
import { AdminBadge, AgentNameBadge } from "./AdminBadges";
import { CrossSignalPanel, SlaAndRiskPanel } from "./CrossSignalAndSlaPanels";

interface Props {
  token: string;
  incidents: Incident[];
  initialSelectedIncidentId: string | null;
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

const INCIDENT_STATUSES: Incident["status"][] = [
  "detected",
  "investigating",
  "confirmed",
  "mitigating",
  "resolved",
  "closed",
  "dismissed",
];

export function IncidentsTab({
  token,
  incidents,
  initialSelectedIncidentId,
  onRefreshAll,
  onNotify,
  onAuthError,
}: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(
    initialSelectedIncidentId
  );
  const [subView, setSubView] = useState<"silent" | "cross_signal" | "sla_risk">("silent");
  const [detail, setDetail] = useState<IncidentDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [updatingStatus, setUpdatingStatus] = useState(false);
  const [remediating, setRemediating] = useState(false);
  const [statusNote, setStatusNote] = useState("");
  const [remediationNote, setRemediationNote] = useState("");

  useEffect(() => {
    if (initialSelectedIncidentId) {
      setSelectedId(initialSelectedIncidentId);
    }
  }, [initialSelectedIncidentId]);

  const activeIncident =
    incidents.find((i) => i.id === selectedId) || incidents[0] || null;

  useEffect(() => {
    if (!activeIncident) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchAdminIncidentDetail(token, activeIncident.id)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((err) => {
        if (!cancelled) onAuthError(err);
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeIncident?.id, activeIncident?.status, token, onAuthError]);

  async function handleScanSilentIssues() {
    setScanning(true);
    try {
      const res = await scanAdminSilentIncidents(token);
      onNotify(
        `Silent Detector scanned ${res.scanned_unprocessed_events} unprocessed event(s) -> ` +
          `${res.incident_count} new verified incident(s) created.`
      );
      await onRefreshAll();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Silent scan failed",
        true
      );
    } finally {
      setScanning(false);
    }
  }

  async function handleStatusUpdate(nextStatus: Incident["status"]) {
    if (!activeIncident) return;
    setUpdatingStatus(true);
    try {
      await updateAdminIncidentStatus(
        token,
        activeIncident.id,
        nextStatus,
        statusNote
      );
      onNotify(
        `Incident ${activeIncident.incident_code} status updated to ${nextStatus}.`
      );
      setStatusNote("");
      await onRefreshAll();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to update incident status",
        true
      );
    } finally {
      setUpdatingStatus(false);
    }
  }

  async function handleProactiveRemediate() {
    if (!detail) return;
    setRemediating(true);
    try {
      const res = await remediateAdminSilentIncident(
        token,
        detail.incident.id,
        remediationNote
      );
      onNotify(
        `Proactive remediation finished for ${detail.incident.incident_code}: ` +
          `${res.auto_refunded_count} auto-refunded (<₹500), ${res.pending_approval_count} held for >=₹500 approval, ` +
          `${res.proactive_tickets_created} customer notices sent.`
      );
      setRemediationNote("");
      await onRefreshAll();
      const updatedDetail = await fetchAdminIncidentDetail(token, detail.incident.id);
      setDetail(updatedDetail);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Proactive remediation failed",
        true
      );
    } finally {
      setRemediating(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-1.5">
        <button
          type="button"
          onClick={() => setSubView("silent")}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            subView === "silent"
              ? "bg-[#0B1733] text-white"
              : "text-[#0B1733] hover:bg-white"
          }`}
        >
          Silent &amp; Cluster Incidents ({incidents.length})
        </button>
        <button
          type="button"
          onClick={() => setSubView("cross_signal")}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            subView === "cross_signal"
              ? "bg-[#0B1733] text-white"
              : "text-[#0B1733] hover:bg-white"
          }`}
        >
          Cross-Signal Intelligence 2.0
        </button>
        <button
          type="button"
          onClick={() => setSubView("sla_risk")}
          className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
            subView === "sla_risk"
              ? "bg-[#0B1733] text-white"
              : "text-[#0B1733] hover:bg-white"
          }`}
        >
          SLA, Workload &amp; Risk Signals
        </button>
      </div>

      {subView === "cross_signal" && (
        <CrossSignalPanel
          token={token}
          onRefreshAll={onRefreshAll}
          onNotify={onNotify}
          onAuthError={onAuthError}
        />
      )}

      {subView === "sla_risk" && (
        <SlaAndRiskPanel
          token={token}
          onRefreshAll={onRefreshAll}
          onNotify={onNotify}
          onAuthError={onAuthError}
        />
      )}

      {subView === "silent" && (
      <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <Radar className="h-4 w-4 text-rose-600" />
            Silent Issues &amp; Triggered Incidents ({incidents.length})
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Thresholds: 1 = Individual &middot; 2 = Monitor &middot; 3 = Warning &middot; 4+ verified backend failures = Proactive Incident (even with 0 complaints).
          </p>
        </div>
        <button
          type="button"
          disabled={scanning}
          onClick={() => void handleScanSilentIssues()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#13254F] disabled:opacity-50"
        >
          <Radar className="h-3.5 w-3.5 text-[#14B8A6]" />
          {scanning ? "Scanning Telemetry..." : "Scan Silent Issues"}
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left pane: Incident List */}
        <div className="space-y-2.5 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-5">
          {incidents.length === 0 ? (
            <p className="py-10 text-center text-xs text-[#64748B]">
              No incidents detected yet. Click &ldquo;Scan Silent Issues&rdquo; to inspect unprocessed telemetry.
            </p>
          ) : (
            <div className="max-h-[640px] space-y-2.5 overflow-y-auto pr-1">
              {incidents.map((inc) => {
                const selected = activeIncident?.id === inc.id;
                return (
                  <button
                    key={inc.id}
                    type="button"
                    onClick={() => setSelectedId(inc.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                      selected
                        ? "border-[#14B8A6] bg-[#14B8A6]/5"
                        : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="font-mono text-xs font-bold text-[#0B1733]">
                        {inc.incident_code}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <AdminBadge value={inc.severity} />
                        <AdminBadge value={inc.status} />
                      </div>
                    </div>
                    <p className="mt-1 text-xs font-semibold text-[#0B1733]">
                      {inc.incident_type.replace(/_/g, " ")}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-[#64748B]">
                      <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-medium text-[#0B1733]">
                        source: {inc.detection_source}
                      </span>
                      <span>
                        {inc.affected_transaction_count} tx &middot;{" "}
                        {inc.affected_customer_count} customers
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Right pane: Incident Detail & Evidence */}
        <div className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-5 shadow-sm lg:col-span-7">
          {!activeIncident ? (
            <div className="flex h-64 items-center justify-center text-sm text-[#64748B]">
              Select an incident to inspect verified DB evidence and affected accounts.
            </div>
          ) : loadingDetail || !detail ? (
            <p className="py-10 text-center text-xs text-[#64748B]">
              Loading incident evidence...
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#D8DEE8] pb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-bold text-[#0B1733]">
                      {detail.incident.incident_code}
                    </span>
                    <AdminBadge value={detail.incident.severity} />
                    <AdminBadge value={detail.incident.status} />
                  </div>
                  <p className="mt-1 text-xs font-medium text-[#64748B]">
                    Detected: {formatDate(detail.incident.detected_at)} &middot; Source:{" "}
                    <span className="font-semibold text-[#0B1733]">
                      {detail.incident.detection_source}
                    </span>
                  </p>
                </div>
                <div className="text-right text-xs">
                  <p className="font-bold text-[#0B1733]">
                    {detail.incident.affected_transaction_count} Affected Records
                  </p>
                  <p className="text-[#64748B]">
                    {detail.incident.affected_customer_count} Distinct Customers
                  </p>
                </div>
              </div>

              {detail.incident.verified_cause && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-950">
                  <p className="flex items-center gap-1.5 font-bold">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-700" />
                    Verified Root Cause
                  </p>
                  <p className="mt-1">{detail.incident.verified_cause}</p>
                  {detail.incident.recommended_action && (
                    <p className="mt-2 font-medium text-amber-900">
                      Recommended Action: {detail.incident.recommended_action}
                    </p>
                  )}
                </div>
              )}

              {detail.incident.evidence_summary &&
                (Array.isArray(detail.incident.evidence_summary.confirmed_facts) ||
                  Array.isArray(detail.incident.evidence_summary.observed_correlations)) && (
                  <div className="grid gap-2.5 sm:grid-cols-2 text-[11px]">
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3">
                      <p className="font-bold uppercase text-emerald-900">Confirmed Facts</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-emerald-950">
                        {((detail.incident.evidence_summary.confirmed_facts as string[]) || []).map(
                          (f, idx) => (
                            <li key={idx}>{f}</li>
                          )
                        )}
                      </ul>
                    </div>
                    <div className="rounded-xl border border-slate-200 bg-[#F3F6FA] p-3">
                      <p className="font-bold uppercase text-[#0B1733]">
                        Observed Correlations &amp; Suspected Causes
                      </p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[#334155]">
                        {((detail.incident.evidence_summary.observed_correlations as string[]) || []).map(
                          (c, idx) => (
                            <li key={`obs-${idx}`}>{c}</li>
                          )
                        )}
                        {((detail.incident.evidence_summary.suspected_root_causes as string[]) || []).map(
                          (s, idx) => (
                            <li key={`sus-${idx}`}>[Suspected] {s}</li>
                          )
                        )}
                      </ul>
                    </div>
                  </div>
                )}

              {detail.incident.investigation_status !== "false_positive" &&
                detail.incident.status !== "dismissed" && (
                  <div className="rounded-xl border border-[#14B8A6]/40 bg-[#14B8A6]/5 p-3.5">
                    <p className="flex items-center gap-1.5 text-xs font-bold text-[#0B1733]">
                      <Sparkles className="h-3.5 w-3.5 text-[#14B8A6]" />
                      Proactive Zero-Complaint Self-Healing
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Automatically resolves affected payments before customers complain (&lt; &#8377;500 auto-refund + verified; &ge; &#8377;500 held in Human Approval Queue; customer-safe update sent).
                    </p>
                    <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
                      <input
                        type="text"
                        value={remediationNote}
                        onChange={(e) => setRemediationNote(e.target.value)}
                        placeholder="Optional internal remediation note..."
                        className="flex-1 rounded-lg border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs focus:border-[#14B8A6] focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={remediating}
                        onClick={() => void handleProactiveRemediate()}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#14B8A6] px-4 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {remediating
                          ? "Remediating..."
                          : "Auto-Remediate Silent Customers"}
                      </button>
                    </div>
                  </div>
                )}

              {/* Status Lifecycle Controls */}
              <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wide text-[#0B1733]">
                  Update Incident Lifecycle Status
                </p>
                <input
                  type="text"
                  value={statusNote}
                  onChange={(e) => setStatusNote(e.target.value)}
                  placeholder="Optional engineering note..."
                  className="mt-2 w-full rounded-lg border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs focus:border-[#14B8A6] focus:outline-none"
                />
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {INCIDENT_STATUSES.map((st) => (
                    <button
                      key={st}
                      type="button"
                      disabled={updatingStatus || detail.incident.status === st}
                      onClick={() => void handleStatusUpdate(st)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                        detail.incident.status === st
                          ? "bg-[#0B1733] text-white"
                          : "border border-[#D8DEE8] bg-white text-[#0B1733] hover:border-[#14B8A6]"
                      } disabled:opacity-60`}
                    >
                      {st}
                    </button>
                  ))}
                </div>
              </div>

              {/* Affected Payments */}
              {detail.affected_payments.length > 0 && (
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                    Affected Payments Verified ({detail.affected_payments.length})
                  </h4>
                  <div className="mt-2 overflow-x-auto rounded-xl border border-[#D8DEE8]">
                    <table className="min-w-full divide-y divide-[#D8DEE8] text-xs">
                      <thead className="bg-[#F3F6FA] text-left text-[11px] font-semibold text-[#64748B]">
                        <tr>
                          <th className="px-3 py-2">Payment Ref</th>
                          <th className="px-3 py-2">Amount</th>
                          <th className="px-3 py-2">Method</th>
                          <th className="px-3 py-2">Status</th>
                          <th className="px-3 py-2">Reason</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#D8DEE8] bg-white">
                        {detail.affected_payments.map((p) => (
                          <tr key={p.id}>
                            <td className="px-3 py-2 font-mono font-semibold text-[#0B1733]">
                              {p.payment_ref}
                            </td>
                            <td className="px-3 py-2 font-semibold">
                              {formatINR(Number(p.amount))}
                            </td>
                            <td className="px-3 py-2 text-[#64748B]">
                              {p.payment_method}
                            </td>
                            <td className="px-3 py-2">
                              <AdminBadge value={p.status} />
                            </td>
                            <td className="px-3 py-2 text-[#64748B]">
                              {p.failure_reason || "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Affected Customers */}
              {detail.affected_customers.length > 0 && (
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                    Affected Customers ({detail.affected_customers.length})
                  </h4>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {detail.affected_customers.map((c) => (
                      <span
                        key={c.id}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1 text-xs text-[#0B1733]"
                      >
                        <ShieldCheck className="h-3.5 w-3.5 text-[#14B8A6]" />
                        <span className="font-semibold">{c.full_name}</span>
                        <span className="text-[#64748B]">({c.email})</span>
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Incident AI Trace */}
              {detail.ai_events.length > 0 && (
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                    Detection &amp; Investigation AI Trace ({detail.ai_events.length})
                  </h4>
                  <div className="mt-2 max-h-48 space-y-2 overflow-y-auto pr-1">
                    {detail.ai_events.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2.5 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <AgentNameBadge agentName={ev.agent_name} />
                          {ev.validation_outcome && (
                            <AdminBadge value={ev.validation_outcome} />
                          )}
                        </div>
                        {ev.findings && (
                          <p className="mt-1 text-[#0B1733]">{ev.findings}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
      </>
      )}
    </div>
  );
}
