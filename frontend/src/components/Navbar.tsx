"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  LifeBuoy,
  LogOut,
  Package,
  Search,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  User,
} from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, cart, logout } = useZendora();
  const [searchInput, setSearchInput] = useState("");

  if (pathname?.startsWith("/admin")) {
    return (
      <header className="sticky top-0 z-40 border-b border-white/10 bg-[#0B1733] text-white shadow-sm">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              href="/admin"
              className="flex items-center gap-2 text-lg font-bold tracking-tight"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#14B8A6] text-[#0B1733]">
                <ShieldCheck className="h-4 w-4 stroke-[2.5]" />
              </span>
              <span>Zendora</span>
            </Link>
            <span className="rounded-full border border-[#14B8A6]/40 bg-[#14B8A6]/15 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#5EEAD4]">
              Internal Operations Console
            </span>
          </div>
          <Link
            href="/"
            className="rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-[#14B8A6] hover:text-white"
          >
            Customer Storefront
          </Link>
        </div>
      </header>
    );
  }

  const itemCount = cart?.item_count ?? 0;

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    const q = searchInput.trim();
    router.push(q ? `/?search=${encodeURIComponent(q)}` : "/");
  }

  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-[#0B1733] text-white shadow-sm">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2 text-xl font-bold tracking-tight">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#14B8A6] text-[#0B1733]">
              <ShoppingBag className="h-4 w-4 stroke-[2.5]" />
            </span>
            <span>Zendora</span>
          </Link>

          <nav className="hidden items-center gap-1 md:flex">
            <Link
              href="/"
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname === "/"
                  ? "bg-white/10 text-[#14B8A6]"
                  : "text-white/80 hover:bg-white/5 hover:text-white"
              }`}
            >
              Shop
            </Link>
            <Link
              href="/orders"
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname.startsWith("/orders")
                  ? "bg-white/10 text-[#14B8A6]"
                  : "text-white/80 hover:bg-white/5 hover:text-white"
              }`}
            >
              <Package className="h-4 w-4" />
              Orders
            </Link>
            <Link
              href="/helpdesk"
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname.startsWith("/helpdesk")
                  ? "bg-white/10 text-[#14B8A6]"
                  : "text-white/80 hover:bg-white/5 hover:text-white"
              }`}
            >
              <LifeBuoy className="h-4 w-4" />
              Helpdesk
            </Link>
          </nav>
        </div>

        <form
          onSubmit={handleSearchSubmit}
          className="order-3 w-full sm:order-2 sm:w-auto sm:min-w-[260px] md:min-w-[320px]"
        >
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search headphones, watches, cables..."
              className="w-full rounded-lg border border-white/15 bg-white/10 py-1.5 pl-9 pr-3 text-sm text-white placeholder:text-slate-300 focus:border-[#14B8A6] focus:bg-white/15 focus:outline-none"
            />
          </div>
        </form>

        <div className="order-2 flex items-center gap-3 sm:order-3">
          <Link
            href="/helpdesk"
            className="flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/5 px-2.5 py-1.5 text-sm font-medium text-white transition-colors hover:border-[#14B8A6] hover:text-[#14B8A6] md:hidden"
            title="Helpdesk"
          >
            <LifeBuoy className="h-4 w-4" />
          </Link>
          <Link
            href="/cart"
            className="relative flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:border-[#14B8A6] hover:text-[#14B8A6]"
          >
            <ShoppingCart className="h-4 w-4" />
            <span>Cart</span>
            {itemCount > 0 && (
              <span className="ml-0.5 rounded-full bg-[#14B8A6] px-1.5 py-0.5 text-xs font-semibold text-[#0B1733]">
                {itemCount}
              </span>
            )}
          </Link>

          {user ? (
            <div className="flex items-center gap-2">
              <Link
                href="/orders"
                className="hidden items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-sm font-medium text-white sm:flex"
              >
                <User className="h-4 w-4 text-[#14B8A6]" />
                <span>{user.full_name.split(" ")[0]}</span>
              </Link>
              <button
                type="button"
                onClick={logout}
                title="Sign out"
                className="flex items-center gap-1 rounded-lg border border-white/15 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Sign out</span>
              </button>
            </div>
          ) : (
            <Link
              href="/login"
              className="rounded-lg bg-[#14B8A6] px-3.5 py-1.5 text-sm font-semibold text-[#0B1733] transition-colors hover:bg-[#0D9488] hover:text-white"
            >
              Sign in
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
