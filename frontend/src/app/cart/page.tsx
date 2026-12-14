"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Minus,
  Plus,
  ShoppingCart,
  Trash2,
} from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import {
  formatINR,
  removeCartItem,
  updateCartItemQty,
  validateCartBackend,
} from "@/lib/api";

export default function CartPage() {
  const { token, cart, isHydrated, setCartState } = useZendora();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [validating, setValidating] = useState(false);
  const [validationNotice, setValidationNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleQtyChange(itemId: string, nextQty: number) {
    if (!token || nextQty < 1) return;
    setError(null);
    setBusyId(itemId);
    try {
      const updated = await updateCartItemQty(token, itemId, nextQty);
      setCartState(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update quantity.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRemove(itemId: string) {
    if (!token) return;
    setError(null);
    setBusyId(itemId);
    try {
      const updated = await removeCartItem(token, itemId);
      setCartState(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove item.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleValidate() {
    if (!token) return;
    setError(null);
    setValidating(true);
    try {
      const result = await validateCartBackend(token);
      setCartState(result);
      setValidationNotice(
        result.valid
          ? "Cart verified: all items are in stock and ready for checkout."
          : `Validation issues: ${result.issues.join(", ")}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation failed.");
    } finally {
      setValidating(false);
    }
  }

  if (!isHydrated) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-12 text-sm text-[#64748B]">
        Loading cart...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-14 sm:px-6">
        <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <ShoppingCart className="mx-auto h-10 w-10 text-[#0B1733]" />
          <h1 className="mt-4 text-xl font-bold text-[#0B1733]">
            Sign in to view your cart
          </h1>
          <p className="mt-2 text-sm text-[#64748B]">
            Sign in to keep your saved items synced across sessions.
          </p>
          <Link
            href="/login?next=/cart"
            className="mt-5 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#0D9488]"
          >
            Sign in to Continue
          </Link>
        </div>
      </div>
    );
  }

  const items = cart?.items ?? [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#0B1733]">Your Shopping Cart</h1>
          <p className="text-sm text-[#64748B]">
            Review your items and confirm availability before checkout.
          </p>
        </div>
        <button
          type="button"
          onClick={handleValidate}
          disabled={validating}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-white px-4 py-2 text-xs font-semibold text-[#0B1733] hover:bg-[#F3F6FA] disabled:opacity-50"
        >
          <CheckCircle2 className="h-4 w-4 text-[#14B8A6]" />
          {validating ? "Validating..." : "Validate Cart"}
        </button>
      </div>

      {error && (
        <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {validationNotice && (
        <div className="mt-4 rounded-xl border border-teal-200 bg-teal-50 p-3 text-sm text-[#0B1733]">
          {validationNotice}
        </div>
      )}

      {items.length === 0 ? (
        <div className="mt-8 rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-10 text-center">
          <p className="text-base font-semibold text-[#0B1733]">Your cart is empty</p>
          <p className="mt-1 text-sm text-[#64748B]">
            Add headphones, smart watches, or accessories to start shopping.
          </p>
          <Link
            href="/"
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#0D9488]"
          >
            Browse Products
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      ) : (
        <div className="mt-8 grid gap-8 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-8">
            {items.map((item) => (
              <div
                key={item.id}
                className="flex flex-col gap-4 rounded-xl border border-[#D8DEE8] bg-white p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-center gap-4">
                  <div className="h-20 w-20 flex-shrink-0 overflow-hidden rounded-lg bg-[#F3F6FA]">
                    {item.image_url && (
                      <img
                        src={item.image_url}
                        alt={item.name}
                        className="h-full w-full object-cover"
                      />
                    )}
                  </div>
                  <div>
                    <Link
                      href={`/products/${item.slug}`}
                      className="text-base font-semibold text-[#0B1733] hover:text-[#14B8A6]"
                    >
                      {item.name}
                    </Link>
                    <p className="text-xs text-[#64748B]">
                      {formatINR(item.unit_price)} each · {item.stock_quantity} in stock
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-4 sm:justify-end">
                  <div className="flex items-center rounded-lg border border-[#D8DEE8]">
                    <button
                      type="button"
                      disabled={busyId === item.id || item.quantity <= 1}
                      onClick={() => handleQtyChange(item.id, item.quantity - 1)}
                      className="p-2 text-[#0B1733] hover:bg-[#F3F6FA] disabled:opacity-40"
                    >
                      <Minus className="h-3.5 w-3.5" />
                    </button>
                    <span className="w-8 text-center text-sm font-semibold">
                      {item.quantity}
                    </span>
                    <button
                      type="button"
                      disabled={busyId === item.id || item.quantity >= item.stock_quantity}
                      onClick={() => handleQtyChange(item.id, item.quantity + 1)}
                      className="p-2 text-[#0B1733] hover:bg-[#F3F6FA] disabled:opacity-40"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <span className="w-24 text-right text-sm font-bold text-[#0B1733]">
                    {formatINR(item.subtotal)}
                  </span>

                  <button
                    type="button"
                    disabled={busyId === item.id}
                    onClick={() => handleRemove(item.id)}
                    title="Remove item"
                    className="rounded-lg p-2 text-[#64748B] hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="lg:col-span-4">
            <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-6">
              <h2 className="text-lg font-bold text-[#0B1733]">Order Summary</h2>
              <div className="mt-4 space-y-2 border-b border-[#D8DEE8] pb-4 text-sm">
                <div className="flex justify-between text-[#64748B]">
                  <span>Items ({cart?.item_count ?? 0})</span>
                  <span>{formatINR(cart?.total_amount ?? 0)}</span>
                </div>
                <div className="flex justify-between text-[#64748B]">
                  <span>Shipping</span>
                  <span className="font-medium text-[#14B8A6]">Free</span>
                </div>
              </div>
              <div className="mt-4 flex justify-between text-base font-bold text-[#0B1733]">
                <span>Total</span>
                <span>{formatINR(cart?.total_amount ?? 0)}</span>
              </div>
              <Link
                href="/checkout"
                className="mt-6 flex w-full items-center justify-center gap-2 rounded-lg bg-[#14B8A6] py-3 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488]"
              >
                Proceed to Checkout
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
