"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Check, Minus, Plus, ShoppingCart } from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import { fetchProductDetail, formatINR } from "@/lib/api";
import type { Product } from "@/lib/types";

export default function ProductDetailPage() {
  const params = useParams<{ slug: string }>();
  const router = useRouter();
  const { token, addToCart } = useZendora();

  const [product, setProduct] = useState<Product | null>(null);
  const [quantity, setQuantity] = useState<number>(1);
  const [loading, setLoading] = useState<boolean>(true);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [addedMessage, setAddedMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!params?.slug) return;
    setLoading(true);
    fetchProductDetail(params.slug)
      .then(setProduct)
      .catch((err) => setError(err instanceof Error ? err.message : "Product not found"))
      .finally(() => setLoading(false));
  }, [params?.slug]);

  async function handleAdd(goToCheckout = false) {
    if (!product) return;
    setError(null);
    if (!token) {
      router.push(`/login?next=${encodeURIComponent(`/products/${product.slug}`)}`);
      return;
    }
    setSubmitting(true);
    try {
      await addToCart(product.id, quantity);
      if (goToCheckout) {
        router.push("/checkout");
        return;
      }
      setAddedMessage(`Added ${quantity} × ${product.name} to your cart.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add to cart.");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6">
        <div className="h-96 animate-pulse rounded-xl border border-[#D8DEE8] bg-[#F3F6FA]" />
      </div>
    );
  }

  if (!product) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <div className="rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <p className="text-lg font-semibold text-[#0B1733]">
            {error || "Product not found"}
          </p>
          <Link
            href="/"
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[#0B1733] px-4 py-2 text-sm font-semibold text-white"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Catalog
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-[#64748B] hover:text-[#0B1733]"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Catalog
      </Link>

      <div className="mt-6 grid gap-8 rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm lg:grid-cols-12 lg:p-8">
        <div className="overflow-hidden rounded-xl bg-[#F3F6FA] lg:col-span-6">
          {product.image_url ? (
            <img
              src={product.image_url}
              alt={product.name}
              className="aspect-[4/3] w-full object-cover"
            />
          ) : (
            <div className="flex aspect-[4/3] items-center justify-center text-sm text-[#64748B]">
              No image available
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between lg:col-span-6">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-[#F3F6FA] px-3 py-1 text-xs font-semibold text-[#0B1733]">
                {product.category_name || "Zendora Tech"}
              </span>
              <span className="text-xs text-[#64748B]">SKU: {product.sku}</span>
            </div>

            <h1 className="mt-3 text-2xl font-bold text-[#0B1733] sm:text-3xl">
              {product.name}
            </h1>

            <p className="mt-4 text-3xl font-bold text-[#0B1733]">
              {formatINR(product.price)}
            </p>
            <p className="mt-1 text-xs font-medium text-[#14B8A6]">
              {product.stock_quantity > 0
                ? `${product.stock_quantity} units available for dispatch`
                : "Currently out of stock"}
            </p>

            <p className="mt-5 text-sm leading-relaxed text-[#64748B]">
              {product.description}
            </p>
          </div>

          <div className="mt-8 border-t border-[#D8DEE8] pt-6">
            <div className="flex items-center gap-4">
              <span className="text-sm font-medium text-[#0B1733]">Quantity</span>
              <div className="flex items-center rounded-lg border border-[#D8DEE8]">
                <button
                  type="button"
                  onClick={() => setQuantity((q) => Math.max(1, q - 1))}
                  className="p-2 text-[#0B1733] hover:bg-[#F3F6FA]"
                >
                  <Minus className="h-4 w-4" />
                </button>
                <span className="w-10 text-center text-sm font-semibold">{quantity}</span>
                <button
                  type="button"
                  onClick={() =>
                    setQuantity((q) => Math.min(Math.max(1, product.stock_quantity), q + 1))
                  }
                  className="p-2 text-[#0B1733] hover:bg-[#F3F6FA]"
                >
                  <Plus className="h-4 w-4" />
                </button>
              </div>
            </div>

            {error && (
              <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">
                {error}
              </p>
            )}
            {addedMessage && (
              <div className="mt-3 flex items-center justify-between rounded-lg border border-teal-200 bg-teal-50 px-3 py-2 text-xs text-[#0B1733]">
                <span className="flex items-center gap-1.5 font-medium">
                  <Check className="h-4 w-4 text-[#14B8A6]" />
                  {addedMessage}
                </span>
                <Link href="/cart" className="font-semibold text-[#0D9488] underline">
                  View Cart
                </Link>
              </div>
            )}

            <div className="mt-5 flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => handleAdd(false)}
                disabled={submitting || product.stock_quantity <= 0}
                className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-[#14B8A6] px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
              >
                <ShoppingCart className="h-4 w-4" />
                {submitting ? "Adding..." : "Add to Cart"}
              </button>
              <button
                type="button"
                onClick={() => handleAdd(true)}
                disabled={submitting || product.stock_quantity <= 0}
                className="flex-1 rounded-lg bg-[#0B1733] px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-50"
              >
                Buy Now
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
