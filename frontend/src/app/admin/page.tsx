"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  Banknote,
  BookOpen,
  Clock,
  FlaskConical,
  History,
  Layers,
  LogOut,
  Radar,
  Radio,
  ReceiptText,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import {
  AdminApiError,
  clearStoredAdminAuth,
  fetchAdminApprovals,
  fetchAdminClusters,
  fetchAdminIncidents,
  fetchAdminOverview,
  fetchAdminRefunds,
  fetchAdminTickets,
  fetchPolicySimulation,
  getStoredAdminAuth,
} from "@/lib/adminApi";
import type {
  AdminTicket,
  AdminUser,
  ClusterMapPoint,
  GuardrailScorecard,
  HumanApprovalRequest,
  Incident,
  PolicySimulationResponse,
  Refund,
  SemanticCluster,
} from "@/lib/types";
import { ApprovalsQueueTab } from "@/components/admin/ApprovalsQueueTab";
import { ClustersTab } from "@/components/admin/ClustersTab";
import {
  FraudMonitoringPanel,
  SlaMonitoringPanel,
} from "@/components/admin/CrossSignalAndSlaPanels";
import { EvalLabTab } from "@/components/admin/EvalLabTab";
import { IncidentsTab } from "@/components/admin/IncidentsTab";
import { KnowledgeAssistantTab } from "@/components/admin/KnowledgeAssistantTab";
import { PaymentReconciliationTab } from "@/components/admin/PaymentReconciliationTab";
import {
  CustomerHistoryTab,
  PredictiveIntelligenceTab,
} from "@/components/admin/PredictiveAndCustomerTabs";
import { RefundsTab } from "@/components/admin/RefundsTab";
import { TicketsMonitorTab } from "@/components/admin/TicketsMonitorTab";

type AdminTab =
  | "tickets"
  | "predictions"
  | "customer_history"
  | "reconciliation"
  | "approvals"
  | "clusters"
  | "incidents"
  | "sla"
  | "fraud"
  | "knowledge"
  | "refunds"
  | "eval_lab";

