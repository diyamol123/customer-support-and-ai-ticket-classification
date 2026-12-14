"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CreditCard, MapPin, Package, RotateCcw } from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import {
  ApiRequestError,
  SERVICE_RECOVERED_EVENT,
  fetchOrders,
  fetchPayments,
  fetchRefunds,
  formatDate,
  formatINR,
} from "@/lib/api";
import type { Order, Payment, Refund } from "@/lib/types";

function statusBadge(status: string) {
  const s = status.toLowerCase();
  if (s === "delivered" || s === "completed" || s === "verified" || s === "confirmed") {
    return "bg-teal-50 text-[#0D9488] border-teal-200";
  }
  if (s === "delayed" || s === "pending" || s === "pending_approval") {
    return "bg-amber-50 text-amber-700 border-amber-200";
  }
  if (s === "cancelled" || s === "failed" || s === "rejected") {
    return "bg-red-50 text-red-700 border-red-200";
  }
  return "bg-[#F3F6FA] text-[#0B1733] border-[#D8DEE8]";
}

export default function OrdersPage() {
  const { token, isHydrated, logout } = useZendora();
  const [tab, setTab] = useState<"orders" | "payments" | "refunds">("orders");
  const [orders, setOrders] = useState<Order[]>([]);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [refunds, setRefunds] = useState<Refund[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    function onRecovered() {
      setReloadTick((n) => n + 1);
    }
    window.addEventListener(SERVICE_RECOVERED_EVENT, onRecovered);
    return () => window.removeEventListener(SERVICE_RECOVERED_EVENT, onRecovered);
  }, []);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    Promise.all([fetchOrders(token), fetchPayments(token), fetchRefunds(token)])
      .then(([o, p, r]) => {
        setOrders(o);
        setPayments(p);
        setRefunds(r);
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : "Failed to load history.";
        const isAuthExpired =
          err instanceof ApiRequestError
            ? err.status === 401 || err.status === 403
            : /expired|invalid authentication/i.test(msg);
        if (isAuthExpired) {
          logout();
        }
        setError(msg);
      })
      .finally(() => setLoading(false));
  }, [token, logout, reloadTick]);

  if (!isHydrated) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-12 text-sm text-[#64748B]">
        Loading orders...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-xl px-4 py-14 sm:px-6">
        <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <Package className="mx-auto h-10 w-10 text-[#0B1733]" />
          <h1 className="mt-4 text-xl font-bold text-[#0B1733]">
            Sign in to view your orders
          </h1>
          <p className="mt-2 text-sm text-[#64748B]">
            Sign in to view your order history, delivery tracking, payments, and refunds.
          </p>
          <Link
            href="/login?next=/orders"
            className="mt-5 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white"
          >
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <h1 className="text-2xl font-bold text-[#0B1733]">
        Orders, Payments &amp; Refunds
      </h1>
      <p className="mt-1 text-sm text-[#64748B]">
        Track active shipments, review payment history, and monitor refund status.
      </p>

      {/* Tabs */}
      <div className="mt-6 flex flex-wrap gap-2 border-b border-[#D8DEE8] pb-3">
        <button
          type="button"
          onClick={() => setTab("orders")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold transition-colors ${
            tab === "orders"
              ? "bg-[#0B1733] text-white"
              : "bg-[#F3F6FA] text-[#0B1733] hover:bg-slate-200"
          }`}
        >
          <Package className="h-4 w-4" />
          Orders ({orders.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("payments")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold transition-colors ${
            tab === "payments"
              ? "bg-[#0B1733] text-white"
              : "bg-[#F3F6FA] text-[#0B1733] hover:bg-slate-200"
          }`}
        >
          <CreditCard className="h-4 w-4" />
          Payments ({payments.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("refunds")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold transition-colors ${
            tab === "refunds"
              ? "bg-[#0B1733] text-white"
              : "bg-[#F3F6FA] text-[#0B1733] hover:bg-slate-200"
          }`}
        >
          <RotateCcw className="h-4 w-4" />
          Simulated Refunds ({refunds.length})
        </button>
      </div>

      {error && (
        <div className="mt-6 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="mt-8 space-y-4">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-28 animate-pulse rounded-xl border border-[#D8DEE8] bg-[#F3F6FA]"
            />
          ))}
        </div>
      ) : tab === "orders" ? (
        <div className="mt-6 space-y-4">
          {orders.length === 0 ? (
            <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center text-sm text-[#64748B]">
              No orders found yet.
            </div>
          ) : (
            orders.map((order) => (
              <div
                key={order.id}
                className="flex flex-col justify-between gap-4 rounded-xl border border-[#D8DEE8] bg-white p-5 shadow-sm sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-base font-bold text-[#0B1733]">
                      {order.order_number}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${statusBadge(
                        order.status
                      )}`}
                    >
                      {order.status}
                    </span>
                    {order.delivery && (
                      <span className="text-xs text-[#64748B]">
                        Tracking: {order.delivery.tracking_number} ({order.delivery.status})
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-[#64748B]">
                    Placed {formatDate(order.created_at)} ·{" "}
                    {order.items?.map((i) => `${i.product_name} × ${i.quantity}`).join(", ")}
                  </p>
                  {order.shipping_address && (
                    <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-[#64748B]">
                      <MapPin className="h-3.5 w-3.5 flex-shrink-0 text-[#14B8A6]" />
                      <span>
                        <strong className="font-medium text-[#0B1733]">Shipping to:</strong>{" "}
                        {order.shipping_address}
                      </span>
                      {["pending", "created", "confirmed", "packed"].includes(order.status) && (
                        <Link
                          href="/helpdesk"
                          className="font-semibold text-[#0D9488] hover:underline"
                        >
                          Change address
                        </Link>
                      )}
                    </p>
                  )}
                </div>

                <div className="flex items-center justify-between gap-4 sm:justify-end">
                  <span className="text-lg font-bold text-[#0B1733]">
                    {formatINR(order.total_amount)}
                  </span>
                  <Link
                    href={`/orders/${order.id}`}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#14B8A6] px-4 py-2 text-xs font-semibold text-white hover:bg-[#0D9488]"
                  >
                    View &amp; Track
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))
          )}
        </div>
      ) : tab === "payments" ? (
        <div className="mt-6 space-y-3">
          {payments.length === 0 ? (
            <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center text-sm text-[#64748B]">
              No payment records found.
            </div>
          ) : (
            payments.map((pay) => (
              <div
                key={pay.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-[#D8DEE8] bg-white p-4 shadow-sm sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-[#0B1733]">
                      {pay.payment_ref}
                    </span>
                    <span className="rounded-full border border-[#D8DEE8] bg-[#F3F6FA] px-2.5 py-0.5 text-xs font-semibold text-[#0B1733]">
                      {pay.status}
                    </span>
                    {!pay.order_id && (
                      <span className="rounded-full border border-red-200 bg-red-50 px-2.5 py-0.5 text-xs font-semibold text-red-700">
                        No Order Linked
                      </span>
                    )}
                    <span className="rounded-full bg-[#F3F6FA] px-2 py-0.5 text-[11px] text-[#64748B]">
                      Simulated Payment
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[#64748B]">
                    {formatDate(pay.created_at)} · Ref: {pay.checkout_ref} · Method:{" "}
                    {pay.payment_method}
                    {pay.failure_reason ? ` · Note: ${pay.failure_reason}` : ""}
                  </p>
                </div>

                <span className="text-base font-bold text-[#0B1733]">
                  {formatINR(pay.amount)}
                </span>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="mt-6 space-y-3">
          {refunds.length === 0 ? (
            <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center text-sm text-[#64748B]">
              No refund records found.
            </div>
          ) : (
            refunds.map((ref) => (
              <div
                key={ref.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-[#D8DEE8] bg-white p-4 shadow-sm sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-[#0B1733]">
                      {ref.refund_ref}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${statusBadge(
                        ref.status
                      )}`}
                    >
                      {ref.status}
                    </span>
                    <span className="rounded-full bg-[#F3F6FA] px-2 py-0.5 text-[11px] text-[#64748B]">
                      Simulated Refund
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[#64748B]">
                    {formatDate(ref.created_at)} · {ref.reason}
                  </p>
                </div>

                <span className="text-base font-bold text-[#0B1733]">
                  {formatINR(ref.amount)}
                </span>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
