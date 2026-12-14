import React from "react";

const STATUS_CLASSES: Record<string, string> = {
  resolved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  verified: "bg-emerald-50 text-emerald-700 border-emerald-200",
  VERIFIED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  root_cause_verified: "bg-emerald-50 text-emerald-700 border-emerald-200",
  completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
  approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  confirmed: "bg-emerald-50 text-emerald-700 border-emerald-200",

  pending_approval: "bg-amber-50 text-amber-800 border-amber-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  in_progress: "bg-sky-50 text-sky-700 border-sky-200",
  investigating: "bg-sky-50 text-sky-700 border-sky-200",
  monitoring: "bg-sky-50 text-sky-700 border-sky-200",
  acknowledged: "bg-sky-50 text-sky-700 border-sky-200",
  mitigated: "bg-teal-50 text-teal-700 border-teal-200",

  escalated: "bg-rose-50 text-rose-700 border-rose-200",
  critical: "bg-rose-50 text-rose-700 border-rose-200",
  high: "bg-orange-50 text-orange-700 border-orange-200",
  rejected: "bg-rose-50 text-rose-700 border-rose-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
  FAILED: "bg-rose-50 text-rose-700 border-rose-200",
  open: "bg-amber-50 text-amber-800 border-amber-200",

  no_common_cause: "bg-slate-100 text-slate-700 border-slate-300",
  INCONCLUSIVE: "bg-slate-100 text-slate-700 border-slate-300",
  dismissed: "bg-slate-100 text-slate-600 border-slate-300",
  closed: "bg-slate-100 text-slate-600 border-slate-300",
};

const AGENT_COLORS: Record<string, string> = {
  orchestrator: "bg-[#0B1733] text-white",
  understand_agent: "bg-indigo-100 text-indigo-800",
  classification_agent: "bg-violet-100 text-violet-800",
  retrieve_agent: "bg-cyan-100 text-cyan-800",
  investigation_agent: "bg-blue-100 text-blue-800",
  resolution_agent: "bg-emerald-100 text-emerald-800",
  validation_agent: "bg-teal-100 text-teal-800",
  clustering_engine: "bg-fuchsia-100 text-fuchsia-800",
  silent_detector: "bg-rose-100 text-rose-800",
};

export function AdminBadge({
  value,
  label,
}: {
  value: string;
  label?: string;
}) {
  const cls =
    STATUS_CLASSES[value] || "bg-slate-100 text-slate-700 border-slate-200";
  const text = label || value.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold capitalize ${cls}`}
    >
      {text}
    </span>
  );
}

export function AgentNameBadge({ agentName }: { agentName: string }) {
  const cls = AGENT_COLORS[agentName] || "bg-slate-100 text-slate-800";
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${cls}`}
    >
      {agentName}
    </span>
  );
}
