"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, GitBranch, Layers, Play, Sparkles } from "lucide-react";
import {
  fetchAdminClusterDetail,
  resolveAdminClusterGroup,
  runAdminClustering,
} from "@/lib/adminApi";
import { formatDate } from "@/lib/api";
import type {
  ClusterDetailResponse,
  ClusterMapPoint,
  SemanticCluster,
} from "@/lib/types";
import { AdminBadge, AgentNameBadge } from "./AdminBadges";

const CLUSTER_DOT_COLORS = [
  "#0D9488",
  "#2563EB",
  "#9333EA",
  "#D97706",
  "#E11D48",
  "#059669",
];

interface Props {
  token: string;
  clusters: SemanticCluster[];
  mapPoints: ClusterMapPoint[];
  onRefreshAll: () => Promise<void>;
  onOpenIncident: (incidentId: string) => void;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

export function ClustersTab({
  token,
  clusters,
  mapPoints,
  onRefreshAll,
  onOpenIncident,
  onNotify,
  onAuthError,
}: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ClusterDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [runningBatch, setRunningBatch] = useState(false);
  const [resolvingGroup, setResolvingGroup] = useState(false);
  const [groupNote, setGroupNote] = useState("");
  const [hoveredPoint, setHoveredPoint] = useState<ClusterMapPoint | null>(null);

  const clusterColorById = React.useMemo(() => {
    const map: Record<string, string> = {};
    clusters.forEach((c, idx) => {
      map[c.id] = CLUSTER_DOT_COLORS[idx % CLUSTER_DOT_COLORS.length];
    });
    return map;
  }, [clusters]);

  const activeCluster =
    clusters.find((c) => c.id === selectedId) || clusters[0] || null;

  useEffect(() => {
    if (!activeCluster) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    fetchAdminClusterDetail(token, activeCluster.id)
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
  }, [activeCluster?.id, activeCluster?.complaint_count, token, onAuthError]);

  async function handleRunClustering() {
    setRunningBatch(true);
    try {
      const res = await runAdminClustering(token);
      onNotify(
        `Clustering complete: processed ${res.processed_ticket_count} unassigned ticket(s), ` +
          `${res.incidents_created.length} verified incident(s) created.`
      );
      await onRefreshAll();
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to run semantic clustering",
        true
      );
    } finally {
      setRunningBatch(false);
    }
  }

