"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, Search, ShieldCheck, Truck, Zap } from "lucide-react";
import { ProductCard } from "@/components/ProductCard";
import {
  SERVICE_RECOVERED_EVENT,
  fetchCategories,
  fetchProducts,
} from "@/lib/api";
import type { Category, Product } from "@/lib/types";

function StorefrontContent() {
  const searchParams = useSearchParams();
  const urlSearch = searchParams.get("search") || "";

  const [categories, setCategories] = useState<Category[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [selectedCategory, setSelectedCategory] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>(urlSearch);
  const [inStockOnly, setInStockOnly] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    setSearchQuery(urlSearch);
  }, [urlSearch]);

  useEffect(() => {
    function onRecovered() {
      setReloadTick((n) => n + 1);
    }
    window.addEventListener(SERVICE_RECOVERED_EVENT, onRecovered);
    return () => window.removeEventListener(SERVICE_RECOVERED_EVENT, onRecovered);
  }, []);

  useEffect(() => {
    void fetchCategories()
      .then(setCategories)
      .catch(() => {
        /* handled by product fetch error banner */
      });
  }, [reloadTick]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchProducts({
      category: selectedCategory || undefined,
      search: searchQuery.trim() || undefined,
      inStock: inStockOnly,
    })
      .then((list) => {
        if (active) setProducts(list);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load products.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedCategory, searchQuery, inStockOnly, reloadTick]);

  return (
    <div>
      {/* Hero Section */}
      <section className="border-b border-[#D8DEE8] bg-[#0B1733] text-white">
        <div className="mx-auto grid max-w-7xl gap-8 px-4 py-12 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-16">
          <div className="lg:col-span-7">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-[#14B8A6]">
              <Zap className="h-3.5 w-3.5" />
              Zendora Smart Electronics &amp; Everyday Tech
            </span>
            <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl lg:text-5xl">
              Reliable tech, transparent orders, instant peace of mind.
            </h1>
            <p className="mt-4 max-w-2xl text-base text-slate-300">
              Shop wireless audio, smart watches, fast chargers, and desk essentials with
              live stock checks, real-time tracking, and integrated Zendora support.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <a
                href="#catalog"
                className="inline-flex items-center gap-2 rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-[#0B1733] transition-colors hover:bg-[#0D9488] hover:text-white"
              >
                Browse Products
                <ArrowRight className="h-4 w-4" />
              </a>
              <Link
                href="/orders"
                className="inline-flex items-center gap-2 rounded-lg border border-white/20 bg-white/5 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-white/10"
              >
                Track Your Orders
              </Link>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:col-span-5">
            <div className="rounded-xl border border-white/10 bg-white/5 p-4">
              <Truck className="h-5 w-5 text-[#14B8A6]" />
              <h2 className="mt-2.5 text-sm font-semibold">Live Order Tracking</h2>
              <p className="mt-1 text-xs text-slate-300">
                Follow every shipment milestone from dispatch to doorstep delivery.
              </p>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-4">
              <ShieldCheck className="h-5 w-5 text-[#14B8A6]" />
              <h2 className="mt-2.5 text-sm font-semibold">Protected Payments &amp; Refunds</h2>
              <p className="mt-1 text-xs text-slate-300">
                Clear payment records, fast cancellations, and reliable support care.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Catalog Controls & Grid */}
      <section id="catalog" className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="text-2xl font-bold text-[#0B1733]">Product Catalog</h2>
            <p className="text-sm text-[#64748B]">
              Explore wireless audio, wearables, chargers, and desk gear with live stock availability.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="relative min-w-[230px]">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter catalog..."
                className="w-full rounded-lg border border-[#D8DEE8] bg-white py-2 pl-9 pr-3 text-sm text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
              />
            </div>

            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-2 text-xs font-medium text-[#0B1733]">
              <input
                type="checkbox"
                checked={inStockOnly}
                onChange={(e) => setInStockOnly(e.target.checked)}
                className="accent-[#14B8A6]"
              />
              In stock only
            </label>
          </div>
        </div>

        {/* Category Pills */}
        <div className="mt-5 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setSelectedCategory("")}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ${
              selectedCategory === ""
                ? "bg-[#0B1733] text-white"
                : "border border-[#D8DEE8] bg-[#F3F6FA] text-[#0B1733] hover:border-[#14B8A6]"
            }`}
          >
            All Categories
          </button>
          {categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => setSelectedCategory(cat.slug)}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ${
                selectedCategory === cat.slug
                  ? "bg-[#14B8A6] text-white"
                  : "border border-[#D8DEE8] bg-[#F3F6FA] text-[#0B1733] hover:border-[#14B8A6]"
              }`}
            >
              {cat.name}
            </button>
          ))}
        </div>

        {/* Error / Loading / Grid */}
        {error && (
          <div className="mt-6 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {[1, 2, 3, 4].map((skeleton) => (
              <div
                key={skeleton}
                className="h-80 animate-pulse rounded-xl border border-[#D8DEE8] bg-[#F3F6FA]"
              />
            ))}
          </div>
        ) : products.length === 0 ? (
          <div className="mt-8 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-10 text-center">
            <p className="text-base font-semibold text-[#0B1733]">No products matched</p>
            <p className="mt-1 text-sm text-[#64748B]">
              Try clearing your search or switching categories.
            </p>
          </div>
        ) : (
          <div className="mt-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {products.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

export default function HomePage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-7xl px-4 py-12 text-sm text-[#64748B]">
          Loading Zendora storefront...
        </div>
      }
    >
      <StorefrontContent />
    </Suspense>
  );
}
