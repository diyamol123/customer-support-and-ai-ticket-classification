"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck, UserCheck } from "lucide-react";
import {
  getStoredAdminAuth,
  loginAdmin,
  saveStoredAdminAuth,
} from "@/lib/adminApi";

const ADMIN_DEMO_ACCOUNTS = [
  {
    name: "Ananya Iyer",
    email: "admin@zendora.demo",
    role: "Admin",
  },
  {
    name: "Siddharth Rao",
    email: "support.lead@zendora.demo",
    role: "Support Lead",
  },
];

export default function AdminLoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const existing = getStoredAdminAuth();
    if (existing?.token) {
      router.replace("/admin");
    }
  }, [router]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const auth = await loginAdmin(email, password);
      saveStoredAdminAuth(auth);
      router.push("/admin");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid admin credentials.");
    } finally {
      setLoading(false);
    }
  }

  async function handleQuickLogin(demoEmail: string) {
    setError(null);
    setLoading(true);
    try {
      const auth = await loginAdmin(demoEmail, "admin1234");
      saveStoredAdminAuth(auth);
      router.push("/admin");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Admin sign-in failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg px-4 py-12 sm:px-6">
      <div className="rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#0B1733] text-[#14B8A6]">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-[#0B1733]">
              Zendora Internal Operations Sign In
            </h1>
            <p className="text-xs text-[#64748B]">
              Restricted staff portal for AI Agent Traces, Approvals, Clusters &amp; Silent Incidents.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[#0B1733]">
              Staff Email
            </label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="admin@zendora.demo"
              className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#0B1733]">
              Password
            </label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-[#0B1733] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#13254F] disabled:opacity-50"
          >
            {loading ? "Authenticating..." : "Sign In to Operations Console"}
          </button>
        </form>

        <div className="mt-6 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-4">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#0B1733]">
            <UserCheck className="h-4 w-4 text-[#14B8A6]" />
            Quick Internal Staff Access
          </div>
          <div className="mt-3 space-y-2">
            {ADMIN_DEMO_ACCOUNTS.map((acct) => (
              <button
                key={acct.email}
                type="button"
                disabled={loading}
                onClick={() => void handleQuickLogin(acct.email)}
                className="flex w-full items-center justify-between rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-left text-xs transition-colors hover:border-[#14B8A6] disabled:opacity-50"
              >
                <div>
                  <p className="font-semibold text-[#0B1733]">{acct.name}</p>
                  <p className="text-[#64748B]">{acct.email}</p>
                </div>
                <span className="rounded-full bg-[#0B1733]/5 px-2.5 py-0.5 font-medium text-[#0B1733]">
                  {acct.role}
                </span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