  async function handleResolveGroup() {
    if (!detail) return;
    setResolvingGroup(true);
    try {
      const res = await resolveAdminClusterGroup(
        token,
        detail.cluster.id,
        groupNote
      );
      onNotify(
        `Group resolution finished for ${detail.cluster.cluster_code}: ` +
          `${res.resolved_count} resolved, ${res.pending_approval_count} queued for >=₹500 approval, ` +
          `${res.already_resolved_count} already resolved, ${res.escalated_count} escalated.`
      );
      setGroupNote("");
      await onRefreshAll();
      const updatedDetail = await fetchAdminClusterDetail(token, detail.cluster.id);
      setDetail(updatedDetail);
    } catch (err) {
      onAuthError(err);
      onNotify(
        err instanceof Error ? err.message : "Failed to resolve cluster group",
        true
      );
    } finally {
      setResolvingGroup(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <Layers className="h-4 w-4 text-[#14B8A6]" />
            Semantic Complaint Clusters ({clusters.length})
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Complaints are embedded into normalized vectors and grouped at cosine similarity &ge; 0.78; growth &ge; 3 triggers DB root-cause verification.
          </p>
        </div>
        <button
          type="button"
          disabled={runningBatch}
          onClick={() => void handleRunClustering()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#13254F] disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5 text-[#14B8A6]" />
          {runningBatch ? "Clustering..." : "Run Semantic Clustering"}
        </button>
      </div>

      {/* Visual 2D Semantic Embedding Scatter Map */}
      {mapPoints.length > 0 && (
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                2D Semantic Embedding Projection ({mapPoints.length} complaints plotted)
              </h3>
              <p className="text-[11px] text-[#64748B]">
                PCA 2D projection from stored PostgreSQL complaint embeddings — click any point to inspect its cluster.
              </p>
            </div>
            {hoveredPoint ? (
              <div className="rounded-lg border border-[#14B8A6]/40 bg-[#F3F6FA] px-3 py-1 text-[11px]">
                <span className="font-mono font-bold text-[#0B1733]">
                  {hoveredPoint.ticket_number}
                </span>{" "}
                &middot;{" "}
                <span className="font-semibold text-[#0F766E]">
                  {hoveredPoint.cluster_label}
                </span>{" "}
                — {hoveredPoint.subject}
              </div>
            ) : (
              <span className="text-[11px] text-[#64748B]">
                Hover or click a point to inspect
              </span>
            )}
          </div>

          <div className="mt-3 grid gap-4 lg:grid-cols-12">
            <div className="overflow-hidden rounded-xl border border-[#D8DEE8] bg-[#F8FAFC] p-2 lg:col-span-8">
              <svg viewBox="0 0 100 100" className="h-52 w-full">
                <line x1="8" y1="50" x2="92" y2="50" stroke="#E2E8F0" strokeWidth="0.4" strokeDasharray="1.5" />
                <line x1="50" y1="8" x2="50" y2="92" stroke="#E2E8F0" strokeWidth="0.4" strokeDasharray="1.5" />
                {mapPoints.map((pt) => {
                  const color = clusterColorById[pt.cluster_id] || "#0D9488";
                  const isActiveCluster = activeCluster?.id === pt.cluster_id;
                  return (
                    <circle
                      key={pt.ticket_id}
                      cx={pt.x}
                      cy={100 - pt.y}
                      r={isActiveCluster ? 2.6 : 1.9}
                      fill={color}
                      fillOpacity={isActiveCluster ? 0.95 : 0.72}
                      stroke={isActiveCluster ? "#0B1733" : "#FFFFFF"}
                      strokeWidth={isActiveCluster ? 0.7 : 0.4}
                      className="cursor-pointer transition-all"
                      onMouseEnter={() => setHoveredPoint(pt)}
                      onMouseLeave={() => setHoveredPoint(null)}
                      onClick={() => setSelectedId(pt.cluster_id)}
                    >
                      <title>{`${pt.ticket_number}: ${pt.subject} (${pt.cluster_label})`}</title>
                    </circle>
                  );
                })}
              </svg>
            </div>

            <div className="space-y-1.5 lg:col-span-4">
              <p className="text-[11px] font-bold uppercase tracking-wide text-[#64748B]">
                Cluster Legend
              </p>
              <div className="max-h-44 space-y-1.5 overflow-y-auto pr-1">
                {clusters.map((c) => {
                  const color = clusterColorById[c.id] || "#0D9488";
                  const isActive = activeCluster?.id === c.id;
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSelectedId(c.id)}
                      className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-1.5 text-left text-[11px] transition-colors ${
                        isActive
                          ? "border-[#0B1733] bg-[#F3F6FA] font-semibold"
                          : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                      }`}
                    >
                      <span className="flex items-center gap-2 truncate">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: color }}
                        />
                        <span className="truncate text-[#0B1733]">{c.label}</span>
                      </span>
                      <span className="ml-2 shrink-0 rounded bg-[#F3F6FA] px-1.5 py-0.5 font-mono text-[10px] font-bold text-[#0B1733]">
                        {c.complaint_count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Cluster list */}
        <div className="space-y-2.5 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-5">
          {clusters.length === 0 ? (
            <p className="py-10 text-center text-xs text-[#64748B]">
              No semantic clusters yet. Click &ldquo;Run Semantic Clustering&rdquo; to cluster existing tickets.
            </p>
          ) : (
            <div className="max-h-[640px] space-y-2.5 overflow-y-auto pr-1">
              {clusters.map((c) => {
                const selected = activeCluster?.id === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setSelectedId(c.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                      selected
                        ? "border-[#14B8A6] bg-[#14B8A6]/5"
                        : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-bold text-[#64748B]">
                        {c.cluster_code}
                      </span>
                      <AdminBadge value={c.investigation_status} />
                    </div>
                    <p className="mt-1 text-sm font-bold text-[#0B1733]">
                      {c.label}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-[#64748B]">
                      <span className="rounded bg-[#0B1733] px-2 py-0.5 font-semibold text-white">
                        {c.complaint_count} complaint{c.complaint_count === 1 ? "" : "s"}
                      </span>
                      <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-medium text-[#0B1733]">
                        {c.category}
                      </span>
                      {c.incident_id && (
                        <span className="rounded bg-rose-50 px-2 py-0.5 font-semibold text-rose-700">
                          Linked Incident
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Selected Cluster Detail */}
        <div className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-5 shadow-sm lg:col-span-7">
          {!activeCluster ? (
            <div className="flex h-64 items-center justify-center text-sm text-[#64748B]">
              Select a semantic cluster to inspect growth history and verified root cause.
            </div>
          ) : loadingDetail || !detail ? (
            <p className="py-10 text-center text-xs text-[#64748B]">
              Loading cluster details...
            </p>
          ) : (
            <>
              <div className="border-b border-[#D8DEE8] pb-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-[#64748B]">
                    {detail.cluster.cluster_code}
                  </span>
                  <AdminBadge value={detail.cluster.investigation_status} />
                </div>
                <h3 className="mt-1 text-base font-bold text-[#0B1733]">
                  {detail.cluster.label}
                </h3>
                <p className="mt-1 text-xs text-[#64748B]">
                  {detail.cluster.summary}
                </p>
              </div>

              {detail.cluster.verified_root_cause && (
                <div
                  className={`rounded-xl border p-3.5 text-xs ${
                    detail.cluster.investigation_status === "root_cause_verified"
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-slate-200 bg-[#F3F6FA] text-[#0B1733]"
                  }`}
                >
                  <p className="flex items-center gap-1.5 font-bold">
                    <Sparkles className="h-3.5 w-3.5" />
                    Investigation Agent Root-Cause Finding
                  </p>
                  <p className="mt-1">{detail.cluster.verified_root_cause}</p>
                </div>
              )}

              {detail.cluster.investigation_status !== "no_common_cause" &&
                detail.cluster.investigation_status !== "closed" && (
                  <div className="rounded-xl border border-[#14B8A6]/35 bg-[#14B8A6]/5 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-xs font-bold text-[#0B1733]">
                          Policy-Safe Group Resolution
                        </p>
                        <p className="mt-0.5 text-[11px] text-[#64748B]">
                          Resolves all unresolved tickets in this group together (&lt; &#8377;500 auto-refund + verified; &ge; &#8377;500 routed to Human Approval Queue).
                        </p>
                      </div>
                    </div>
                    <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
                      <input
                        type="text"
                        value={groupNote}
                        onChange={(e) => setGroupNote(e.target.value)}
                        placeholder="Optional batch resolution note (internal audit)..."
                        className="flex-1 rounded-lg border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs focus:border-[#14B8A6] focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={resolvingGroup}
                        onClick={() => void handleResolveGroup()}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#14B8A6] px-4 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {resolvingGroup
                          ? "Resolving Group..."
                          : "Auto-Resolve Verified Group"}
                      </button>
                    </div>
                  </div>
                )}

              {detail.linked_incident && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50/70 p-3.5">
                  <div className="text-xs">
                    <p className="font-bold text-rose-900">
                      Triggered Incident: {detail.linked_incident.incident_code}
                    </p>
                    <p className="text-rose-800">
                      Source: {detail.linked_incident.detection_source} &middot; Severity:{" "}
                      {detail.linked_incident.severity} &middot;{" "}
                      {detail.linked_incident.affected_customer_count} customer(s) affected
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenIncident(detail.linked_incident!.id)}
                    className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800"
                  >
                    Open Incident
                  </button>
                </div>
              )}

              {/* Growth History */}
              {detail.cluster.growth_history?.length > 0 && (
                <div>
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                    <GitBranch className="h-3.5 w-3.5 text-[#14B8A6]" />
                    Cluster Growth Timeline ({detail.cluster.growth_history.length} steps)
                  </h4>
                  {detail.cluster.growth_history.length > 1 && (
                    <div className="mt-2 rounded-xl border border-[#D8DEE8] bg-[#F8FAFC] px-3 py-2">
                      <svg viewBox="0 0 220 42" className="h-10 w-full">
                        {(() => {
                          const pts = detail.cluster.growth_history;
                          const maxCnt = Math.max(
                            ...pts.map((p) => Number(p.complaint_count || 1)),
                            1
                          );
                          const poly = pts
                            .map((p, idx) => {
                              const x =
                                pts.length === 1
                                  ? 110
                                  : 10 + (idx / (pts.length - 1)) * 200;
                              const y =
                                35 -
                                (Number(p.complaint_count || 1) / maxCnt) * 26;
                              return `${x.toFixed(1)},${y.toFixed(1)}`;
                            })
                            .join(" ");
                          return (
                            <>
                              <polyline
                                fill="none"
                                stroke="#0D9488"
                                strokeWidth="2"
                                points={poly}
                              />
                              {pts.map((p, idx) => {
                                const x =
                                  pts.length === 1
                                    ? 110
                                    : 10 + (idx / (pts.length - 1)) * 200;
                                const y =
                                  35 -
                                  (Number(p.complaint_count || 1) / maxCnt) * 26;
                                return (
                                  <circle
                                    key={`${p.ticket_number}-dot-${idx}`}
                                    cx={x}
                                    cy={y}
                                    r="2.4"
                                    fill="#0B1733"
                                  />
                                );
                              })}
                            </>
                          );
                        })()}
                      </svg>
                    </div>
                  )}
                  <div className="mt-2 flex max-h-36 flex-wrap gap-2 overflow-y-auto">
                    {detail.cluster.growth_history.map((pt, idx) => (
                      <div
                        key={`${pt.ticket_number}-${idx}`}
                        className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1.5 text-[11px]"
                      >
                        <span className="font-bold text-[#0B1733]">
                          #{pt.complaint_count}
                        </span>{" "}
                        <span className="font-mono text-[#0F766E]">
                          {pt.ticket_number}
                        </span>{" "}
                        <span className="text-[#64748B]">
                          (cos={Number(pt.similarity_score).toFixed(3)})
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Member Tickets */}
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                  Clustered Member Complaints ({detail.member_tickets.length})
                </h4>
                <div className="mt-2 max-h-64 space-y-2 overflow-y-auto pr-1">
                  {detail.member_tickets.map((m) => (
                    <div
                      key={m.id}
                      className="rounded-xl border border-[#D8DEE8] bg-white p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-[#0B1733]">
                            {m.ticket_number}
                          </span>
                          <AdminBadge value={m.status} />
                        </div>
                        <span className="rounded-full bg-[#14B8A6]/15 px-2 py-0.5 font-mono text-[11px] font-bold text-[#0F766E]">
                          similarity {m.similarity_score.toFixed(3)}
                        </span>
                      </div>
                      <p className="mt-1 font-semibold text-[#0B1733]">{m.subject}</p>
                      <p className="mt-0.5 text-[#64748B]">{m.description}</p>
                      <p className="mt-1 text-[11px] text-[#64748B]">
                        {m.customer_name} ({m.customer_email}) &middot;{" "}
                        {formatDate(m.created_at)}
                      </p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Clustering & Investigation AI Trace */}
              {detail.ai_events.length > 0 && (
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                    Clustering &amp; Verification Events ({detail.ai_events.length})
                  </h4>
                  <div className="mt-2 max-h-48 space-y-2 overflow-y-auto pr-1">
                    {detail.ai_events.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2.5 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <AgentNameBadge agentName={ev.agent_name} />
                          <span className="font-mono text-[10px] text-[#64748B]">
                            {ev.decision}
                          </span>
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
    </div>
  );
}
