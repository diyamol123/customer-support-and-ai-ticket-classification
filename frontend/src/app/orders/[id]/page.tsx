"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  MapPin,
  Package,
  Truck,
  XCircle,
} from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import { cancelOrder, fetchOrderDetail, formatDate, formatINR } from "@/lib/api";
import type { Order } from "@/lib/types";

const TRACKING_STEPS = [
  { key: "confirmed", label: "Order Confirmed" },
  { key: "dispatched", label: "Dispatched" },
  { key: "in_transit", label: "In Transit" },
  { key: "delivered", label: "Delivered" },
];

function getStepIndex(deliveryStatus: string): number {
  if (deliveryStatus === "delivered") return 3;
  if (deliveryStatus === "in_transit" || deliveryStatus === "out_for_delivery" || deliveryStatus === "delayed") {
    return 2;
  }
  if (deliveryStatus === "dispatched") return 1;
  return 0;
}

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const { token, isHydrated } = useZendora();

  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [cancelNotice, setCancelNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadOrder = useCallback(async () => {
    if (!token || !params?.id) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await fetchOrderDetail(token, params.id);
      setOrder(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load order.");
    } finally {
      setLoading(false);
    }
  }, [token, params?.id]);

  useEffect(() => {
    if (isHydrated) {
      void loadOrder();
    }
  }, [isHydrated, loadOrder]);

  async function handleCancel() {
    if (!token || !order) return;
    setCancelling(true);
    setError(null);
    try {
      const res = await cancelOrder(token, order.id, "Customer cancelled from order page");
      setOrder(res.order);
      setCancelNotice(
        res.refund
          ? `${res.message} Simulated refund ${res.refund.refund_ref} created (${res.refund.status}).`
          : res.message
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel order.");
    } finally {
      setCancelling(false);
    }
  }

  if (!isHydrated || loading) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-12 text-sm text-[#64748B]">
        Loading order tracking...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-xl px-4 py-14 text-center">
        <p className="text-base font-semibold text-[#0B1733]">Sign in required</p>
        <Link
          href={`/login?next=${encodeURIComponent(`/orders/${params?.id || ""}`)}`}
          className="mt-4 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white"
        >
          Sign In
        </Link>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700">
          {error || "Order not found."}
        </div>
        <Link href="/orders" className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-[#0B1733]">
          <ArrowLeft className="h-4 w-4" /> Back to Orders
        </Link>
      </div>
    );
  }

  const delivery = order.delivery;
  const deliveryStatus = delivery?.status || "pending";
  const isDelayed = deliveryStatus === "delayed" || order.status === "delayed";
  const isCancelled = order.status === "cancelled" || deliveryStatus === "cancelled";
  const activeStep = getStepIndex(deliveryStatus);
  const canCancel = !["delivered", "cancelled", "refunded"].includes(order.status);

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <Link
        href="/orders"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-[#64748B] hover:text-[#0B1733]"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Orders
      </Link>

      <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#0B1733]">
            Order {order.order_number}
          </h1>
          <p className="text-xs text-[#64748B]">
            Placed on {formatDate(order.created_at)} · Status:{" "}
            <span className="font-semibold capitalize text-[#0B1733]">{order.status}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/helpdesk"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-white px-4 py-2 text-xs font-semibold text-[#0B1733] hover:bg-[#F3F6FA]"
          >
            Need Help? Contact Support
          </Link>
          {canCancel && (
            <button
              type="button"
              disabled={cancelling}
              onClick={handleCancel}
              className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:opacity-50"
            >
              <XCircle className="h-4 w-4" />
              {cancelling ? "Cancelling..." : "Cancel Order"}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {cancelNotice && (
        <div className="mt-4 rounded-xl border border-teal-200 bg-teal-50 p-3 text-sm text-[#0B1733]">
          {cancelNotice}
        </div>
      )}

      {/* Delivery Tracking Card */}
      <div className="mt-6 rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Truck className="h-5 w-5 text-[#14B8A6]" />
            <h2 className="text-base font-bold text-[#0B1733]">Delivery Tracking</h2>
          </div>
          {delivery && (
            <span className="rounded-full bg-[#F3F6FA] px-3 py-1 text-xs font-semibold text-[#0B1733]">
              {delivery.carrier} · {delivery.tracking_number}
            </span>
          )}
        </div>

        {isDelayed && delivery?.delay_reason && (
          <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold">Delivery Delayed</p>
              <p className="mt-0.5">{delivery.delay_reason}</p>
            </div>
          </div>
        )}

        {isCancelled ? (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            Shipment cancelled ({delivery?.current_hub || "Cancelled"}).
          </div>
        ) : (
          <div className="mt-6 grid gap-3 sm:grid-cols-4">
            {TRACKING_STEPS.map((step, idx) => {
              const reached = idx <= activeStep;
              return (
                <div
                  key={step.key}
                  className={`rounded-xl border p-3.5 ${
                    reached
                      ? "border-[#14B8A6] bg-teal-50/40"
                      : "border-[#D8DEE8] bg-[#F3F6FA]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <CheckCircle2
                      className={`h-4 w-4 ${
                        reached ? "text-[#14B8A6]" : "text-slate-300"
                      }`}
                    />
                    <span className="text-xs font-semibold text-[#0B1733]">
                      {step.label}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {delivery && (
          <div className="mt-5 grid gap-3 border-t border-[#D8DEE8] pt-4 text-xs text-[#64748B] sm:grid-cols-3">
            <div className="flex items-center gap-1.5">
              <MapPin className="h-4 w-4 text-[#14B8A6]" />
              <span>Hub: {delivery.current_hub || "Processing"}</span>
            </div>
            <div>Est. Delivery: {formatDate(delivery.estimated_delivery_at)}</div>
            <div>Shipping to: {order.shipping_address}</div>
          </div>
        )}
      </div>

      {/* Items & Payments */}
      <div className="mt-6 grid gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm lg:col-span-7">
          <h2 className="flex items-center gap-2 text-base font-bold text-[#0B1733]">
            <Package className="h-4 w-4 text-[#14B8A6]" />
            Order Items
          </h2>
          <div className="mt-4 divide-y divide-[#D8DEE8]">
            {(order.items || []).map((item) => (
              <div key={item.id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <p className="font-semibold text-[#0B1733]">{item.product_name}</p>
                  <p className="text-xs text-[#64748B]">
                    {formatINR(item.unit_price)} × {item.quantity}
                  </p>
                </div>
                <span className="font-bold text-[#0B1733]">
                  {formatINR(item.subtotal)}
                </span>
              </div>
            ))}
          </div>
          <div className="mt-4 flex justify-between border-t border-[#D8DEE8] pt-3 text-base font-bold text-[#0B1733]">
            <span>Total</span>
            <span>{formatINR(order.total_amount)}</span>
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-5">
            <h3 className="text-sm font-bold text-[#0B1733]">Payments</h3>
            <div className="mt-3 space-y-2 text-xs">
              {(order.payments || []).map((pay) => (
                <div key={pay.id} className="rounded-lg border border-[#D8DEE8] bg-white p-3">
                  <div className="flex justify-between font-semibold text-[#0B1733]">
                    <span>{pay.payment_ref}</span>
                    <span>{formatINR(pay.amount)}</span>
                  </div>
                  <p className="mt-1 text-[#64748B]">
                    {pay.payment_method.replace("mock_", "").toUpperCase()} · Status: {pay.status} (Simulated)
                  </p>
                </div>
              ))}
            </div>
          </div>

          {(order.refunds || []).length > 0 && (
            <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-5">
              <h3 className="text-sm font-bold text-[#0B1733]">Simulated Refunds</h3>
              <div className="mt-3 space-y-2 text-xs">
                {(order.refunds || []).map((ref) => (
                  <div key={ref.id} className="rounded-lg border border-[#D8DEE8] bg-white p-3">
                    <div className="flex justify-between font-semibold text-[#0B1733]">
                      <span>{ref.refund_ref}</span>
                      <span>{formatINR(ref.amount)}</span>
                    </div>
                    <p className="mt-1 text-[#64748B]">
                      Status: {ref.status} · {ref.reason}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
