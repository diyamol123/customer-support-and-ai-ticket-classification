"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  History,
  RefreshCw,
  Search,
  Sparkles,
  UserCheck,
} from "lucide-react";
import {
  fetchCustomerIntelligenceDetail,
  fetchCustomerIntelligenceDirectory,
  fetchTicketPredictionsList,
  updateCustomerMemory,
} from "@/lib/adminApi";
import { formatDate, formatINR } from "@/lib/api";
import type {
  AdminTicketPredictionRow,
  CustomerIntelligenceDetailResponse,
  CustomerIntelligenceDirectoryItem,
} from "@/lib/types";
import { AdminBadge } from "./AdminBadges";

interface PredictiveProps {
  token: string;
  onOpenTicket: (ticketId: string) => void;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

interface CustomerProps {
  token: string;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

const PAGE_SIZE = 8;

export function PredictiveIntelligenceTab({
  token,
  onOpenTicket,
  onNotify,
  onAuthError,
}: PredictiveProps) {
  const [rows, setRows] = useState<AdminTicketPredictionRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState<string>("all");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const loadPredictions = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchTicketPredictionsList(token);
      setRows(res.predictions || []);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to load ticket predictions",
        true
      );
    } finally {
      setLoading(false);
    }
  }, [token, onAuthError, onNotify]);

  useEffect(() => {
    void loadPredictions();
  }, [loadPredictions]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (riskFilter !== "all" && r.prediction.escalation_risk !== riskFilter) {
        return false;
      }
      if (!q) return true;
      return (
        r.ticket_number.toLowerCase().includes(q) ||
        (r.subject || "").toLowerCase().includes(q) ||
        (r.category || "").toLowerCase().includes(q) ||
        r.prediction.recommended_action.toLowerCase().includes(q)
      );
    });
  }, [rows, search, riskFilter]);

  useEffect(() => {
    setPage(1);
  }, [search, riskFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const paged = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const active =
    filtered.find((r) => r.ticket_id === selectedId) || paged[0] || null;

  const highEsc = rows.filter((r) =>
    ["critical", "high", "elevated"].includes(r.prediction.escalation_risk)
  ).length;
  const highBreach = rows.filter((r) => r.prediction.sla_breach_risk === "high").length;
  const highComplex = rows.filter(
    (r) => r.prediction.resolution_complexity === "high"
  ).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <Sparkles className="h-4 w-4 text-[#14B8A6]" />
            Predictive Ticket Intelligence Overview ({rows.length})
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Explainable heuristic escalation, SLA breach, reopening, and complexity risk scoring grounded in ticket history &amp; payment incidents (never fake calibrated probabilities).
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void loadPredictions()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 text-[#14B8A6] ${loading ? "animate-spin" : ""}`} />
          Refresh Predictions
        </button>
      </div>

      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
          <p className="text-[11px] font-semibold text-[#64748B]">Evaluated Tickets</p>
          <p className="mt-1 text-xl font-bold text-[#0B1733]">{rows.length}</p>
        </div>
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
          <p className="text-[11px] font-semibold text-amber-900">Elevated / Critical Escalation</p>
          <p className="mt-1 text-xl font-bold text-amber-700">{highEsc}</p>
        </div>
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3">
          <p className="text-[11px] font-semibold text-rose-900">High SLA Breach Risk</p>
          <p className="mt-1 text-xl font-bold text-rose-700">{highBreach}</p>
        </div>
        <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
          <p className="text-[11px] font-semibold text-[#64748B]">High Complexity Cases</p>
          <p className="mt-1 text-xl font-bold text-[#0F766E]">{highComplex}</p>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-7">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search ticket #, subject, category..."
                className="w-full rounded-lg border border-[#D8DEE8] py-1.5 pl-8 pr-3 text-xs focus:border-[#14B8A6] focus:outline-none"
              />
            </div>
            <select
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1.5 text-xs font-medium text-[#0B1733]"
            >
              <option value="all">All Escalation Tiers</option>
              <option value="critical">Critical</option>
              <option value="elevated">Elevated</option>
              <option value="low">Low</option>
            </select>
          </div>

          {paged.length === 0 ? (
            <p className="py-8 text-center text-xs text-[#64748B]">
              No predicted tickets match the selected filter.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-[#D8DEE8]">
              <table className="min-w-full divide-y divide-[#D8DEE8] text-xs">
                <thead className="bg-[#F3F6FA] text-left text-[11px] font-semibold text-[#64748B]">
                  <tr>
                    <th className="px-3 py-2">Ticket</th>
                    <th className="px-3 py-2">Escalation</th>
                    <th className="px-3 py-2">SLA Breach</th>
                    <th className="px-3 py-2">Complexity</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#D8DEE8] bg-white">
                  {paged.map((r) => {
                    const isSel = active?.ticket_id === r.ticket_id;
                    return (
                      <tr
                        key={r.ticket_id}
                        onClick={() => setSelectedId(r.ticket_id)}
                        className={`cursor-pointer transition-colors ${
                          isSel ? "bg-[#14B8A6]/10" : "hover:bg-[#F3F6FA]"
                        }`}
                      >
                        <td className="px-3 py-2">
                          <p className="font-mono font-bold text-[#0B1733]">{r.ticket_number}</p>
                          <p className="max-w-[200px] truncate text-[11px] text-[#64748B]">
                            {r.subject || r.category}
                          </p>
                        </td>
                        <td className="px-3 py-2 font-semibold capitalize text-[#0B1733]">
                          {r.prediction.escalation_risk}
                        </td>
                        <td className="px-3 py-2 capitalize text-[#64748B]">
                          {r.prediction.sla_breach_risk}
                        </td>
                        <td className="px-3 py-2 capitalize text-[#64748B]">
                          {r.prediction.resolution_complexity || "medium"}
                        </td>
                        <td className="px-3 py-2">
                          <AdminBadge value={r.status} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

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

        <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-5">
          {!active ? (
            <p className="py-12 text-center text-xs text-[#64748B]">
              Select a ticket row to inspect predictive intelligence details.
            </p>
          ) : (
            <>
              <div className="flex items-start justify-between gap-2 border-b border-[#D8DEE8] pb-3">
                <div>
                  <p className="font-mono text-sm font-bold text-[#0B1733]">
                    {active.ticket_number}
                  </p>
                  <p className="text-xs text-[#64748B]">
                    {active.subject} &middot; {active.department}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onOpenTicket(active.ticket_id)}
                  className="inline-flex items-center gap-1 rounded-lg bg-[#0B1733] px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-[#13254F]"
                >
                  Open Copilot
                  <ArrowUpRight className="h-3 w-3 text-[#14B8A6]" />
                </button>
              </div>

              <div className="space-y-2 rounded-xl bg-[#F3F6FA] p-3 text-xs">
                <p>
                  <span className="font-bold text-[#0B1733]">Prediction:</span>{" "}
                  {active.prediction.prediction_result || active.prediction.escalation_risk}
                </p>
                <p>
                  <span className="font-bold text-[#0B1733]">Explanation:</span>{" "}
                  {active.prediction.explanation || active.prediction.calibration_note}
                </p>
                <p>
                  <span className="font-bold text-[#0B1733]">Recommended Action:</span>{" "}
                  {active.prediction.recommended_action}
                </p>
                <div className="flex flex-wrap gap-1.5 pt-1 text-[10px]">
                  <span className="rounded bg-white px-2 py-0.5 font-semibold text-[#0B1733]">
                    Reopen Risk: {active.prediction.reopen_risk}
                  </span>
                  <span className="rounded bg-white px-2 py-0.5 font-semibold text-[#0B1733]">
                    Complexity: {active.prediction.resolution_complexity || "medium"}
                  </span>
                  <span className="rounded bg-white px-2 py-0.5 font-semibold text-[#64748B]">
                    Calibrated: No ({active.prediction.historical_outcome_sample_size} sample)
                  </span>
                </div>
              </div>

              <div>
                <p className="text-[11px] font-bold uppercase text-[#64748B]">
                  Supporting Risk Drivers
                </p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-[#0B1733]">
                  {active.prediction.risk_drivers.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export function CustomerHistoryTab({ token, onNotify, onAuthError }: CustomerProps) {
  const [directory, setDirectory] = useState<CustomerIntelligenceDirectoryItem[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<CustomerIntelligenceDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [commPref, setCommPref] = useState("standard_concise");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const loadDirectory = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = await fetchCustomerIntelligenceDirectory(token);
      setDirectory(res.customers || []);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to load customer intelligence directory",
        true
      );
    } finally {
      setLoadingList(false);
    }
  }, [token, onAuthError, onNotify]);

  useEffect(() => {
    void loadDirectory();
  }, [loadDirectory]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return directory;
    return directory.filter(
      (c) =>
        c.full_name.toLowerCase().includes(q) || c.email.toLowerCase().includes(q)
    );
  }, [directory, search]);

  useEffect(() => {
    setPage(1);
  }, [search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const paged = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const activeCustomer =
    filtered.find((c) => c.id === selectedId) || paged[0] || null;

  useEffect(() => {
    if (!activeCustomer) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchCustomerIntelligenceDetail(token, activeCustomer.id)
      .then((res) => {
        if (!cancelled) {
          setDetail(res);
          setCommPref(
            res.memory_context.communication_preference || "standard_concise"
          );
          setNotes(res.memory_context.corrected_notes || "");
        }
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
  }, [activeCustomer?.id, token, onAuthError]);

  async function handleSaveCustomerMemory(e: React.FormEvent) {
    e.preventDefault();
    if (!activeCustomer) return;
    setSaving(true);
    try {
      await updateCustomerMemory(token, activeCustomer.id, {
        communication_preference: commPref,
        corrected_notes: notes,
      });
      onNotify("Customer memory & communication preferences saved.");
      const refreshed = await fetchCustomerIntelligenceDetail(token, activeCustomer.id);
      setDetail(refreshed);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to save customer memory",
        true
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <History className="h-4 w-4 text-[#14B8A6]" />
            Customer History &amp; Context Intelligence ({directory.length})
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Authorized customer timeline combining prior tickets, repeat/reopened signals, refund records, privacy opt-out status, and communication preferences.
          </p>
        </div>
        <button
          type="button"
          disabled={loadingList}
          onClick={() => void loadDirectory()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 text-[#14B8A6] ${loadingList ? "animate-spin" : ""}`} />
          Refresh Directory
        </button>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customer name or email..."
              className="w-full rounded-lg border border-[#D8DEE8] py-1.5 pl-8 pr-3 text-xs focus:border-[#14B8A6] focus:outline-none"
            />
          </div>

          {paged.length === 0 ? (
            <p className="py-8 text-center text-xs text-[#64748B]">No customers matched.</p>
          ) : (
            <div className="space-y-2">
              {paged.map((c) => {
                const isSel = activeCustomer?.id === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setSelectedId(c.id)}
                    className={`w-full rounded-xl border p-3 text-left text-xs transition-colors ${
                      isSel
                        ? "border-[#14B8A6] bg-[#14B8A6]/5"
                        : "border-[#D8DEE8] hover:bg-[#F3F6FA]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-[#0B1733]">{c.full_name}</span>
                      {c.repeat_signal && (
                        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                          Repeat Context
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-[#64748B]">{c.email}</p>
                    <p className="mt-1 text-[10px] text-[#475569]">
                      {c.ticket_count} tickets &middot; {c.order_count} orders &middot; {c.refund_count} refunds
                    </p>
                  </button>
                );
              })}
            </div>
          )}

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

        <div className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-7">
          {!activeCustomer ? (
            <p className="py-12 text-center text-xs text-[#64748B]">
              Select a customer to view context intelligence.
            </p>
          ) : loadingDetail || !detail ? (
            <p className="py-10 text-center text-xs text-[#64748B]">
              Loading authorized customer context...
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D8DEE8] pb-3">
                <div>
                  <p className="flex items-center gap-1.5 text-sm font-bold text-[#0B1733]">
                    <UserCheck className="h-4 w-4 text-[#14B8A6]" />
                    {detail.customer.full_name}
                  </p>
                  <p className="text-xs text-[#64748B]">{detail.customer.email}</p>
                </div>
                <div className="flex gap-1.5 text-[10px]">
                  <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-semibold text-[#0B1733]">
                    Prior Tickets: {detail.memory_context.prior_ticket_count}
                  </span>
                  {detail.memory_context.retention_opt_out && (
                    <span className="rounded bg-amber-100 px-2 py-0.5 font-bold text-amber-800">
                      Privacy Opt-Out Active
                    </span>
                  )}
                </div>
              </div>

              {detail.memory_context.recent_tickets.length > 0 && (
                <div>
                  <p className="text-[11px] font-bold uppercase text-[#64748B]">
                    Recent Support Tickets ({detail.memory_context.recent_tickets.length})
                  </p>
                  <div className="mt-1.5 space-y-1.5 text-xs">
                    {detail.memory_context.recent_tickets.map((rt) => (
                      <div
                        key={rt.ticket_number}
                        className="flex items-center justify-between rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5"
                      >
                        <div>
                          <span className="font-mono font-bold text-[#0B1733]">{rt.ticket_number}</span>{" "}
                          <span className="text-[#475569]">&middot; {rt.subject}</span>
                        </div>
                        <AdminBadge value={rt.status} />
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {detail.memory_context.previous_resolutions.length > 0 && (
                <div>
                  <p className="text-[11px] font-bold uppercase text-[#64748B]">
                    Prior Simulated Refunds
                  </p>
                  <div className="mt-1.5 space-y-1 text-xs">
                    {detail.memory_context.previous_resolutions.map((ref) => (
                      <div
                        key={ref.refund_ref}
                        className="flex items-center justify-between rounded-lg bg-[#F3F6FA] px-3 py-1.5"
                      >
                        <span className="font-mono font-semibold text-[#0B1733]">
                          {ref.refund_ref} ({ref.refund_type})
                        </span>
                        <span className="font-semibold text-[#0F766E]">
                          {formatINR(ref.amount)} &middot; {ref.status} &middot; {formatDate(ref.created_at).split(",")[0]}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <form
                onSubmit={(e) => void handleSaveCustomerMemory(e)}
                className="space-y-2 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3 text-xs"
              >
                <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase text-[#0B1733]">
                  <Activity className="h-3.5 w-3.5 text-[#14B8A6]" />
                  Preferences &amp; Memory Corrections
                </p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <select
                    value={commPref}
                    onChange={(e) => setCommPref(e.target.value)}
                    className="rounded-lg border border-[#D8DEE8] bg-white px-2.5 py-1.5 text-xs"
                  >
                    <option value="standard_concise">Standard Concise</option>
                    <option value="detailed_updates">Detailed Step-by-Step</option>
                    <option value="priority_callback">Priority Follow-Up</option>
                  </select>
                  <input
                    type="text"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Admin verified customer context note..."
                    className="rounded-lg border border-[#D8DEE8] bg-white px-2.5 py-1.5 text-xs"
                  />
                </div>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-[#0B1733] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
                >
                  {saving ? "Saving..." : "Save Customer Context"}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
