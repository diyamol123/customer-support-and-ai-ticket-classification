"use client";

import React, { useState } from "react";
import { BookOpen, Search, ShieldAlert } from "lucide-react";
import { queryAdminKnowledge } from "@/lib/adminApi";
import type { AdminKnowledgeQueryResponse } from "@/lib/types";

interface Props {
  token: string;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

const SAMPLE_QUERIES = [
  "How does automatic refund vs human approval work?",
  "What happens when payment succeeds but order creation fails?",
  "What is the delivery address update and tracking policy?",
  "What warranty and cancellation coverage applies?",
];

export function KnowledgeAssistantTab({ token, onNotify, onAuthError }: Props) {
  const [query, setQuery] = useState(SAMPLE_QUERIES[1]);
  const [includeInternal, setIncludeInternal] = useState(true);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<AdminKnowledgeQueryResponse | null>(null);

  async function handleSearch(e?: React.FormEvent, overrideQuery?: string) {
    if (e) e.preventDefault();
    const q = (overrideQuery ?? query).trim();
    if (!q) return;
    setLoading(true);
    try {
      const res = await queryAdminKnowledge(token, q, includeInternal);
      setResult(res);
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Knowledge query failed", true);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
          <BookOpen className="h-4 w-4 text-[#14B8A6]" />
          Verified RAG Policy &amp; Knowledge Assistant
        </h2>
        <p className="mt-0.5 text-xs text-[#64748B]">
          Searches live Supabase policies, active product catalog specs, FAQs, and internal SOPs — displaying version history, last-updated dates, sufficiency scores, and missing-information escalation flags.
        </p>

        <form onSubmit={(e) => void handleSearch(e)} className="mt-3 space-y-2.5">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask about Zendora policies, warranties, reconciliation SOPs, or products..."
                className="w-full rounded-lg border border-[#D8DEE8] py-2 pl-9 pr-3 text-xs focus:border-[#14B8A6] focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading || !query.trim()}
              className="rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
            >
              {loading ? "Retrieving..." : "Query Knowledge Base"}
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <label className="inline-flex items-center gap-1.5 text-[#0B1733]">
              <input
                type="checkbox"
                checked={includeInternal}
                onChange={(e) => setIncludeInternal(e.target.checked)}
                className="accent-[#14B8A6]"
              />
              Include internal support SOPs &amp; policy threshold docs
            </label>
            <div className="flex flex-wrap gap-1.5">
              {SAMPLE_QUERIES.map((sq) => (
                <button
                  key={sq}
                  type="button"
                  onClick={() => {
                    setQuery(sq);
                    void handleSearch(undefined, sq);
                  }}
                  className="rounded-full border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-1 text-[10px] font-medium text-[#0B1733] hover:border-[#14B8A6]"
                >
                  {sq.slice(0, 42)}...
                </button>
              ))}
            </div>
          </div>
        </form>
      </div>

      {result && (
        <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D8DEE8] pb-2.5">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-bold text-[#0B1733]">
                Passages Scanned: {result.passages_scanned}
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                  result.evidence_sufficiency === "sufficient"
                    ? "bg-emerald-100 text-emerald-800"
                    : result.evidence_sufficiency === "partial"
                    ? "bg-amber-100 text-amber-800"
                    : "bg-rose-100 text-rose-800"
                }`}
              >
                {result.evidence_sufficiency} ({Math.round(result.confidence * 100)}%)
              </span>
            </div>
            {result.needs_escalation && (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-[10px] font-semibold text-rose-800">
                <ShieldAlert className="h-3 w-3" />
                Missing authoritative evidence — escalation recommended
              </span>
            )}
          </div>

          {result.citations.length === 0 ? (
            <p className="py-6 text-center text-xs text-[#64748B]">
              No reliable source documents matched this query. Do not invent a policy — escalate or ask the customer for clarification.
            </p>
          ) : (
            <div className="space-y-2.5">
              {result.citations.map((c) => (
                <div
                  key={c.doc_id}
                  className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-[#0B1733]">
                      {c.source_title} &middot; {c.section}
                    </span>
                    <span className="rounded bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-[#0F766E]">
                      {c.doc_id} · {c.version || "v1.0"} · Updated {c.last_updated} · score {c.relevance_score}
                    </span>
                  </div>
                  <p className="mt-1.5 text-[#0B1733]">{c.snippet}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
