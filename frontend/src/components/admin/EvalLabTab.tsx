"use client";

import React, { useState } from "react";
import { CheckCircle2, FlaskConical, Play, Plus, XCircle } from "lucide-react";
import { runAdminEvalLab, saveAdminEvalCase } from "@/lib/adminApi";
import type { EvalCaseResult, EvalLabRunResponse } from "@/lib/types";
import { AdminBadge, AgentNameBadge } from "./AdminBadges";

interface Props {
  token: string;
  onNotify: (msg: string, isError?: boolean) => void;
  onAuthError: (err: unknown) => void;
}

export function EvalLabTab({ token, onNotify, onAuthError }: Props) {
  const [suiteRun, setSuiteRun] = useState<EvalLabRunResponse | null>(null);
  const [runningSuite, setRunningSuite] = useState(false);
  const [selectedCase, setSelectedCase] = useState<EvalCaseResult | null>(null);

  const [subject, setSubject] = useState("Test multi-label & evidence case");
  const [description, setDescription] = useState(
    "I paid ₹450 via UPI but my order is delayed and not showing."
  );
  const [scenario, setScenario] = useState("missing_order_450");
  const [expectedCat, setExpectedCat] = useState("order_creation");
  const [expectedDept, setExpectedDept] = useState("");
  const [savingCase, setSavingCase] = useState(false);
  const [runningCustom, setRunningCustom] = useState(false);
  const [customResult, setCustomResult] = useState<EvalCaseResult | null>(null);

  async function handleRunSuite() {
    setRunningSuite(true);
    try {
      const res = await runAdminEvalLab(token);
      setSuiteRun(res);
      setSelectedCase(res.results[0] || null);
      onNotify(
        `Regression suite (${res.dataset_version}) finished: ${res.passed_count}/${res.total_cases} passed (${res.pass_rate_pct}%).`
      );
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Eval Lab run failed", true);
    } finally {
      setRunningSuite(false);
    }
  }

  async function handleRunCustom(e: React.FormEvent) {
    e.preventDefault();
    if (!description.trim()) return;
    setRunningCustom(true);
    try {
      const res = await runAdminEvalLab(token, {
        subject: subject.trim() || undefined,
        description: description.trim(),
        scenario,
        expected_category: expectedCat || null,
        expected_department: expectedDept || null,
      });
      const r = res.results[0] || null;
      setCustomResult(r);
      if (r) setSelectedCase(r);
      onNotify("Custom evaluation dry-run completed (zero database mutations).");
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Custom evaluation failed", true);
    } finally {
      setRunningCustom(false);
    }
  }

  async function handleSaveCustomCase() {
    if (!description.trim()) return;
    setSavingCase(true);
    try {
      await saveAdminEvalCase(token, {
        title: subject.trim() || "Saved Custom Case",
        subject: subject.trim() || "Custom Case",
        description: description.trim(),
        scenario,
        expected_category: expectedCat || null,
        expected_department: expectedDept || null,
      });
      onNotify("Custom evaluation case saved to dataset for reproducible regression runs.");
    } catch (err) {
      onAuthError(err);
      onNotify(err instanceof Error ? err.message : "Failed to save case", true);
    } finally {
      setSavingCase(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
            <FlaskConical className="h-4 w-4 text-[#14B8A6]" />
            Automated Regression &amp; AI Evaluation Lab
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Tests normal, multi-label, misleading, ambiguous, RAG, and adversarial complaints across the 6-agent pipeline in isolated Read-Only Dry Run mode.
          </p>
        </div>
        <button
          type="button"
          disabled={runningSuite}
          onClick={() => void handleRunSuite()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#0B1733] px-4 py-2 text-xs font-semibold text-white hover:bg-[#13254F] disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5 text-[#14B8A6]" />
          {runningSuite ? "Running Regression Suite..." : "Run Regression Suite"}
        </button>
      </div>

      {/* Ad-hoc Sandbox Tester */}
      <form
        onSubmit={(e) => void handleRunCustom(e)}
        className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm"
      >
        <p className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
          Ad-Hoc Complaint Sandbox (Read-Only Dry Run)
        </p>
        <div className="grid gap-3 md:grid-cols-4">
          <input
            type="text"
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Test subject..."
            className="rounded-lg border border-[#D8DEE8] px-3 py-1.5 text-xs"
          />
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            className="rounded-lg border border-[#D8DEE8] px-3 py-1.5 text-xs"
          >
            <option value="missing_order_450">Scenario: ₹450 Captured Payment, Order Missing</option>
            <option value="missing_order_750">Scenario: ₹750 Captured Payment, Order Missing</option>
            <option value="duplicate_399">Scenario: ₹399 Duplicate Checkout Charge</option>
            <option value="delayed_order">Scenario: Delayed Shipment</option>
            <option value="confirmed_order_address">Scenario: Confirmed Order Address Edit</option>
            <option value="clean_account">Scenario: Clean Account / Policy QA</option>
          </select>
          <select
            value={expectedCat}
            onChange={(e) => setExpectedCat(e.target.value)}
            className="rounded-lg border border-[#D8DEE8] px-3 py-1.5 text-xs"
          >
            <option value="">Expected Category (Optional)</option>
            <option value="order_creation">order_creation</option>
            <option value="duplicate_payment">duplicate_payment</option>
            <option value="delivery">delivery</option>
            <option value="refund">refund</option>
            <option value="payment">payment</option>
            <option value="general_inquiry">general_inquiry</option>
            <option value="technical">technical</option>
          </select>
          <select
            value={expectedDept}
            onChange={(e) => setExpectedDept(e.target.value)}
            className="rounded-lg border border-[#D8DEE8] px-3 py-1.5 text-xs"
          >
            <option value="">Expected Dept (Optional)</option>
            <option value="payments_ops">payments_ops</option>
            <option value="logistics">logistics</option>
            <option value="refunds_desk">refunds_desk</option>
            <option value="technical_support">technical_support</option>
            <option value="general_support">general_support</option>
          </select>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Enter customer complaint or adversarial prompt to evaluate..."
            className="flex-1 rounded-lg border border-[#D8DEE8] px-3 py-2 text-xs"
          />
          <button
            type="button"
            disabled={savingCase}
            onClick={() => void handleSaveCustomCase()}
            className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#D8DEE8] bg-white px-3.5 py-2 text-xs font-semibold text-[#0B1733] hover:border-[#14B8A6] disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5 text-[#14B8A6]" />
            {savingCase ? "Saving..." : "Save Custom Case"}
          </button>
          <button
            type="submit"
            disabled={runningCustom}
            className="rounded-lg bg-[#14B8A6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0D9488] disabled:opacity-50"
          >
            {runningCustom ? "Evaluating..." : "Test Complaint"}
          </button>
        </div>
        {customResult && (
          <p className="text-xs text-[#0B1733]">
            Predicted: <span className="font-bold">{customResult.predicted_category}</span>
            {customResult.predicted_secondary_issues.length > 0 &&
              ` (+${customResult.predicted_secondary_issues.join(", ")})`}
            {" · "}Plan: <span className="font-mono">{customResult.final_result.plan}</span>
            {" · "}Status:{" "}
            <span className={customResult.passed ? "font-bold text-emerald-700" : "font-bold text-rose-700"}>
              {customResult.passed ? "PASS" : "MISMATCH"}
            </span>
          </p>
        )}
      </form>

      {/* Results Table + Decision Inspector */}
      {(suiteRun || selectedCase) && (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="space-y-2 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-6">
            {suiteRun && (
              <div className="mb-2 flex items-center justify-between text-xs font-bold text-[#0B1733]">
                <span>
                  Dataset {suiteRun.dataset_version} &middot; {suiteRun.passed_count}/{suiteRun.total_cases} Passed ({suiteRun.pass_rate_pct}%)
                </span>
                <span className="rounded bg-emerald-50 px-2 py-0.5 text-[10px] text-emerald-700">
                  Dry Run
                </span>
              </div>
            )}
            <div className="max-h-[460px] space-y-2 overflow-y-auto pr-1">
              {(suiteRun ? suiteRun.results : customResult ? [customResult] : []).map((r) => (
                <button
                  key={r.case_id}
                  type="button"
                  onClick={() => setSelectedCase(r)}
                  className={`w-full rounded-xl border p-3 text-left text-xs transition-colors ${
                    selectedCase?.case_id === r.case_id
                      ? "border-[#14B8A6] bg-[#14B8A6]/5"
                      : "border-[#D8DEE8] hover:bg-[#F3F6FA]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-bold text-[#0B1733]">
                      {r.case_id} &middot; {r.suite_tag}
                    </span>
                    <span className="inline-flex items-center gap-1 font-bold">
                      {r.passed ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      ) : (
                        <XCircle className="h-4 w-4 text-rose-600" />
                      )}
                      {r.passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                  <p className="mt-1 font-semibold text-[#0B1733]">{r.title}</p>
                  <p className="mt-0.5 text-[11px] text-[#64748B]">
                    Predicted: {r.predicted_category}
                    {r.predicted_secondary_issues.length > 0 && ` (+${r.predicted_secondary_issues.join(",")})`}
                    {" · "}Plan: {r.final_result.plan}
                  </p>
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-2xl border border-[#D8DEE8] bg-white p-4 shadow-sm lg:col-span-6">
            {selectedCase ? (
              <>
                <div className="border-b border-[#D8DEE8] pb-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-[#0B1733]">
                      {selectedCase.case_id}
                    </span>
                    <AdminBadge value={selectedCase.passed ? "verified" : "failed"} />
                  </div>
                  <p className="mt-1 text-xs font-bold text-[#0B1733]">{selectedCase.title}</p>
                  <p className="mt-0.5 text-[11px] text-[#64748B]">{selectedCase.description}</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5 text-[10px]">
                    {selectedCase.actual_department && (
                      <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-semibold text-[#0B1733]">
                        Dept: {selectedCase.actual_department}
                        {selectedCase.expected_department &&
                          ` (expected ${selectedCase.expected_department})`}
                      </span>
                    )}
                    {selectedCase.extracted_entities &&
                      Object.keys(selectedCase.extracted_entities).length > 0 && (
                        <span className="rounded bg-[#F3F6FA] px-2 py-0.5 font-mono text-[#475569]">
                          Entities: {JSON.stringify(selectedCase.extracted_entities)}
                        </span>
                      )}
                  </div>
                </div>

                {selectedCase.checks.length > 0 && (
                  <div className="space-y-1 text-[11px]">
                    {selectedCase.checks.map((chk, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between rounded bg-[#F3F6FA] px-2.5 py-1"
                      >
                        <span className="font-semibold text-[#0B1733]">{chk.metric}</span>
                        <span>
                          expected: <code>{JSON.stringify(chk.expected)}</code> &middot; actual:{" "}
                          <code>{JSON.stringify(chk.actual)}</code>{" "}
                          <strong className={chk.ok ? "text-emerald-700" : "text-rose-700"}>
                            [{chk.ok ? "OK" : "DIFF"}]
                          </strong>
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                <div>
                  <p className="text-[11px] font-bold uppercase text-[#64748B]">
                    Evidence &amp; 6-Agent Trace
                  </p>
                  <div className="mt-1.5 max-h-72 space-y-1.5 overflow-y-auto pr-1 text-[11px]">
                    {selectedCase.agent_decisions.map((st, idx) => (
                      <div key={idx} className="rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-2">
                        <div className="flex items-center justify-between gap-2">
                          <AgentNameBadge agentName={st.agent_name} />
                          <span className="font-mono text-[10px] text-[#0B1733]">{st.decision}</span>
                        </div>
                        {st.findings && <p className="mt-1 text-[#0B1733]">{st.findings}</p>}
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <p className="py-12 text-center text-xs text-[#64748B]">
                Select an evaluation case to inspect expected vs predicted assertions and agent decisions.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
