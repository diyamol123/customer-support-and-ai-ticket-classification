"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  PackageCheck,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
} from "lucide-react";
import {
  fetchReconciliationCases,
  fetchReconciliationDetail,
  runReconciliationScan,
  triggerPaymentOrderRecovery,
  triggerReconciliationRefundFallback,
} from "@/lib/adminApi";
import { formatDate, formatINR } from "@/lib/api";
import type {
  ReconciliationCase,
  ReconciliationDetailResponse,
  ReconciliationListResponse,
} from "@/lib/types";
import { AdminBadge } from "./AdminBadges";

interface Props {
  token: string;
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

const STATUS_BADGE_MAP: Record<string, string> = {
  payment_verified: "resolved",
  order_recovered: "resolved",
  recovery_pending: "warning",
  recovery_in_progress: "in_progress",
  order_missing: "high",
  recovery_failed: "critical",
  refund_pending: "pending_approval",
  human_review_required: "escalated",
};

const PAGE_SIZE = 10;

export function PaymentReconciliationTab({
  token,
  onRefreshAll,
  onNotify,
  onAuthError,
}: Props) {
  const [data, setData] = useState<ReconciliationListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  const [selectedPayId, setSelectedPayId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReconciliationDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [acting, setActing] = useState(false);
  const [fallbackReason, setFallbackReason] = useState("");

  const loadCases = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchReconciliationCases(token, statusFilter);
      setData(res);
      setPage(1);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to load reconciliation cases",
        true
      );
    } finally {
      setLoading(false);
    }
  }, [token, statusFilter, onAuthError, onNotify]);

  useEffect(() => {
    void loadCases();
  }, [loadCases]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = data?.cases || [];
    if (!q) return list;
    return list.filter(
      (c) =>
        c.payment_ref.toLowerCase().includes(q) ||
        c.checkout_ref.toLowerCase().includes(q) ||
        (c.order_number || "").toLowerCase().includes(q) ||
        (c.customer_name || "").toLowerCase().includes(q) ||
        c.failure_mode.toLowerCase().includes(q)
    );
  }, [data, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pagedCases = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const activeCase: ReconciliationCase | null =
    filtered.find((c) => c.payment_id === selectedPayId) || pagedCases[0] || null;

  useEffect(() => {
    if (!activeCase) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchReconciliationDetail(token, activeCase.payment_id)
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
  }, [activeCase?.payment_id, token, onAuthError]);

  async function handleRunScan() {
    setScanning(true);
    try {
      const res = await runReconciliationScan(token);
      setData(res);
      onNotify(
        `Reconciliation scan finished: ${res.summary.unmatched_succeeded_payments} unmatched captured payment(s) analyzed.`
      );
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Reconciliation scan failed", true);
    } finally {
      setScanning(false);
    }
  }

  async function handleRecoverOrder(paymentId: string) {
    setActing(true);
    try {
      const res = await triggerPaymentOrderRecovery(token, paymentId);
      if (res.ok) {
        onNotify(
          res.idempotent_hit
            ? `Idempotent recovery confirmed existing order ${res.order?.order_number || ""}.`
            : `Order ${res.order?.order_number || ""} recovered and verified cleanly.`
        );
      } else {
        onNotify(res.reason || `Recovery stopped (${res.reconciliation_status}).`, true);
      }
      await Promise.all([loadCases(), onRefreshAll()]);
      const d = await fetchReconciliationDetail(token, paymentId);
      setDetail(d);
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Order recovery failed", true);
    } finally {
      setActing(false);
    }
  }

  async function handleRefundFallback(paymentId: string) {
    setActing(true);
    try {
      const res = await triggerReconciliationRefundFallback(token, paymentId, fallbackReason);
      if (res.ok) {
        onNotify(
          `Refund fallback recorded (${res.refund?.refund_ref || ""}: ${res.refund?.status || res.reconciliation_status}).`
        );
        setFallbackReason("");
      } else {
        onNotify(res.reason || "Refund fallback blocked.", true);
      }
      await Promise.all([loadCases(), onRefreshAll()]);
      const d = await fetchReconciliationDetail(token, paymentId);
      setDetail(d);
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Refund fallback failed", true);
    } finally {
      setActing(false);
    }
  }

  const summary = data?.summary;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <PackageCheck className="h-4 w-4 text-[#14B8A6]" />
            Payment-to-Order Reconciliation &amp; Safe Recovery Engine
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Detects captured payments missing orders, strictly separates pending/failed payments, runs idempotent snapshot recovery, or invokes threshold-safe refund fallback.
          </p>
        </div>
        <button
          type="button"
          disabled={scanning || loading}
          onClick={() => void handleRunScan()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 text-[#14B8A6] ${scanning ? "animate-spin" : ""}`} />
          {scanning ? "Scanning Payments & Orders..." : "Run Reconciliation Scan"}
        </button>
      </div>

      {/* Live DB Reconciliation Metrics */}
      {summary && (
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Unmatched Succeeded</p>
            <p className="mt-1 text-xl font-bold text-rose-700">{summary.unmatched_succeeded_payments}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Orders Recovered</p>
            <p className="mt-1 text-xl font-bold text-[#0F766E]">{summary.orders_recovered}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Recovery Failures</p>
            <p className="mt-1 text-xl font-bold text-amber-700">{summary.recovery_failures}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Pending Cases</p>
            <p className="mt-1 text-xl font-bold text-[#0B1733]">{summary.pending_reconciliation}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Refund Fallbacks</p>
            <p className="mt-1 text-xl font-bold text-indigo-700">{summary.refund_fallback_cases}</p>
          </div>
          <div className="rounded-xl border border-[#D8DEE8] bg-white p-3">
            <p className="text-[11px] font-semibold text-[#64748B]">Human Review</p>
            <p className="mt-1 text-xl font-bold text-amber-800">{summary.human_review_required}</p>
          </div>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Case Queue */}
        <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-6">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B]" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search payment ref, checkout ref, customer..."
                className="w-full rounded-lg border border-[#D8DEE8] py-1.5 pl-8 pr-3 text-xs focus:border-[#14B8A6] focus:outline-none"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1.5 text-xs text-[#0B1733]"
            >
              <option value="all">All Statuses</option>
              <option value="recovery_pending">Recovery Pending</option>
              <option value="order_missing">Order Missing</option>
              <option value="order_recovered">Order Recovered</option>
              <option value="recovery_failed">Recovery Failed</option>
              <option value="refund_pending">Refund Pending</option>
              <option value="human_review_required">Human Review Required</option>
              <option value="payment_verified">Payment Verified</option>
            </select>
          </div>

          {loading ? (
            <p className="py-10 text-center text-xs text-[#64748B]">Loading reconciliation ledger...</p>
          ) : pagedCases.length === 0 ? (
            <p className="py-10 text-center text-xs text-[#64748B]">No reconciliation records match the current filter.</p>
          ) : (
            <div className="space-y-2">
              {pagedCases.map((c) => {
                const selected = activeCase?.payment_id === c.payment_id;
                return (
                  <button
                    key={c.payment_id}
                    type="button"
                    onClick={() => setSelectedPayId(c.payment_id)}
                    className={`w-full rounded-xl border p-3 text-left text-xs transition-colors ${
                      selected
                        ? "border-[#14B8A6] bg-[#14B8A6]/5"
                        : "border-[#D8DEE8] hover:bg-[#F3F6FA]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-bold text-[#0B1733]">
                        {c.payment_ref} &middot; {formatINR(c.amount)}
                      </span>
                      <AdminBadge value={STATUS_BADGE_MAP[c.reconciliation_status] || c.reconciliation_status} />
                    </div>
                    <p className="mt-1 text-[11px] font-medium text-[#0B1733]">
                      {c.reconciliation_status.replace(/_/g, " ")} &middot;{" "}
                      <span className="text-[#64748B]">{c.failure_mode.replace(/_/g, " ")}</span>
                    </p>
                    <p className="mt-0.5 truncate text-[11px] text-[#64748B]">
                      {c.customer_name || c.customer_id} &middot; Checkout: {c.checkout_ref}
                      {c.order_number ? ` · Order: ${c.order_number}` : ""}
                    </p>
                  </button>
                );
              })}
            </div>
          )}

          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-2 text-xs text-[#64748B]">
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

        {/* Case Detail Investigation Panel */}
        <div className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-6">
          {!activeCase ? (
            <div className="flex h-64 items-center justify-center text-xs text-[#64748B]">
              Select a payment reconciliation case to inspect verification details.
            </div>
          ) : loadingDetail || !detail ? (
            <p className="py-10 text-center text-xs text-[#64748B]">Loading verification records...</p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#D8DEE8] pb-3">
                <div>
                  <p className="font-mono text-sm font-bold text-[#0B1733]">{detail.case.case_code}</p>
                  <p className="text-xs text-[#64748B]">
                    Payment {detail.case.payment_ref} ({detail.case.payment_status}) &middot;{" "}
                    {formatINR(detail.case.amount)} &middot; Checkout {detail.case.checkout_ref}
                  </p>
                </div>
                <AdminBadge value={STATUS_BADGE_MAP[detail.case.reconciliation_status] || detail.case.reconciliation_status} />
              </div>

              <div className="rounded-xl bg-[#F3F6FA] p-3 text-xs space-y-1">
                <p>
                  <span className="font-bold text-[#0B1733]">Failure Condition:</span>{" "}
                  {detail.case.failure_mode.replace(/_/g, " ")}
                </p>
                <p>
                  <span className="font-bold text-[#0B1733]">Verification Notes:</span>{" "}
                  {detail.case.verification_notes}
                </p>
                {detail.case.order_number && (
                  <p className="text-[#0F766E] font-semibold">
                    <CheckCircle2 className="mr-1 inline h-3.5 w-3.5" />
                    Linked Order: {detail.case.order_number}
                  </p>
                )}
                {detail.case.refund_ref && (
                  <p className="text-indigo-700 font-semibold">
                    <RotateCcw className="mr-1 inline h-3.5 w-3.5" />
                    Refund Record: {detail.case.refund_ref} ({detail.case.refund_status})
                  </p>
                )}
              </div>

              {Object.keys(detail.case.checkout_snapshot || {}).length > 0 && (
                <div className="rounded-xl border border-[#D8DEE8] p-3 text-xs">
                  <p className="text-[11px] font-bold uppercase text-[#64748B]">
                    Verified Checkout Snapshot
                  </p>
                  <pre className="mt-1.5 max-h-36 overflow-auto rounded bg-[#F3F6FA] p-2 text-[10px] text-[#0B1733]">
                    {JSON.stringify(detail.case.checkout_snapshot, null, 2)}
                  </pre>
                </div>
              )}

              {/* Actions */}
              {!detail.case.order_id && detail.case.payment_status === "succeeded" && (
                <div className="space-y-2.5 rounded-xl border border-[#14B8A6]/40 bg-[#14B8A6]/5 p-3">
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => void handleRecoverOrder(detail.case.payment_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#0D9488] disabled:opacity-50"
                    >
                      <PackageCheck className="h-3.5 w-3.5" />
                      Recover Order (Idempotent)
                    </button>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <input
                      type="text"
                      value={fallbackReason}
                      onChange={(e) => setFallbackReason(e.target.value)}
                      placeholder="Optional refund fallback reason..."
                      className="flex-1 rounded-lg border border-[#D8DEE8] bg-white px-2.5 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => void handleRefundFallback(detail.case.payment_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                    >
                      <ShieldAlert className="h-3.5 w-3.5" />
                      Trigger Refund Fallback
                    </button>
                  </div>
                </div>
              )}

              {detail.case.payment_status !== "succeeded" && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                  <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
                  Payment status is <strong>{detail.case.payment_status}</strong> — Zendora strictly blocks order recovery or refunds until payment capture succeeds.
                </div>
              )}

              {detail.recovery_attempts.length > 0 && (
                <div>
                  <p className="text-[11px] font-bold uppercase text-[#64748B]">
                    Idempotent Recovery Audit Trail ({detail.recovery_attempts.length})
                  </p>
                  <div className="mt-1.5 max-h-40 space-y-1.5 overflow-y-auto text-[11px]">
                    {detail.recovery_attempts.map((a) => (
                      <div key={a.id} className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2">
                        <div className="flex items-center justify-between font-semibold text-[#0B1733]">
                          <span>
                            Attempt #{a.attempt_number} &middot; {a.outcome}
                          </span>
                          <span className="text-[10px] text-[#64748B]">{formatDate(a.created_at)}</span>
                        </div>
                        <p className="mt-0.5 text-[#64748B]">
                          By {a.initiated_by} — {a.reason}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
