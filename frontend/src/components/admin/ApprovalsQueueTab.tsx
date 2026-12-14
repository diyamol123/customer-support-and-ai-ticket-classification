"use client";

import React, { useMemo, useState } from "react";
import { CheckCircle2, PackageCheck, ShieldAlert, XCircle } from "lucide-react";
import {
  decideAdminApproval,
  recoverAdminApprovalOrder,
} from "@/lib/adminApi";
import { formatDate, formatINR } from "@/lib/api";
import type { HumanApprovalRequest } from "@/lib/types";
import { AdminBadge } from "./AdminBadges";

interface Props {
  token: string;
  approvals: HumanApprovalRequest[];
  onRefreshAll: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

export function ApprovalsQueueTab({
  token,
  approvals,
  onRefreshAll,
  onNotify,
  onAuthError,
}: Props) {
  const [filter, setFilter] = useState<"all" | "pending" | "approved" | "rejected">(
    "all"
  );
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const visibleApprovals = useMemo(() => {
    if (filter === "all") return approvals;
    return approvals.filter((a) => a.status === filter);
  }, [approvals, filter]);

  const pendingCount = approvals.filter((a) => a.status === "pending").length;

  async function handleDecision(
    approvalId: string,
    decision: "approved" | "rejected"
  ) {
    setBusyId(approvalId);
    try {
      const notes = notesById[approvalId] || "";
      const res = await decideAdminApproval(token, approvalId, decision, notes);
      onNotify(
        decision === "approved"
          ? `Approved refund ${res.refund?.refund_ref || ""} — Validation outcome: ${
              res.validation_outcome || "VERIFIED"
            }`
          : `Rejected approval request — ticket ${res.ticket.ticket_number} closed.`
      );
      await onRefreshAll();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to submit approval decision",
        true
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleRecoverOrder(approvalId: string) {
    setBusyId(approvalId);
    try {
      const notes = notesById[approvalId] || "";
      const res = await recoverAdminApprovalOrder(token, approvalId, notes);
      onNotify(
        `Save-Sale Order Recovered: ${res.order.order_number} (Tracking ${res.delivery.tracking_number}) — Revenue saved ${formatINR(res.revenue_saved_inr)} (${res.validation_outcome || "VERIFIED"})`
      );
      await onRefreshAll();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to recover missing order",
        true
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            Human Approval Queue ({pendingCount} pending)
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Policy rule: refunds &ge; &#8377;500 or uncertain/conflicting claims require human admin approval before execution.
          </p>
        </div>

        <div className="flex items-center gap-1.5 rounded-lg bg-[#F3F6FA] p-1 text-xs font-semibold">
          {(["all", "pending", "approved", "rejected"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-md px-3 py-1.5 capitalize transition-colors ${
                filter === tab
                  ? "bg-white text-[#0B1733] shadow-sm"
                  : "text-[#64748B] hover:text-[#0B1733]"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      </div>

      {visibleApprovals.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[#D8DEE8] bg-white p-10 text-center text-sm text-[#64748B]">
          No human approval requests match the selected filter.
        </div>
      ) : (
        <div className="grid gap-4">
          {visibleApprovals.map((req) => {
            const isPending = req.status === "pending";
            const isBusy = busyId === req.id;
            return (
              <div
                key={req.id}
                className="rounded-2xl border border-[#D8DEE8] bg-white p-5 shadow-sm"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-lg font-bold text-[#0B1733]">
                        {formatINR(Number(req.requested_amount || 0))}
                      </span>
                      <AdminBadge value={req.status} />
                      {req.status === "approved" &&
                        typeof req.admin_notes === "string" &&
                        /save sale|recovered missing order|superseded/i.test(req.admin_notes) && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2.5 py-0.5 text-[11px] font-bold text-indigo-800">
                            <PackageCheck className="h-3 w-3" />
                            Order Recovered (Sale Saved)
                          </span>
                        )}
                      {req.policy_references?.map((pol) => (
                        <span
                          key={pol}
                          className="rounded-md bg-[#0B1733]/5 px-2 py-0.5 font-mono text-[11px] font-semibold text-[#0B1733]"
                        >
                          {pol}
                        </span>
                      ))}
                    </div>
                    <p className="mt-1 text-sm font-semibold text-[#0B1733]">
                      {req.reason}
                    </p>
                    <p className="mt-1 text-xs text-[#64748B]">
                      AI Recommendation: {req.ai_recommendation}
                    </p>
                  </div>
                  <div className="text-right text-[11px] text-[#64748B]">
                    <p>Created: {formatDate(req.created_at)}</p>
                    {req.reviewed_at && <p>Reviewed: {formatDate(req.reviewed_at)}</p>}
                  </div>
                </div>

                {req.evidence_snapshot &&
                  Object.keys(req.evidence_snapshot).length > 0 && (
                    <div className="mt-3 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3">
                      <p className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                        Backend Evidence Snapshot
                      </p>
                      <div className="mt-1.5 flex flex-wrap gap-3 text-xs text-[#0B1733]">
                        {Object.entries(req.evidence_snapshot).map(([k, v]) => (
                          <span key={k} className="rounded bg-white px-2 py-0.5">
                            <span className="font-semibold">{k}:</span>{" "}
                            {typeof v === "object" ? JSON.stringify(v) : String(v)}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                {isPending ? (
                  <div className="mt-4 flex flex-col gap-3 border-t border-[#D8DEE8] pt-4 sm:flex-row sm:items-center">
                    <input
                      type="text"
                      value={notesById[req.id] || ""}
                      onChange={(e) =>
                        setNotesById((prev) => ({ ...prev, [req.id]: e.target.value }))
                      }
                      placeholder="Optional internal audit note (e.g. Verified orphan capture in DB)..."
                      className="flex-1 rounded-lg border border-[#D8DEE8] px-3 py-2 text-xs focus:border-[#14B8A6] focus:outline-none"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      {req.evidence_snapshot?.confirmed_issue ===
                        "payment_captured_order_missing" && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleRecoverOrder(req.id)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#16284F] disabled:opacity-50"
                          title="Fulfill the missing order & generate tracking instead of refunding"
                        >
                          <PackageCheck className="h-4 w-4 text-[#14B8A6]" />
                          {isBusy ? "Processing..." : "Recover Missing Order (Save Sale)"}
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleDecision(req.id, "approved")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#14B8A6] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        {isBusy ? "Processing..." : "Approve Simulated Refund"}
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleDecision(req.id, "rejected")}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 transition-colors hover:bg-rose-100 disabled:opacity-50"
                      >
                        <XCircle className="h-4 w-4" />
                        Reject
                      </button>
                    </div>
                  </div>
                ) : (
                  req.admin_notes && (
                    <p className="mt-3 border-t border-[#D8DEE8] pt-3 text-xs text-[#64748B]">
                      <span className="font-semibold text-[#0B1733]">Admin Notes:</span>{" "}
                      {req.admin_notes}
                    </p>
                  )
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
