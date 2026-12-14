"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  Info,
  Package,
} from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import { fetchDemoScenarios, formatINR, submitCheckout } from "@/lib/api";
import type {
  CheckoutResponse,
  DemoScenarioCode,
  DemoScenarioInfo,
  PaymentMethodCode,
} from "@/lib/types";

const PAYMENT_METHODS: { code: PaymentMethodCode; label: string; hint: string }[] = [
  { code: "mock_upi", label: "UPI (Simulated)", hint: "Instant UPI confirmation" },
  { code: "mock_card", label: "Debit / Credit Card (Simulated)", hint: "Card payment confirmation" },
  { code: "mock_netbanking", label: "NetBanking (Simulated)", hint: "Online bank confirmation" },
];

function CheckoutContent() {
  const searchParams = useSearchParams();
  const isDemoMode = searchParams.get("demo") === "1";
  const initialScenarioParam = searchParams.get("scenario");
  const validScenarioParam: DemoScenarioCode =
    initialScenarioParam === "scenario_b" ||
    initialScenarioParam === "scenario_c" ||
    initialScenarioParam === "scenario_d" ||
    initialScenarioParam === "scenario_e"
      ? initialScenarioParam
      : "scenario_a";

  const { token, cart, isHydrated, refreshCart } = useZendora();

  const [shippingAddress, setShippingAddress] = useState(
    "14 Marine Drive, Ernakulam, Kochi 682011"
  );
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethodCode>("mock_upi");
  const [scenario, setScenario] = useState<DemoScenarioCode>(validScenarioParam);
  const [scenariosList, setScenariosList] = useState<DemoScenarioInfo[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CheckoutResponse | null>(null);

  useEffect(() => {
    setScenario(validScenarioParam);
  }, [validScenarioParam]);

  useEffect(() => {
    if (!isDemoMode) return;
    void fetchDemoScenarios()
      .then(setScenariosList)
      .catch(() => {
        /* fallback labels below if unreachable */
      });
  }, [isDemoMode]);

  async function handleCheckout(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setSubmitting(true);
    try {
      const response = await submitCheckout(token, {
        shipping_address: shippingAddress,
        payment_method: paymentMethod,
        demo_scenario: scenario,
      });
      setResult(response);
      await refreshCart();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!isHydrated) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-12 text-sm text-[#64748B]">
        Loading checkout...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-xl px-4 py-14 sm:px-6">
        <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <h1 className="text-xl font-bold text-[#0B1733]">Sign in to checkout</h1>
          <p className="mt-2 text-sm text-[#64748B]">
            Please sign in with your Zendora customer account before completing checkout.
          </p>
          <Link
            href="/login?next=/checkout"
            className="mt-5 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white"
          >
            Sign In
          </Link>
        </div>
      </div>
    );
  }

  // Render Confirmation / Outcome Screen
  if (result) {
    const isFailure = result.outcome === "order_creation_failed";
    const isWarning =
      result.outcome === "duplicate_payment_occurred" ||
      result.outcome === "order_delayed" ||
      result.outcome === "refund_pending";

    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <div className="rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm sm:p-8">
          <div className="flex items-start gap-3">
            {isFailure || isWarning ? (
              <AlertTriangle
                className={`mt-0.5 h-7 w-7 flex-shrink-0 ${
                  isFailure ? "text-red-600" : "text-amber-600"
                }`}
              />
            ) : (
              <CheckCircle2 className="mt-0.5 h-7 w-7 flex-shrink-0 text-[#14B8A6]" />
            )}
            <div>
              <h1 className="text-2xl font-bold text-[#0B1733]">
                {result.order_created
                  ? result.outcome === "order_confirmed"
                    ? "Order Confirmed"
                    : "Checkout Processed"
                  : "Payment Captured — Order Missing"}
              </h1>
              <p className="mt-1 text-sm text-[#64748B]">{result.message}</p>
            </div>
          </div>

          <div className="mt-6 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-4 text-xs text-[#64748B]">
            <p className="font-semibold text-[#0B1733]">Simulated Payment Notice</p>
            <p className="mt-0.5">{result.mock_notice}</p>
            <p className="mt-1">Checkout Reference: {result.checkout_ref}</p>
          </div>

          {/* Payments recorded */}
          <div className="mt-6">
            <h2 className="text-sm font-bold text-[#0B1733]">
              Payment Records ({result.payments.length})
            </h2>
            <div className="mt-2 space-y-2">
              {result.payments.map((pay) => (
                <div
                  key={pay.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#D8DEE8] p-3 text-sm"
                >
                  <div>
                    <p className="font-semibold text-[#0B1733]">{pay.payment_ref}</p>
                    <p className="text-xs text-[#64748B]">
                      {pay.payment_method.replace("mock_", "").toUpperCase()} · Status: {pay.status} (Simulated)
                      {pay.order_id ? " · Linked to order" : " · No order linked"}
                    </p>
                  </div>
                  <span className="font-bold text-[#0B1733]">
                    {formatINR(pay.amount)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Order details if created */}
          {result.order && (
            <div className="mt-6 rounded-xl border border-[#D8DEE8] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-xs text-[#64748B]">Order Number</p>
                  <p className="text-base font-bold text-[#0B1733]">
                    {result.order.order_number}
                  </p>
                </div>
                <span className="rounded-full bg-[#F3F6FA] px-3 py-1 text-xs font-semibold capitalize text-[#0B1733]">
                  {result.order.status}
                </span>
              </div>
              {result.order.delivery && (
                <p className="mt-2 text-xs text-[#64748B]">
                  Tracking:{" "}
                  <span className="font-semibold text-[#0B1733]">
                    {result.order.delivery.tracking_number}
                  </span>{" "}
                  · Status:{" "}
                  <span className="font-semibold text-[#0B1733]">
                    {result.order.delivery.status}
                  </span>
                  {result.order.delivery.delay_reason &&
                    ` (${result.order.delivery.delay_reason})`}
                </p>
              )}
            </div>
          )}

          {/* Refund details if created */}
          {result.refund && (
            <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm">
              <p className="font-semibold text-[#0B1733]">
                Simulated Refund Record: {result.refund.refund_ref}
              </p>
              <p className="mt-1 text-xs text-[#64748B]">
                Amount: {formatINR(result.refund.amount)} · Status: {result.refund.status}
              </p>
            </div>
          )}

          <div className="mt-7 flex flex-wrap gap-3">
            {result.order && (
              <Link
                href={`/orders/${result.order.id}`}
                className="inline-flex items-center gap-2 rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#0D9488]"
              >
                <Package className="h-4 w-4" />
                Track Order
              </Link>
            )}
            <Link
              href="/orders"
              className="rounded-lg bg-[#0B1733] px-5 py-2.5 text-sm font-semibold text-white hover:bg-slate-800"
            >
              View Orders &amp; Payments
            </Link>
            <Link
              href="/helpdesk"
              className="rounded-lg border border-[#14B8A6] bg-teal-50 px-5 py-2.5 text-sm font-semibold text-[#0D9488] hover:bg-teal-100"
            >
              Need Help? Open Helpdesk
            </Link>
            <Link
              href="/"
              className="rounded-lg border border-[#D8DEE8] px-5 py-2.5 text-sm font-semibold text-[#0B1733] hover:bg-[#F3F6FA]"
            >
              Continue Shopping
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const items = cart?.items ?? [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <h1 className="text-2xl font-bold text-[#0B1733]">Checkout</h1>
      <p className="mt-1 text-sm text-[#64748B]">
        Confirm your delivery address and complete your simulated payment.
      </p>

      <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-teal-200 bg-teal-50 p-4 text-xs text-[#0B1733]">
        <Info className="mt-0.5 h-4 w-4 flex-shrink-0 text-[#0D9488]" />
        <div>
          <span className="font-semibold">Simulated Payment Notice:</span> Payments on Zendora are simulated — no real card or bank account is charged.
        </div>
      </div>

      {items.length === 0 ? (
        <div className="mt-8 rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <p className="text-base font-semibold text-[#0B1733]">Your cart is empty</p>
          <Link
            href="/"
            className="mt-4 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white"
          >
            Add Products First
          </Link>
        </div>
      ) : (
        <form onSubmit={handleCheckout} className="mt-8 grid gap-8 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-8">
            {/* Shipping Address */}
            <div className="rounded-xl border border-[#D8DEE8] bg-white p-6 shadow-sm">
              <h2 className="text-base font-bold text-[#0B1733]">1. Shipping Address</h2>
              <textarea
                required
                rows={3}
                value={shippingAddress}
                onChange={(e) => setShippingAddress(e.target.value)}
                className="mt-3 w-full rounded-lg border border-[#D8DEE8] p-3 text-sm focus:border-[#14B8A6] focus:outline-none"
              />
            </div>

            {/* Mock Payment Method */}
            <div className="rounded-xl border border-[#D8DEE8] bg-white p-6 shadow-sm">
              <h2 className="flex items-center gap-2 text-base font-bold text-[#0B1733]">
                <CreditCard className="h-4 w-4 text-[#14B8A6]" />
                2. Payment Method (Simulated)
              </h2>
              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                {PAYMENT_METHODS.map((pm) => (
                  <label
                    key={pm.code}
                    className={`cursor-pointer rounded-xl border p-3.5 transition-colors ${
                      paymentMethod === pm.code
                        ? "border-[#14B8A6] bg-teal-50/50"
                        : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                    }`}
                  >
                    <input
                      type="radio"
                      name="payment_method"
                      value={pm.code}
                      checked={paymentMethod === pm.code}
                      onChange={() => setPaymentMethod(pm.code)}
                      className="sr-only"
                    />
                    <p className="text-sm font-semibold text-[#0B1733]">{pm.label}</p>
                    <p className="mt-0.5 text-xs text-[#64748B]">{pm.hint}</p>
                  </label>
                ))}
              </div>
            </div>

            {/* Hidden Demo Mode: only shown when explicitly opened via /checkout?demo=1 */}
            {isDemoMode && (
              <div className="rounded-xl border border-dashed border-[#0B1733]/30 bg-[#F3F6FA] p-5">
                <p className="text-xs font-bold uppercase tracking-wide text-[#0B1733]">
                  Presenter Simulation Controls (?demo=1)
                </p>
                <div className="mt-3 space-y-2">
                  {(scenariosList.length > 0
                    ? scenariosList
                    : [
                        {
                          code: "scenario_a" as DemoScenarioCode,
                          title: "Scenario A — Normal Shopping",
                          description: "Payment succeeds and order is confirmed.",
                        },
                        {
                          code: "scenario_b" as DemoScenarioCode,
                          title: "Scenario B — Payment Succeeded, Order Missing",
                          description: "Payment succeeds, order creation fails.",
                        },
                        {
                          code: "scenario_c" as DemoScenarioCode,
                          title: "Scenario C — Duplicate Payment",
                          description: "Two succeeded payments for one checkout.",
                        },
                        {
                          code: "scenario_d" as DemoScenarioCode,
                          title: "Scenario D — Delivery Delay",
                          description: "Order created with delayed shipment status.",
                        },
                        {
                          code: "scenario_e" as DemoScenarioCode,
                          title: "Scenario E — Refund Pending",
                          description: "Order cancelled and simulated refund pending.",
                        },
                      ]
                  ).map((s) => (
                    <label
                      key={s.code}
                      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition-colors ${
                        scenario === s.code
                          ? "border-[#0B1733] bg-white"
                          : "border-[#D8DEE8] bg-white/70 hover:bg-white"
                      }`}
                    >
                      <input
                        type="radio"
                        name="demo_scenario"
                        value={s.code}
                        checked={scenario === s.code}
                        onChange={() => setScenario(s.code)}
                        className="mt-1 accent-[#14B8A6]"
                      />
                      <div>
                        <p className="text-sm font-semibold text-[#0B1733]">{s.title}</p>
                        <p className="text-xs text-[#64748B]">{s.description}</p>
                      </div>
                    </label>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Summary Sidebar */}
          <div className="lg:col-span-4">
            <div className="sticky top-24 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-6">
              <h2 className="text-lg font-bold text-[#0B1733]">Order Summary</h2>
              <div className="mt-4 space-y-2 border-b border-[#D8DEE8] pb-4 text-sm">
                {items.map((item) => (
                  <div key={item.id} className="flex justify-between gap-2 text-[#64748B]">
                    <span className="truncate">
                      {item.name} × {item.quantity}
                    </span>
                    <span className="font-medium text-[#0B1733]">
                      {formatINR(item.subtotal)}
                    </span>
                  </div>
                ))}
              </div>

              <div className="mt-4 flex justify-between text-base font-bold text-[#0B1733]">
                <span>Total</span>
                <span>{formatINR(cart?.total_amount ?? 0)}</span>
              </div>

              {error && (
                <div className="mt-4 rounded-lg bg-red-50 p-3 text-xs text-red-700">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="mt-6 w-full rounded-lg bg-[#14B8A6] py-3 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
              >
                {submitting
                  ? "Processing Payment..."
                  : `Pay ${formatINR(cart?.total_amount ?? 0)} (Simulated)`}
              </button>
            </div>
          </div>
        </form>
      )}
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-5xl px-4 py-12 text-sm text-[#64748B]">
          Loading checkout...
        </div>
      }
    >
      <CheckoutContent />
    </Suspense>
  );
}
