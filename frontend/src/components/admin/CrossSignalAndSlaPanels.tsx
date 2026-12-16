"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Clock,
  GitMerge,
  RefreshCw,
  ShieldAlert,
  Users,
} from "lucide-react";
import {
  fetchCrossSignalIncidents,
  fetchRiskSignals,
  fetchSlaSummary,
  promoteCrossSignalIncident,
  reviewFraudRiskSignal,
  runSlaEscalationSweep,
  updateSlaConfig,
} from "@/lib/adminApi";
import { formatDate } from "@/lib/api";
import type {
  CrossSignalResponse,
  RiskSignalTicket,
  SlaSummaryResponse,
} from "@/lib/types";
import { AdminBadge } from "./AdminBadges";

interface CrossSignalProps {
  token: string;
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

export function CrossSignalPanel({
  token,
  onRefreshAll,
  onNotify,
  onAuthError,
}: CrossSignalProps) {
  const [data, setData] = useState<CrossSignalResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [promotingSig, setPromotingSig] = useState<string | null>(null);

  const loadCrossSignal = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchCrossSignalIncidents(token);
      setData(res);
    } catch (err) {
      onAuthError(err);
    } finally {
      setLoading(false);
    }
  }, [token, onAuthError]);

  useEffect(() => {
    void loadCrossSignal();
  }, [loadCrossSignal]);

  async function handlePromote(signature: string) {
    setPromotingSig(signature);
    try {
      const res = await promoteCrossSignalIncident(token, signature);
      onNotify(
        res.created_new
          ? `Promoted Cross-Signal incident ${res.incident.incident_code}.`
          : `Linked to existing incident ${res.incident.incident_code}.`
      );
      await Promise.all([onRefreshAll(), loadCrossSignal()]);
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Failed to promote incident", true);
    } finally {
      setPromotingSig(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <GitMerge className="h-4 w-4 text-[#14B8A6]" />
            Cross-Signal Incident Intelligence 2.0
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Correlates tickets, payments, orphan checkouts, deliveries, refunds, and system events — distinguishing Confirmed Technical Causes from Suspected Correlations.
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void loadCrossSignal()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 text-[#14B8A6] ${loading ? "animate-spin" : ""}`} />
          Re-Analyze Signals
        </button>
      </div>

      {data && (
        <div className="grid gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Correlated Findings</p>
            <p className="mt-1 text-xl font-bold text-[#0B1733]">{data.summary.total_correlations}</p>
          </div>
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-3">
            <p className="text-[11px] font-semibold text-rose-800">Confirmed Technical Causes</p>
            <p className="mt-1 text-xl font-bold text-rose-700">{data.summary.confirmed_technical_causes}</p>
          </div>
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
            <p className="text-[11px] font-semibold text-amber-800">Suspected Correlations</p>
            <p className="mt-1 text-xl font-bold text-amber-700">{data.summary.suspected_correlations}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Records Correlated</p>
            <p className="mt-1 text-xs font-medium text-[#0B1733]">
              {data.summary.signals_evaluated.tickets} tickets &middot; {data.summary.signals_evaluated.payments} payments &middot; {data.summary.signals_evaluated.system_events} sys events
            </p>
          </div>
        </div>
      )}

      {data?.correlations.map((c) => (
        <div
          key={c.correlation_id}
          className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                    c.certainty_type === "confirmed_technical_cause"
                      ? "bg-rose-100 text-rose-800"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {c.certainty_label}
                </span>
                <AdminBadge value={c.severity} />
                {c.incident_category && (
                  <span className="rounded bg-[#F3F6FA] px-2 py-0.5 text-[10px] font-semibold text-[#0B1733]">
                    {c.incident_category.replace(/_/g, " ")}
                  </span>
                )}
                {typeof c.confidence_level === "number" && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#0B1733]">
                    {Math.round(c.confidence_level * 100)}% conf
                  </span>
                )}
                {c.linked_incident_code && (
                  <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#0B1733]">
                    {c.linked_incident_code}
                  </span>
                )}
              </div>
              <h3 className="mt-1.5 text-sm font-bold text-[#0B1733]">{c.title}</h3>
              <p className="text-[11px] text-[#64748B]">
                Sources: {c.signal_sources.join(", ")} &middot; Affected Customers: {c.affected_customer_count}
                {c.first_observed_at && ` · First: ${formatDate(c.first_observed_at)}`}
                {c.latest_observed_at && ` · Latest: ${formatDate(c.latest_observed_at)}`}
                {c.related_incident_ids && c.related_incident_ids.length > 0 && ` · Grouped Incidents: ${c.related_incident_ids.length}`}
              </p>
            </div>
            {!c.linked_incident_id && (
              <button
                type="button"
                disabled={promotingSig === c.signature}
                onClick={() => void handlePromote(c.signature)}
                className="rounded-lg bg-[#14B8A6] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0D9488] disabled:opacity-50"
              >
                {promotingSig === c.signature ? "Promoting..." : "Track as Incident"}
              </button>
            )}
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-xl bg-[#F3F6FA] p-3 text-xs">
              <p className="text-[11px] font-bold uppercase text-[#64748B]">Connecting Evidence</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[#0B1733]">
                {c.connecting_evidence.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
              {c.common_system_events.length > 0 && (
                <p className="mt-2 text-[11px] text-[#64748B]">
                  <span className="font-semibold text-[#0B1733]">System Events:</span>{" "}
                  {c.common_system_events.map((ev) => `${ev.event_type} (${ev.count})`).join(", ")}
                </p>
              )}
            </div>

            <div className="rounded-xl bg-[#F3F6FA] p-3 text-xs space-y-1.5">
              {c.confirmed_facts && c.confirmed_facts.length > 0 && (
                <p>
                  <span className="font-bold text-emerald-800">Confirmed Facts:</span>{" "}
                  {c.confirmed_facts.join(" · ")}
                </p>
              )}
              {c.observed_correlations && c.observed_correlations.length > 0 && (
                <p>
                  <span className="font-bold text-[#0B1733]">Observed Correlations:</span>{" "}
                  {c.observed_correlations.join(" · ")}
                </p>
              )}
              <p>
                <span className="font-bold text-amber-800">Suspected Root Cause:</span>{" "}
                {c.suspected_root_causes && c.suspected_root_causes.length > 0
                  ? c.suspected_root_causes.join(" · ")
                  : c.possible_root_cause}
              </p>
              {c.verified_root_causes && c.verified_root_causes.length > 0 && (
                <p>
                  <span className="font-bold text-rose-800">Verified Root Cause:</span>{" "}
                  {c.verified_root_causes.join(" · ")}
                </p>
              )}
              <p>
                <span className="font-bold text-[#0B1733]">Recommended Investigation:</span>{" "}
                {c.recommended_investigation}
              </p>
              <p className="text-[11px] text-[#64748B]">
                Payments: {c.related_transactions.payment_refs.join(", ") || "—"} &middot; Tickets:{" "}
                {c.related_transactions.ticket_numbers.join(", ") || "—"}
              </p>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export function SlaMonitoringPanel({
  token,
  onRefreshAll,
  onNotify,
  onAuthError,
}: CrossSignalProps) {
  const [slaData, setSlaData] = useState<SlaSummaryResponse | null>(null);
  const [targets, setTargets] = useState({ critical: 15, high: 60, medium: 240, low: 1440 });
  const [responseTargets, setResponseTargets] = useState({
    critical: 5,
    high: 15,
    medium: 60,
    low: 240,
  });
  const [savingSla, setSavingSla] = useState(false);
  const [sweeping, setSweeping] = useState(false);

  const loadSla = useCallback(async () => {
    try {
      const slaRes = await fetchSlaSummary(token);
      setSlaData(slaRes);
      setTargets(slaRes.sla_targets_minutes);
      if (slaRes.response_targets_minutes) {
        setResponseTargets(slaRes.response_targets_minutes);
      }
    } catch (err) {
      onAuthError(err);
    }
  }, [token, onAuthError]);

  useEffect(() => {
    void loadSla();
  }, [loadSla]);

  async function handleSaveTargets() {
    setSavingSla(true);
    try {
      await updateSlaConfig(token, {
        ...targets,
        response_critical: responseTargets.critical,
        response_high: responseTargets.high,
        response_medium: responseTargets.medium,
        response_low: responseTargets.low,
      });
      onNotify("Configurable SLA response and resolution target windows updated.");
      await loadSla();
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Failed to update SLA config", true);
    } finally {
      setSavingSla(false);
    }
  }

  async function handleRunSweep() {
    setSweeping(true);
    try {
      const res = await runSlaEscalationSweep(token);
      onNotify(
        `Deterministic SLA sweep finished: ${res.escalated_count} breached ticket(s) escalated.`
      );
      await Promise.all([onRefreshAll(), loadSla()]);
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "SLA sweep failed", true);
    } finally {
      setSweeping(false);
    }
  }

  return (
    <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <Clock className="h-4 w-4 text-[#14B8A6]" />
            Intelligent SLA &amp; Deterministic Escalation Control
          </h2>
          <p className="text-xs text-[#64748B]">
            Configurable first-response &amp; resolution target windows per priority; deterministic backend rules enforce SLA escalations.
          </p>
        </div>
        <button
          type="button"
          disabled={sweeping}
          onClick={() => void handleRunSweep()}
          className="rounded-lg bg-[#0B1733] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          {sweeping ? "Checking SLAs..." : "Enforce Deterministic SLA Escalations"}
        </button>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-5 items-end">
        {(["critical", "high", "medium", "low"] as const).map((prio) => (
          <div key={prio} className="space-y-1.5 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2">
            <p className="text-[11px] font-bold uppercase text-[#0B1733]">{prio}</p>
            <label className="block text-[10px] font-semibold text-[#64748B]">
              Response (min)
              <input
                type="number"
                min={1}
                max={1440}
                value={responseTargets[prio]}
                onChange={(e) =>
                  setResponseTargets((prev) => ({
                    ...prev,
                    [prio]: Number(e.target.value) || 5,
                  }))
                }
                className="mt-0.5 w-full rounded border border-[#D8DEE8] bg-white px-2 py-1 text-xs text-[#0B1733]"
              />
            </label>
            <label className="block text-[10px] font-semibold text-[#64748B]">
              Resolution (min)
              <input
                type="number"
                min={5}
                max={10080}
                value={targets[prio]}
                onChange={(e) =>
                  setTargets((prev) => ({ ...prev, [prio]: Number(e.target.value) || 15 }))
                }
                className="mt-0.5 w-full rounded border border-[#D8DEE8] bg-white px-2 py-1 text-xs text-[#0B1733]"
              />
            </label>
          </div>
        ))}
        <button
          type="button"
          disabled={savingSla}
          onClick={() => void handleSaveTargets()}
          className="rounded-lg bg-[#14B8A6] px-3 py-2 text-xs font-semibold text-white hover:bg-[#0D9488] disabled:opacity-50"
        >
          {savingSla ? "Saving..." : "Save SLA Config"}
        </button>
      </div>

      {slaData && (
        <div className="grid gap-4 pt-2 lg:grid-cols-2">
          <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
            <p className="flex items-center gap-1.5 text-xs font-bold text-[#0B1733]">
              <Users className="h-3.5 w-3.5 text-[#14B8A6]" />
              Department Workload Visibility
            </p>
            <div className="mt-2 space-y-1.5 text-xs">
              {slaData.department_workloads.map((d) => (
                <div
                  key={d.department}
                  className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5"
                >
                  <span className="font-semibold text-[#0B1733]">{d.department}</span>
                  <span className="text-[11px] text-[#64748B]">
                    {d.active_tickets} active &middot;{" "}
                    <span className={d.breached_count > 0 ? "font-bold text-rose-700" : ""}>
                      {d.breached_count} breached
                    </span>{" "}
                    &middot; {d.at_risk_count} at risk
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
            <p className="flex items-center gap-1.5 text-xs font-bold text-[#0B1733]">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
              Active SLA Breach Warnings ({slaData.sla_watch_tickets.length})
            </p>
            <div className="mt-2 max-h-44 space-y-1.5 overflow-y-auto text-xs">
              {slaData.sla_watch_tickets.length === 0 ? (
                <p className="text-[#64748B]">All active tickets are currently within SLA bounds.</p>
              ) : (
                slaData.sla_watch_tickets.map((t) => (
                  <div
                    key={t.ticket_id}
                    className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5"
                  >
                    <span className="truncate font-mono text-[11px] font-semibold text-[#0B1733]">
                      {t.ticket_number} ({t.priority})
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                        t.sla_state === "breached"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {t.sla_state} ({t.remaining_minutes}m res
                      {typeof t.response_remaining_minutes === "number"
                        ? ` · ${t.response_remaining_minutes}m resp`
                        : ""}
                      )
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function FraudMonitoringPanel({
  token,
  onNotify,
  onAuthError,
}: Pick<CrossSignalProps, "token" | "onNotify" | "onAuthError">) {
  const [riskSignals, setRiskSignals] = useState<RiskSignalTicket[]>([]);
  const [search, setSearch] = useState("");
  const [reviewNote, setReviewNote] = useState("");
  const [reviewingId, setReviewingId] = useState<string | null>(null);

  const loadSignals = useCallback(async () => {
    try {
      const res = await fetchRiskSignals(token);
      setRiskSignals(res.risk_signals);
    } catch (err) {
      onAuthError(err);
    }
  }, [token, onAuthError]);

  useEffect(() => {
    void loadSignals();
  }, [loadSignals]);

  async function handleReview(
    ticketId: string,
    decision: "cleared" | "escalated" | "pending_review"
  ) {
    setReviewingId(ticketId);
    try {
      await reviewFraudRiskSignal(token, ticketId, decision, reviewNote.trim());
      onNotify(`Risk signal updated to ${decision}.`);
      await loadSignals();
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Failed to update risk review", true);
    } finally {
      setReviewingId(null);
    }
  }

  const filtered = riskSignals.filter((rs) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      rs.ticket_number.toLowerCase().includes(q) ||
      rs.subject.toLowerCase().includes(q) ||
      rs.indicators.some(
        (ind) =>
          ind.code.toLowerCase().includes(q) || ind.detail.toLowerCase().includes(q)
      )
    );
  });

  return (
    <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            Fraud &amp; Abuse Risk Signals Queue ({riskSignals.length})
          </h2>
          <p className="text-xs text-[#64748B]">
            Flags repeated refund claims, multiple refunds per payment, duplicate UTR refs, repeated cancellations, or evidence mismatches for specialist review — never auto-labels customers fraudulent.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadSignals()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs font-semibold text-[#0B1733] hover:border-[#14B8A6]"
        >
          <RefreshCw className="h-3.5 w-3.5 text-[#14B8A6]" />
          Refresh
        </button>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search ticket number, pattern code, or detail..."
          className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:bg-white focus:outline-none"
        />
        <input
          type="text"
          value={reviewNote}
          onChange={(e) => setReviewNote(e.target.value)}
          placeholder="Optional specialist review note before clicking Clear / Escalate..."
          className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:bg-white focus:outline-none"
        />
      </div>

      {filtered.length === 0 ? (
        <p className="py-4 text-xs text-[#64748B]">
          No suspicious risk patterns flagged across recent tickets.
        </p>
      ) : (
        <div className="space-y-2">
          {filtered.map((rs) => (
            <div
              key={rs.ticket_id}
              className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono font-bold text-[#0B1733]">
                  {rs.ticket_number} &middot; {rs.subject}
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-bold text-amber-900">
                    Risk: {rs.risk_level} ({rs.risk_score}/100)
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                      rs.review_status === "cleared"
                        ? "bg-emerald-100 text-emerald-800"
                        : rs.review_status === "escalated"
                        ? "bg-rose-100 text-rose-800"
                        : "bg-slate-100 text-[#0B1733]"
                    }`}
                  >
                    {(rs.review_status || "pending_review").replace(/_/g, " ")}
                  </span>
                </div>
              </div>
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-amber-950">
                {rs.indicators.map((ind, idx) => (
                  <li key={idx}>
                    [{ind.code}] {ind.detail}
                  </li>
                ))}
              </ul>
              {rs.recommended_investigation && (
                <p className="text-[11px] text-amber-900">
                  <span className="font-semibold">Recommended Investigation:</span>{" "}
                  {rs.recommended_investigation}
                </p>
              )}
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <button
                  type="button"
                  disabled={reviewingId === rs.ticket_id || rs.review_status === "cleared"}
                  onClick={() => void handleReview(rs.ticket_id, "cleared")}
                  className="rounded-lg bg-emerald-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  Clear Signal
                </button>
                <button
                  type="button"
                  disabled={reviewingId === rs.ticket_id || rs.review_status === "escalated"}
                  onClick={() => void handleReview(rs.ticket_id, "escalated")}
                  className="rounded-lg bg-rose-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                >
                  Escalate to Fraud Review
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function SlaAndRiskPanel(props: CrossSignalProps) {
  return (
    <div className="space-y-4">
      <SlaMonitoringPanel {...props} />
      <FraudMonitoringPanel
        token={props.token}
        onNotify={props.onNotify}
        onAuthError={props.onAuthError}
      />
    </div>
  );
}
