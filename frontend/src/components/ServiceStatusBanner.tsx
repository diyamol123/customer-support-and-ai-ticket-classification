"use client";

import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, WifiOff } from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";

export function ServiceStatusBanner() {
  const { serverStatus, serverMessage, recentlyRecovered, recheckServer } =
    useZendora();
  const [checking, setChecking] = useState(false);

  if (serverStatus === "ok" && !recentlyRecovered) {
    return null;
  }

  async function handleRetry() {
    setChecking(true);
    try {
      await recheckServer();
    } finally {
      setChecking(false);
    }
  }

  if (serverStatus === "ok" && recentlyRecovered) {
    return (
      <div
        role="status"
        className="border-b border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900 sm:px-6"
      >
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3">
          <div className="flex items-center gap-2 font-medium">
            <CheckCircle2 className="h-4 w-4 flex-shrink-0 text-emerald-600" />
            <span>
              Server connection restored — Zendora live services and fallback sync are back online.
            </span>
          </div>
        </div>
      </div>
    );
  }

  const isDown = serverStatus === "down";

  return (
    <div
      role="alert"
      className={`border-b px-4 py-2.5 text-xs sm:px-6 ${
        isDown
          ? "border-rose-200 bg-rose-50 text-rose-900"
          : "border-amber-200 bg-amber-50 text-amber-900"
      }`}
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          {isDown ? (
            <WifiOff className="h-4 w-4 flex-shrink-0 text-rose-600" />
          ) : (
            <AlertTriangle className="h-4 w-4 flex-shrink-0 text-amber-600" />
          )}
          <div>
            <span className="font-bold">
              {isDown ? "Server Temporarily Down:" : "Service Notice:"}
            </span>{" "}
            <span>
              {serverMessage ||
                "Our server is temporarily unavailable. Reconnecting automatically — your session is safe."}
            </span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void handleRetry()}
          disabled={checking}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1 font-semibold transition-colors disabled:opacity-50 ${
            isDown
              ? "border-rose-300 bg-white text-rose-800 hover:bg-rose-100"
              : "border-amber-300 bg-white text-amber-800 hover:bg-amber-100"
          }`}
        >
          <RefreshCw className={`h-3 w-3 ${checking ? "animate-spin" : ""}`} />
          {checking ? "Checking..." : "Retry Now"}
        </button>
      </div>
    </div>
  );
}