export default function AdminDashboardPage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [adminUser, setAdminUser] = useState<AdminUser | null>(null);
  const [hydrated, setHydrated] = useState(false);

  const [activeTab, setActiveTab] = useState<AdminTab>("tickets");
  const [linkedIncidentId, setLinkedIncidentId] = useState<string | null>(null);
  const [linkedTicketId, setLinkedTicketId] = useState<string | null>(null);

  const [tickets, setTickets] = useState<AdminTicket[]>([]);
  const [approvals, setApprovals] = useState<HumanApprovalRequest[]>([]);
  const [clusters, setClusters] = useState<SemanticCluster[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [refunds, setRefunds] = useState<Refund[]>([]);
  const [scorecard, setScorecard] = useState<GuardrailScorecard | null>(null);
  const [clusterMapPoints, setClusterMapPoints] = useState<ClusterMapPoint[]>([]);
  const [simThreshold, setSimThreshold] = useState<number>(500);
  const [policySim, setPolicySim] = useState<PolicySimulationResponse | null>(null);
  const [simOpen, setSimOpen] = useState<boolean>(false);
  const [autoSync, setAutoSync] = useState(true);
  const [loadingData, setLoadingData] = useState(false);

  const [banner, setBanner] = useState<{ msg: string; isError: boolean } | null>(
    null
  );

  const notify = useCallback((msg: string, isError = false) => {
    setBanner({ msg, isError });
  }, []);

  const handleAuthError = useCallback(
    (err: unknown) => {
      if (err instanceof AdminApiError && (err.status === 401 || err.status === 403)) {
        clearStoredAdminAuth();
        router.replace("/admin/login");
      }
    },
    [router]
  );

  const loadAll = useCallback(
    async (activeToken: string, silent = false) => {
      if (!silent) setLoadingData(true);
      try {
        const [tList, aList, cList, iList, rList, overview] = await Promise.all([
          fetchAdminTickets(activeToken),
          fetchAdminApprovals(activeToken),
          fetchAdminClusters(activeToken),
          fetchAdminIncidents(activeToken),
          fetchAdminRefunds(activeToken),
          fetchAdminOverview(activeToken),
        ]);
        setTickets(tList);
        setApprovals(aList);
        setClusters(cList);
        setIncidents(iList);
        setRefunds(rList);
        setScorecard(overview.guardrail_scorecard);
        setClusterMapPoints(overview.cluster_map_points);
      } catch (err) {
        handleAuthError(err);
        if (!silent) {
          notify(
            err instanceof Error ? err.message : "Failed to load admin console data.",
            true
          );
        }
      } finally {
        if (!silent) setLoadingData(false);
      }
    },
    [handleAuthError, notify]
  );

  useEffect(() => {
    const stored = getStoredAdminAuth();
    if (!stored) {
      setHydrated(true);
      router.replace("/admin/login");
      return;
    }
    setToken(stored.token);
    setAdminUser(stored.user);
    setHydrated(true);
    void loadAll(stored.token);
  }, [loadAll, router]);

  useEffect(() => {
    if (!token || !autoSync) return;
    const timer = window.setInterval(() => {
      void loadAll(token, true);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [token, autoSync, loadAll]);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const t = window.setTimeout(() => {
      fetchPolicySimulation(token, simThreshold)
        .then((res) => {
          if (!cancelled) setPolicySim(res);
        })
        .catch(() => {
          // Silently ignore background simulation refresh errors
        });
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [token, simThreshold, refunds.length, approvals.length]);

  function handleAdminLogout() {
    clearStoredAdminAuth();
    router.replace("/admin/login");
  }

  function handleOpenIncident(incidentId: string) {
    setLinkedIncidentId(incidentId);
    setActiveTab("incidents");
  }

  function handleOpenTicket(ticketId: string) {
    setLinkedTicketId(ticketId);
    setActiveTab("tickets");
  }

  if (!hydrated || !token || !adminUser) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-16 text-center text-sm text-[#64748B] sm:px-6">
        Verifying internal operations session...
      </div>
    );
  }

  const pendingApprovals = approvals.filter((a) => a.status === "pending").length;
  const verifiedClusters = clusters.filter(
    (c) => c.investigation_status === "root_cause_verified"
  ).length;
  const openIncidents = incidents.filter(
    (i) => !["resolved", "closed", "dismissed"].includes(i.status)
  ).length;

  const tabs: {
    id: AdminTab;
    label: string;
    icon: React.ReactNode;
    badge?: number;
  }[] = [
    {
      id: "tickets",
      label: "Tickets & Copilot",
      icon: <Activity className="h-4 w-4" />,
      badge: tickets.length,
    },
    {
      id: "predictions",
      label: "Predictive Intelligence",
      icon: <Sparkles className="h-4 w-4" />,
    },
    {
      id: "customer_history",
      label: "Customer History",
      icon: <History className="h-4 w-4" />,
    },
    {
      id: "reconciliation",
      label: "Payment Reconciliation",
      icon: <ReceiptText className="h-4 w-4" />,
    },
    {
      id: "approvals",
      label: "Human Approvals",
      icon: <ShieldAlert className="h-4 w-4" />,
      badge: pendingApprovals,
    },
    {
      id: "clusters",
      label: "Clusters",
      icon: <Layers className="h-4 w-4" />,
      badge: clusters.length,
    },
    {
      id: "incidents",
      label: "Incident Intelligence",
      icon: <Radar className="h-4 w-4" />,
      badge: openIncidents,
    },
    {
      id: "sla",
      label: "SLA Monitoring",
      icon: <Clock className="h-4 w-4" />,
    },
    {
      id: "fraud",
      label: "Fraud & Abuse",
      icon: <ShieldCheck className="h-4 w-4" />,
    },
    {
      id: "knowledge",
      label: "Knowledge Assistant",
      icon: <BookOpen className="h-4 w-4" />,
    },
    {
      id: "refunds",
      label: "Refund Monitor",
      icon: <Banknote className="h-4 w-4" />,
      badge: refunds.length,
    },
    {
      id: "eval_lab",
      label: "AI Eval Lab",
      icon: <FlaskConical className="h-4 w-4" />,
    },
  ];

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6">
      {/* Admin Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-[#0B1733] p-6 text-white shadow-sm">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-[#5EEAD4]">
            <ShieldCheck className="h-4 w-4" />
            Protected Staff Portal
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight">
            Zendora AI Operations &amp; Support Control Center
          </h1>
          <p className="mt-1 text-xs text-slate-300">
            Signed in as <span className="font-semibold text-white">{adminUser.full_name}</span> ({adminUser.email} &middot; {adminUser.role})
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => setAutoSync((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors ${
              autoSync
                ? "border-[#14B8A6] bg-[#14B8A6]/20 text-[#5EEAD4]"
                : "border-white/20 bg-white/5 text-slate-300"
            }`}
            title="Automatically sync new complaints, incidents, and approvals every 5 seconds"
          >
            <Radio className={`h-3.5 w-3.5 ${autoSync ? "animate-pulse" : ""}`} />
            Live Sync: {autoSync ? "ON (5s)" : "OFF"}
          </button>
          <button
            type="button"
            disabled={loadingData}
            onClick={() => void loadAll(token)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/20 bg-white/10 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-white/15 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loadingData ? "animate-spin" : ""}`} />
            {loadingData ? "Refreshing..." : "Refresh All"}
          </button>
          <button
            type="button"
            onClick={handleAdminLogout}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/20 px-3.5 py-2 text-xs font-semibold text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`flex items-center justify-between rounded-xl border px-4 py-3 text-xs font-medium ${
            banner.isError
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : "border-emerald-200 bg-emerald-50 text-emerald-900"
          }`}
        >
          <span>{banner.msg}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="ml-4 font-bold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* KPI Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <button
          type="button"
          onClick={() => setActiveTab("tickets")}
          className="rounded-2xl border border-[#D8DEE8] bg-white p-4 text-left shadow-sm transition-colors hover:border-[#14B8A6]"
        >
          <p className="text-xs font-medium text-[#64748B]">Support Tickets</p>
          <p className="mt-1 text-2xl font-bold text-[#0B1733]">{tickets.length}</p>
          <p className="mt-0.5 text-[11px] text-[#64748B]">
            Click to inspect AI traces
          </p>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("approvals")}
          className="rounded-2xl border border-[#D8DEE8] bg-white p-4 text-left shadow-sm transition-colors hover:border-[#14B8A6]"
        >
          <p className="text-xs font-medium text-[#64748B]">Pending Approvals</p>
          <p className="mt-1 text-2xl font-bold text-amber-700">{pendingApprovals}</p>
          <p className="mt-0.5 text-[11px] text-[#64748B]">
            Refunds &ge; &#8377;500 / uncertain
          </p>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("clusters")}
          className="rounded-2xl border border-[#D8DEE8] bg-white p-4 text-left shadow-sm transition-colors hover:border-[#14B8A6]"
        >
          <p className="text-xs font-medium text-[#64748B]">Semantic Clusters</p>
          <p className="mt-1 text-2xl font-bold text-[#0B1733]">{clusters.length}</p>
          <p className="mt-0.5 text-[11px] text-emerald-700">
            {verifiedClusters} root-cause verified
          </p>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("incidents")}
          className="rounded-2xl border border-[#D8DEE8] bg-white p-4 text-left shadow-sm transition-colors hover:border-[#14B8A6]"
        >
          <p className="text-xs font-medium text-[#64748B]">Active Incidents</p>
          <p className="mt-1 text-2xl font-bold text-rose-700">{openIncidents}</p>
          <p className="mt-0.5 text-[11px] text-[#64748B]">
            {incidents.length} total detected
          </p>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("refunds")}
          className="rounded-2xl border border-[#D8DEE8] bg-white p-4 text-left shadow-sm transition-colors hover:border-[#14B8A6]"
        >
          <p className="text-xs font-medium text-[#64748B]">Simulated Refunds</p>
          <p className="mt-1 text-2xl font-bold text-[#0F766E]">{refunds.length}</p>
          <p className="mt-0.5 text-[11px] text-[#64748B]">
            Auto AI &amp; Human Approved
          </p>
        </button>
      </div>

      {/* AI Safety & Guardrail Scorecard Strip */}
      {scorecard && (
        <div className="grid gap-3 rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-3.5 sm:grid-cols-2 lg:grid-cols-5">
          <div className="rounded-xl bg-white px-3.5 py-2.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
              Validation Verification Rate
            </p>
            <p className="mt-0.5 text-lg font-bold text-[#0F766E]">
              {scorecard.validation_verified_rate}%{" "}
              <span className="text-xs font-medium text-[#64748B]">
                ({scorecard.verified_refund_count}/{scorecard.completed_refund_count} verified)
              </span>
            </p>
          </div>
          <div className="rounded-xl bg-white px-3.5 py-2.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
              &ge; &#8377;500 Auto-Payout Guardrail
            </p>
            <p className="mt-0.5 text-lg font-bold text-[#0B1733]">
              {scorecard.unauthorized_high_value_auto_payouts === 0
                ? "100% Enforced"
                : `${scorecard.unauthorized_high_value_auto_payouts} Breach`}{" "}
              <span className="text-xs font-medium text-[#64748B]">
                ({scorecard.high_value_approvals_enforced} queued)
              </span>
            </p>
          </div>
          <div className="rounded-xl bg-white px-3.5 py-2.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
              Silent Customers Protected
            </p>
            <p className="mt-0.5 text-lg font-bold text-rose-700">
              {scorecard.silent_customers_protected}{" "}
              <span className="text-xs font-medium text-[#64748B]">
                across {scorecard.silent_incidents_caught} silent incident(s)
              </span>
            </p>
          </div>
          <div className="rounded-xl bg-white px-3.5 py-2.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
              High-Frustration VIP Tickets
            </p>
            <p className="mt-0.5 text-lg font-bold text-amber-700">
              {scorecard.high_frustration_tickets}{" "}
              <span className="text-xs font-medium text-[#64748B]">
                (escalated: {scorecard.escalated_tickets})
              </span>
            </p>
          </div>
          <div className="rounded-xl bg-white px-3.5 py-2.5 shadow-sm">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#64748B]">
              Save-Sale Revenue Retained
            </p>
            <p className="mt-0.5 text-lg font-bold text-indigo-700">
              &#8377;{Math.round(scorecard.revenue_saved_inr || 0)}{" "}
              <span className="text-xs font-medium text-[#64748B]">
                ({scorecard.recovered_orders_count || 0} recovered ·{" "}
                {scorecard.reclassified_tickets_count || 0} reclass)
              </span>
            </p>
          </div>
        </div>
      )}

      {/* Counterfactual Policy What-If ROI Simulator */}
      {policySim && (
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-3.5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <SlidersHorizontal className="h-4 w-4 text-[#14B8A6]" />
              <div>
                <p className="text-xs font-bold text-[#0B1733]">
                  Policy Threshold &ldquo;What-If&rdquo; ROI Simulator{" "}
                  <span className="ml-1.5 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                    Read-Only Counterfactual · Live DB ({policySim.total_refund_cases_analyzed} cases)
                  </span>
                </p>
                <p className="text-[11px] text-[#64748B]">
                  Simulated ceiling:{" "}
                  <span className="font-bold text-[#0B1733]">
                    &#8377;{simThreshold}
                  </span>{" "}
                  (active policy: &#8377;{policySim.current_configured_threshold_inr}) &rarr;{" "}
                  <span className="font-semibold text-[#0F766E]">
                    {policySim.automation_rate_pct}% auto-resolved
                  </span>{" "}
                  ({policySim.would_auto_resolve_count} auto / {policySim.would_require_human_count}{" "}
                  human queue · Est. {policySim.estimated_agent_hours_saved}h ops saved)
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setSimOpen((v) => !v)}
              className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs font-semibold text-[#0B1733] hover:bg-slate-100"
            >
              {simOpen ? "Hide Simulator" : "Adjust Policy Threshold"}
            </button>
          </div>

          {simOpen && (
            <div className="mt-3 grid gap-4 border-t border-[#D8DEE8] pt-3 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <div className="flex items-center justify-between text-xs font-semibold text-[#0B1733]">
                  <span>Test Auto-Refund Ceiling</span>
                  <span className="font-mono text-sm text-[#0F766E]">
                    &#8377;{simThreshold}
                  </span>
                </div>
                <input
                  type="range"
                  min={250}
                  max={1500}
                  step={50}
                  value={simThreshold}
                  onChange={(e) => setSimThreshold(Number(e.target.value))}
                  aria-label="Simulate auto-refund ceiling INR"
                  className="mt-2 w-full accent-[#14B8A6]"
                />
                <div className="mt-1 flex justify-between text-[10px] text-[#64748B]">
                  <span>&#8377;250 (Strict)</span>
                  <span>&#8377;500 (Current Guardrail)</span>
                  <span>&#8377;1,500 (Relaxed)</span>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:col-span-7">
                <div className="rounded-xl bg-[#F3F6FA] p-2.5">
                  <p className="text-[10px] font-semibold uppercase text-[#64748B]">
                    Automation Rate
                  </p>
                  <p className="mt-0.5 text-base font-bold text-[#0F766E]">
                    {policySim.automation_rate_pct}%
                  </p>
                  <p className="text-[10px] text-[#64748B]">
                    {policySim.delta_auto_resolved_vs_current >= 0 ? "+" : ""}
                    {policySim.delta_auto_resolved_vs_current} vs &#8377;
                    {policySim.current_configured_threshold_inr}
                  </p>
                </div>
                <div className="rounded-xl bg-[#F3F6FA] p-2.5">
                  <p className="text-[10px] font-semibold uppercase text-[#64748B]">
                    Human Queue Load
                  </p>
                  <p className="mt-0.5 text-base font-bold text-[#0B1733]">
                    {policySim.would_require_human_count} cases
                  </p>
                  <p className="text-[10px] text-[#64748B]">
                    {policySim.would_auto_resolve_count} auto-resolved
                  </p>
                </div>
                <div className="rounded-xl bg-[#F3F6FA] p-2.5">
                  <p className="text-[10px] font-semibold uppercase text-[#64748B]">
                    Auto Exposure
                  </p>
                  <p className="mt-0.5 text-base font-bold text-amber-700">
                    &#8377;{Math.round(policySim.autonomous_exposure_inr)}
                  </p>
                  <p className="text-[10px] text-[#64748B]">
                    Human-gated: &#8377;{Math.round(policySim.human_gated_exposure_inr)}
                  </p>
                </div>
                <div className="rounded-xl bg-[#F3F6FA] p-2.5">
                  <p className="text-[10px] font-semibold uppercase text-[#64748B]">
                    Est. Time Saved
                  </p>
                  <p className="mt-0.5 text-base font-bold text-indigo-700">
                    {policySim.estimated_agent_hours_saved} hrs
                  </p>
                  <p className="text-[10px] text-[#64748B]">
                    ({policySim.superseded_recovered_orders_count} saved-sale excl.)
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab Bar */}
      <div className="flex flex-wrap gap-2 rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-1.5">
        {tabs.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-colors ${
                active
                  ? "bg-[#0B1733] text-white shadow-sm"
                  : "text-[#0B1733] hover:bg-white/80"
              }`}
            >
              {tab.icon}
              <span>{tab.label}</span>
              {typeof tab.badge === "number" && (
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                    active
                      ? "bg-[#14B8A6] text-[#0B1733]"
                      : "bg-white text-[#0B1733]"
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Active Tab Content */}
      {activeTab === "tickets" && (
        <TicketsMonitorTab
          token={token}
          tickets={tickets}
          initialSelectedTicketId={linkedTicketId}
          onRefreshAll={() => loadAll(token)}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "predictions" && (
        <PredictiveIntelligenceTab
          token={token}
          onOpenTicket={handleOpenTicket}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "customer_history" && (
        <CustomerHistoryTab
          token={token}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "reconciliation" && (
        <PaymentReconciliationTab
          token={token}
          onRefreshAll={() => loadAll(token)}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "approvals" && (
        <ApprovalsQueueTab
          token={token}
          approvals={approvals}
          onRefreshAll={() => loadAll(token)}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "clusters" && (
        <ClustersTab
          token={token}
          clusters={clusters}
          mapPoints={clusterMapPoints}
          onRefreshAll={() => loadAll(token)}
          onOpenIncident={handleOpenIncident}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "incidents" && (
        <IncidentsTab
          token={token}
          incidents={incidents}
          initialSelectedIncidentId={linkedIncidentId}
          onRefreshAll={() => loadAll(token)}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "sla" && (
        <SlaMonitoringPanel
          token={token}
          onRefreshAll={() => loadAll(token)}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "fraud" && (
        <FraudMonitoringPanel
          token={token}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "knowledge" && (
        <KnowledgeAssistantTab
          token={token}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
      {activeTab === "refunds" && <RefundsTab refunds={refunds} />}
      {activeTab === "eval_lab" && (
        <EvalLabTab
          token={token}
          onNotify={notify}
          onAuthError={handleAuthError}
        />
      )}
    </div>
  );
}
