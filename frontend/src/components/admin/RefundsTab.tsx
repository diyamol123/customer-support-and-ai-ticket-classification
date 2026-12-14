"use client";

import React from "react";
import { Banknote } from "lucide-react";
import { formatDate, formatINR } from "@/lib/api";
import type { Refund } from "@/lib/types";
import { AdminBadge } from "./AdminBadges";

export function RefundsTab({ refunds }: { refunds: Refund[] }) {
  const autoCount = refunds.filter((r) => r.refund_type === "automatic_ai").length;
  const humanCount = refunds.filter((r) => r.refund_type === "human_approved").length;
  const completedVolume = refunds
    .filter((r) => r.status === "completed")
    .reduce((acc, r) => acc + Number(r.amount || 0), 0);

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <p className="text-xs text-[#64748B]">Total Refunds Logged</p>
          <p className="mt-1 text-2xl font-bold text-[#0B1733]">{refunds.length}</p>
        </div>
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <p className="text-xs text-[#64748B]">Automatic AI (&lt; &#8377;500)</p>
          <p className="mt-1 text-2xl font-bold text-[#0F766E]">{autoCount}</p>
        </div>
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <p className="text-xs text-[#64748B]">Human Approved (&ge; &#8377;500)</p>
          <p className="mt-1 text-2xl font-bold text-[#0B1733]">{humanCount}</p>
        </div>
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <p className="text-xs text-[#64748B]">Completed Simulated Total</p>
          <p className="mt-1 text-2xl font-bold text-[#0B1733]">
            {formatINR(completedVolume)}
          </p>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-[#D8DEE8] bg-white shadow-sm">
        <div className="flex items-center justify-between border-b border-[#D8DEE8] px-5 py-3.5">
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <Banknote className="h-4 w-4 text-[#14B8A6]" />
            Simulated Refund Execution &amp; Validation Ledger
          </h2>
          <span className="text-[11px] text-[#64748B]">
            Mock/Simulated mode only
          </span>
        </div>

        {refunds.length === 0 ? (
          <p className="p-8 text-center text-xs text-[#64748B]">
            No refunds recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[#D8DEE8] text-xs">
              <thead className="bg-[#F3F6FA] text-left text-[11px] font-semibold text-[#64748B]">
                <tr>
                  <th className="px-4 py-3">Refund Ref</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Refund Status</th>
                  <th className="px-4 py-3">Validation Agent</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D8DEE8]">
                {refunds.map((r) => (
                  <tr key={r.id} className="hover:bg-[#F3F6FA]/70">
                    <td className="px-4 py-3 font-mono font-bold text-[#0B1733]">
                      {r.refund_ref}
                    </td>
                    <td className="px-4 py-3 font-bold text-[#0B1733]">
                      {formatINR(Number(r.amount))}
                    </td>
                    <td className="px-4 py-3 text-[#0B1733]">
                      {r.refund_type.replace(/_/g, " ")}
                    </td>
                    <td className="px-4 py-3">
                      <AdminBadge value={r.status} />
                    </td>
                    <td className="px-4 py-3">
                      <AdminBadge value={r.validation_status} />
                    </td>
                    <td className="max-w-xs truncate px-4 py-3 text-[#64748B]">
                      {r.reason}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-[#64748B]">
                      {formatDate(r.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
