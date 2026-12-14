"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, ShoppingCart } from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import { formatINR } from "@/lib/api";
import type { Product } from "@/lib/types";

export function ProductCard({ product }: { product: Product }) {
  const router = useRouter();
  const { token, addToCart } = useZendora();
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAddToCart() {
    setError(null);
    if (!token) {
      router.push(`/login?next=${encodeURIComponent(`/products/${product.slug}`)}`);
      return;
    }
    setAdding(true);
    try {
      await addToCart(product.id, 1);
      setAdded(true);
      setTimeout(() => setAdded(false), 1800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add item");
    } finally {
      setAdding(false);
    }
  }

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-[#D8DEE8] bg-white shadow-sm transition-shadow hover:shadow-md">
      <Link href={`/products/${product.slug}`} className="block bg-[#F3F6FA]">
        <div className="aspect-[4/3] w-full overflow-hidden">
          {product.image_url ? (
            <img
              src={product.image_url}
              alt={product.name}
              className="h-full w-full object-cover transition-transform duration-300 hover:scale-105"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center text-sm text-[#64748B]">
              No image
            </div>
          )}
        </div>
      </Link>

      <div className="flex flex-1 flex-col p-4">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="rounded-full bg-[#F3F6FA] px-2.5 py-0.5 text-xs font-medium text-[#64748B]">
            {product.category_name || "Electronics"}
          </span>
          <span className="text-xs text-[#64748B]">
            {product.stock_quantity > 0 ? `${product.stock_quantity} in stock` : "Out of stock"}
          </span>
        </div>

        <Link
          href={`/products/${product.slug}`}
          className="text-base font-semibold text-[#0B1733] hover:text-[#14B8A6]"
        >
          {product.name}
        </Link>

        <p className="mt-1 line-clamp-2 flex-1 text-sm text-[#64748B]">
          {product.description}
        </p>

        {error && <p className="mt-2 text-xs text-red-600">{error}</p>}

        <div className="mt-4 flex items-center justify-between gap-3 border-t border-[#D8DEE8] pt-3">
          <span className="text-lg font-bold text-[#0B1733]">
            {formatINR(product.price)}
          </span>

          <div className="flex items-center gap-2">
            <Link
              href={`/products/${product.slug}`}
              className="rounded-lg border border-[#D8DEE8] px-3 py-1.5 text-xs font-semibold text-[#0B1733] transition-colors hover:bg-[#F3F6FA]"
            >
              Details
            </Link>
            <button
              type="button"
              onClick={handleAddToCart}
              disabled={adding || product.stock_quantity <= 0}
              className="flex items-center gap-1.5 rounded-lg bg-[#14B8A6] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {added ? (
                <>
                  <Check className="h-3.5 w-3.5" />
                  Added
                </>
              ) : (
                <>
                  <ShoppingCart className="h-3.5 w-3.5" />
                  {adding ? "Adding..." : "Add"}
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
