"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function Footer() {
  const pathname = usePathname();

  if (pathname?.startsWith("/admin")) {
    return (
      <footer className="mt-12 border-t border-[#D8DEE8] bg-[#F3F6FA]">
        <div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 py-6 text-xs text-[#64748B] sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p className="font-semibold text-[#0B1733]">
            Zendora Internal Support &amp; AI Operations
          </p>
          <p>Protected Admin Console · Customer visibility safeguards enforced</p>
        </div>
      </footer>
    );
  }

  return (
    <footer className="mt-16 border-t border-[#D8DEE8] bg-[#F3F6FA]">
      <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-8 text-sm text-[#64748B] sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div>
          <p className="font-semibold text-[#0B1733]">Zendora</p>
          <p className="mt-0.5 text-xs">
            Simulated payment &amp; refund mode — no real financial transactions occur.
          </p>
        </div>
        <div className="flex items-center gap-5 text-xs font-medium">
          <Link href="/" className="hover:text-[#0B1733]">
            Catalog
          </Link>
          <Link href="/cart" className="hover:text-[#0B1733]">
            Cart
          </Link>
          <Link href="/orders" className="hover:text-[#0B1733]">
            Orders &amp; Tracking
          </Link>
          <Link href="/helpdesk" className="hover:text-[#0B1733]">
            Helpdesk
          </Link>
        </div>
      </div>
    </footer>
  );
}
