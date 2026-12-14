"use client";

import React, { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Lock, UserCheck } from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";

const TEST_CUSTOMERS = [
  { name: "Aarav Menon", email: "aarav@zendora.demo", note: "Customer Account" },
  { name: "Diya Nair", email: "diya@zendora.demo", note: "Customer Account" },
  { name: "Rohan Pillai", email: "rohan@zendora.demo", note: "Customer Account" },
];

function LoginContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next") || "/";
  const { login, register } = useZendora();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register({ full_name: fullName, email, phone: phone || undefined, password });
      }
      router.push(nextPath);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleQuickDemoLogin(demoEmail: string) {
    setError(null);
    setLoading(true);
    try {
      await login(demoEmail, "demo1234");
      router.push(nextPath);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo login failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg px-4 py-12 sm:px-6">
      <div className="rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#0B1733] text-[#14B8A6]">
            <Lock className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-[#0B1733]">
              {mode === "login" ? "Sign in to Zendora" : "Create Zendora Account"}
            </h1>
            <p className="text-xs text-[#64748B]">
              Access your persistent cart, checkout, orders, and tracking.
            </p>
          </div>
        </div>

        <div className="mt-6 grid grid-cols-2 rounded-lg bg-[#F3F6FA] p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`rounded-md py-2 transition-colors ${
              mode === "login" ? "bg-white text-[#0B1733] shadow-sm" : "text-[#64748B]"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`rounded-md py-2 transition-colors ${
              mode === "register" ? "bg-white text-[#0B1733] shadow-sm" : "text-[#64748B]"
            }`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "register" && (
            <>
              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Full Name
                </label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Neha George"
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Phone (Optional)
                </label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91-9847000000"
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-semibold text-[#0B1733]">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="aarav@zendora.demo"
              className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#0B1733]">Password</label>
            <input
              type="password"
              required
              minLength={6}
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
            className="w-full rounded-lg bg-[#14B8A6] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
          >
            {loading
              ? "Please wait..."
              : mode === "login"
              ? "Sign In"
              : "Create Customer Account"}
          </button>
        </form>

        {/* Quick Test Accounts */}
        <div className="mt-6 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-4">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#0B1733]">
            <UserCheck className="h-4 w-4 text-[#14B8A6]" />
            Quick Sign-In Accounts
          </div>
          <div className="mt-3 space-y-2">
            {TEST_CUSTOMERS.map((demo) => (
              <button
                key={demo.email}
                type="button"
                disabled={loading}
                onClick={() => handleQuickDemoLogin(demo.email)}
                className="flex w-full items-center justify-between rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-left text-xs transition-colors hover:border-[#14B8A6]"
              >
                <div>
                  <p className="font-semibold text-[#0B1733]">{demo.name}</p>
                  <p className="text-[#64748B]">{demo.email}</p>
                </div>
                <span className="rounded-full bg-[#F3F6FA] px-2.5 py-0.5 font-medium text-[#0B1733]">
                  {demo.note}
                </span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-lg px-4 py-12 text-sm text-[#64748B]">
          Loading sign-in...
        </div>
      }
    >
      <LoginContent />
    </Suspense>
  );
}
