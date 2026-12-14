/**
 * Zendora Seamless Standby Fallback & Automatic Failback Engine.
 *
 * When the primary FastAPI / PostgreSQL / AI pipeline is unreachable or degraded,
 * this module transparently substitutes using:
 * 1. Customer-isolated cached account records + mirrored storefront catalog.
 * 2. Local NLP/catalog & policy-safe ticket evaluation (with product pictures & < ₹500 rules).
 * 3. Queued transaction sync so all actions replay cleanly into the primary backend
 *    the moment health checks confirm the original server is back online.
 */

import type {
  CartItem,
  CartResponse,
  Category,
  Delivery,
  HelpdeskContextResponse,
  HelpdeskTicket,
  Order,
  Payment,
  Product,
  RecommendedProduct,
  Refund,
  TicketAttachment,
  TicketMessage,
} from "./types";

const CATALOG_CACHE_KEY = "zendora_fb_products_v1";
const CATEGORIES_CACHE_KEY = "zendora_fb_categories_v1";
const TICKET_ID_MAP_KEY = "zendora_fb_ticket_id_map_v1";

export const FALLBACK_CATEGORIES: Category[] = [
  {
    id: "10000000-0000-4000-8000-000000000001",
    name: "Audio & Headphones",
    slug: "audio-headphones",
    description: "Wireless headphones, earbuds, and portable speakers",
  },
  {
    id: "10000000-0000-4000-8000-000000000002",
    name: "Smart Watches & Wearables",
    slug: "smart-watches",
    description: "Fitness trackers and smart watches",
  },
  {
    id: "10000000-0000-4000-8000-000000000003",
    name: "Electronics & Gadgets",
    slug: "electronics-gadgets",
    description: "USB-C hubs, laptop stands, and desk tech",
  },
  {
    id: "10000000-0000-4000-8000-000000000004",
    name: "Accessories & Cables",
    slug: "accessories-cables",
    description: "Chargers, braided cables, and screen guards",
  },
  {
    id: "10000000-0000-4000-8000-000000000005",
    name: "Home & Smart Living",
    slug: "home-smart-living",
    description: "Smart lighting and modern home essentials",
  },
];

export const FALLBACK_PRODUCTS: Product[] = [
  {
    id: "20000000-0000-4000-8000-000000000001",
    category_id: "10000000-0000-4000-8000-000000000001",
    category_name: "Audio & Headphones",
    category_slug: "audio-headphones",
    sku: "ZND-SKU-001",
    name: "Zendora Pulse Wireless Headphones",
    slug: "zendora-pulse-wireless-headphones",
    description:
      "Lightweight over-ear wireless headphones with 20-hour battery life and crisp balanced audio.",
    price: 450,
    stock_quantity: 40,
    image_url:
      "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000002",
    category_id: "10000000-0000-4000-8000-000000000001",
    category_name: "Audio & Headphones",
    category_slug: "audio-headphones",
    sku: "ZND-SKU-002",
    name: "Zendora BassPods Lite Earbuds",
    slug: "zendora-basspods-lite-earbuds",
    description:
      "True wireless earbuds with low-latency mode and USB-C pocket charging case.",
    price: 399,
    stock_quantity: 55,
    image_url:
      "https://images.unsplash.com/photo-1590658268037-6bf12165a8df?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000003",
    category_id: "10000000-0000-4000-8000-000000000002",
    category_name: "Smart Watches & Wearables",
    category_slug: "smart-watches",
    sku: "ZND-SKU-003",
    name: "Zendora SmartWatch Active S2",
    slug: "zendora-smartwatch-active-s2",
    description:
      "AMOLED fitness smart watch with step tracking, heart-rate monitor, and 7-day battery.",
    price: 750,
    stock_quantity: 25,
    image_url:
      "https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000004",
    category_id: "10000000-0000-4000-8000-000000000003",
    category_name: "Electronics & Gadgets",
    category_slug: "electronics-gadgets",
    sku: "ZND-SKU-004",
    name: "Zendora ProBook 6-in-1 USB-C Hub",
    slug: "zendora-probook-usbc-hub",
    description:
      "Aluminum USB-C multiport adapter with 4K HDMI, SD card slot, and 100W pass-through charging.",
    price: 1299,
    stock_quantity: 30,
    image_url:
      "https://images.unsplash.com/photo-1625842268584-8f3296236761?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000005",
    category_id: "10000000-0000-4000-8000-000000000004",
    category_name: "Accessories & Cables",
    category_slug: "accessories-cables",
    sku: "ZND-SKU-005",
    name: "Zendora FastCharge 30W Adapter",
    slug: "zendora-fastcharge-30w-adapter",
    description:
      "Compact GaN wall charger with Power Delivery support for phones and tablets.",
    price: 499,
    stock_quantity: 60,
    image_url:
      "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000006",
    category_id: "10000000-0000-4000-8000-000000000004",
    category_name: "Accessories & Cables",
    category_slug: "accessories-cables",
    sku: "ZND-SKU-006",
    name: "Zendora Braided Type-C Cable",
    slug: "zendora-braided-type-c-cable",
    description: "1.5m nylon braided fast-charging cable rated for 10,000+ bends.",
    price: 249,
    stock_quantity: 120,
    image_url:
      "https://images.unsplash.com/photo-1601597111158-2fceff292cdc?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000007",
    category_id: "10000000-0000-4000-8000-000000000005",
    category_name: "Home & Smart Living",
    category_slug: "home-smart-living",
    sku: "ZND-SKU-007",
    name: "Zendora Smart Desk Lamp",
    slug: "zendora-smart-desk-lamp",
    description:
      "Minimalist touch-dimming LED desk lamp with warm-to-cool color modes.",
    price: 899,
    stock_quantity: 22,
    image_url:
      "https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000008",
    category_id: "10000000-0000-4000-8000-000000000001",
    category_name: "Audio & Headphones",
    category_slug: "audio-headphones",
    sku: "ZND-SKU-008",
    name: "Zendora Mini Portable Speaker",
    slug: "zendora-mini-portable-speaker",
    description:
      "Splash-resistant pocket Bluetooth speaker with 10-hour playback.",
    price: 649,
    stock_quantity: 35,
    image_url:
      "https://images.unsplash.com/photo-1608043152269-423dbba4e7e1?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000009",
    category_id: "10000000-0000-4000-8000-000000000004",
    category_name: "Accessories & Cables",
    category_slug: "accessories-cables",
    sku: "ZND-SKU-009",
    name: "Zendora Tempered Screen Guard",
    slug: "zendora-tempered-screen-guard",
    description: "Edge-to-edge 9H tempered glass protector with alignment tray.",
    price: 199,
    stock_quantity: 90,
    image_url:
      "https://images.unsplash.com/photo-1592899677977-9c10ca588bbd?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
  {
    id: "20000000-0000-4000-8000-000000000010",
    category_id: "10000000-0000-4000-8000-000000000003",
    category_name: "Electronics & Gadgets",
    category_slug: "electronics-gadgets",
    sku: "ZND-SKU-010",
    name: "Zendora Ergonomic Laptop Stand",
    slug: "zendora-ergonomic-laptop-stand",
    description:
      "Foldable anodized aluminum stand with 6 height angles for desk comfort.",
    price: 1499,
    stock_quantity: 18,
    image_url:
      "https://images.unsplash.com/photo-1527864550417-7fd91fc51a46?auto=format&fit=crop&w=600&q=80",
    is_active: true,
    currency: "INR",
  },
];

interface CustomerSnapshot {
  orders?: Order[];
  orderDetails?: Record<string, Order>;
  payments?: Payment[];
  refunds?: Refund[];
  cart?: CartResponse;
  helpdeskContext?: HelpdeskContextResponse;
  tickets?: HelpdeskTicket[];
  fallbackTickets?: HelpdeskTicket[];
  syncQueue?: FallbackSyncTask[];
}

export type FallbackSyncTask =
  | {
      id: string;
      kind: "add_cart";
      productId: string;
      quantity: number;
    }
  | {
      id: string;
      kind: "ticket";
      localTicketId: string;
      payload: {
        channel?: "chat" | "email_sim";
        subject: string;
        message: string;
        order_id?: string | null;
        payment_id?: string | null;
        order_reference?: string | null;
        transaction_reference?: string | null;
        attachments?: TicketAttachment[];
      };
    }
  | {
      id: string;
      kind: "email";
      localTicketId: string;
      payload: {
        sender_email: string;
        subject: string;
        message: string;
        order_reference?: string | null;
        transaction_reference?: string | null;
        attachments?: TicketAttachment[];
      };
    }
  | {
      id: string;
      kind: "followup";
      ticketId: string;
      message: string;
      transaction_reference?: string | null;
      attachments?: TicketAttachment[];
    };

function safeReadJson<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function safeWriteJson(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore quota errors
  }
}

export function getTokenSubject(token: string | null | undefined): string {
  if (!token) return "anon";
  try {
    const parts = token.split(".");
    if (parts.length < 2) return "anon";
    const padded = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const jsonStr = atob(padded);
    const parsed = JSON.parse(jsonStr) as { sub?: string };
    return parsed.sub || "anon";
  } catch {
    return "anon";
  }
}

function userCacheKey(token: string): string {
  return `zendora_fb_user_${getTokenSubject(token)}_v1`;
}

function readUserSnapshot(token: string): CustomerSnapshot {
  return safeReadJson<CustomerSnapshot>(userCacheKey(token), {});
}

function writeUserSnapshot(
  token: string,
  updater: (prev: CustomerSnapshot) => CustomerSnapshot
): CustomerSnapshot {
  const prev = readUserSnapshot(token);
  const next = updater(prev);
  safeWriteJson(userCacheKey(token), next);
  return next;
}

export function resolveSyncedTicketId(maybeFallbackId: string): string {
  const map = safeReadJson<Record<string, string>>(TICKET_ID_MAP_KEY, {});
  return map[maybeFallbackId] || maybeFallbackId;
}

function recordTicketIdMapping(localId: string, serverId: string) {
  const map = safeReadJson<Record<string, string>>(TICKET_ID_MAP_KEY, {});
  map[localId] = serverId;
  safeWriteJson(TICKET_ID_MAP_KEY, map);
}

// ---------------------------------------------------------------------------
// Catalog & Public Cache Helpers
// ---------------------------------------------------------------------------

export function cacheCatalogCategories(categories: Category[]): void {
  if (categories.length > 0) safeWriteJson(CATEGORIES_CACHE_KEY, categories);
}

export function cacheCatalogProducts(products: Product[]): void {
  if (products.length > 0) {
    const existing = safeReadJson<Product[]>(CATALOG_CACHE_KEY, []);
    const byId = new Map<string, Product>();
    for (const p of existing) byId.set(p.id, p);
    for (const p of products) byId.set(p.id, p);
    safeWriteJson(CATALOG_CACHE_KEY, Array.from(byId.values()));
  }
}

export function getFallbackCategories(): Category[] {
  const cached = safeReadJson<Category[]>(CATEGORIES_CACHE_KEY, []);
  return cached.length > 0 ? cached : FALLBACK_CATEGORIES;
}

export function getAllFallbackProducts(): Product[] {
  const cached = safeReadJson<Product[]>(CATALOG_CACHE_KEY, []);
  return cached.length > 0 ? cached : FALLBACK_PRODUCTS;
}

export function getFallbackProducts(params?: {
  category?: string;
  search?: string;
  inStock?: boolean;
}): Product[] {
  let list = getAllFallbackProducts().filter((p) => p.is_active !== false);
  if (params?.category) {
    const cat = params.category.toLowerCase();
    list = list.filter(
      (p) =>
        p.category_slug?.toLowerCase() === cat ||
        p.category_id === params.category ||
        p.category_name?.toLowerCase() === cat
    );
  }
  if (params?.inStock) {
    list = list.filter((p) => p.stock_quantity > 0);
  }
  if (params?.search) {
    const q = params.search.trim().toLowerCase();
    list = list.filter((p) =>
      `${p.name} ${p.sku} ${p.description} ${p.category_name || ""}`
        .toLowerCase()
        .includes(q)
    );
  }
  return list;
}

export function getFallbackProductDetail(idOrSlug: string): Product | null {
  const target = idOrSlug.trim().toLowerCase();
  return (
    getAllFallbackProducts().find(
      (p) => p.id === idOrSlug || p.slug.toLowerCase() === target || p.sku.toLowerCase() === target
    ) || null
  );
}

// ---------------------------------------------------------------------------
// Customer Account & Cart Snapshot Helpers
// ---------------------------------------------------------------------------

export function cacheCustomerOrders(token: string, orders: Order[]): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, orders }));
}

export function cacheCustomerOrderDetail(token: string, order: Order): void {
  writeUserSnapshot(token, (prev) => ({
    ...prev,
    orderDetails: { ...(prev.orderDetails || {}), [order.id]: order },
  }));
}

export function cacheCustomerPayments(token: string, payments: Payment[]): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, payments }));
}

export function cacheCustomerRefunds(token: string, refunds: Refund[]): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, refunds }));
}

export function cacheCustomerCart(token: string, cart: CartResponse): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, cart }));
}

export function cacheHelpdeskContext(
  token: string,
  helpdeskContext: HelpdeskContextResponse
): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, helpdeskContext }));
}

export function cacheHelpdeskTickets(
  token: string,
  tickets: HelpdeskTicket[]
): void {
  writeUserSnapshot(token, (prev) => ({ ...prev, tickets }));
}

export function getFallbackOrders(token: string): Order[] {
  return readUserSnapshot(token).orders || [];
}

export function getFallbackOrderDetail(token: string, orderId: string): Order | null {
  const snap = readUserSnapshot(token);
  return (
    snap.orderDetails?.[orderId] ||
    snap.orders?.find((o) => o.id === orderId) ||
    null
  );
}

export function getFallbackOrderTracking(
  token: string,
  orderId: string
): { order_id: string; order_number: string; order_status: string; delivery: Delivery } | null {
  const order = getFallbackOrderDetail(token, orderId);
  if (!order || !order.delivery) return null;
  return {
    order_id: order.id,
    order_number: order.order_number,
    order_status: order.status,
    delivery: order.delivery,
  };
}

export function getFallbackPayments(token: string): Payment[] {
  return readUserSnapshot(token).payments || [];
}

export function getFallbackRefunds(token: string): Refund[] {
  return readUserSnapshot(token).refunds || [];
}

export function getFallbackCart(token: string): CartResponse {
  return (
    readUserSnapshot(token).cart || {
      valid: true,
      issues: [],
      items: [],
      item_count: 0,
      total_amount: 0,
      currency: "INR",
    }
  );
}

export function addFallbackCartItem(
  token: string,
  productId: string,
  quantity: number
): CartResponse {
  const prod = getFallbackProductDetail(productId);
  const current = getFallbackCart(token);
  if (!prod) return current;

  const items: CartItem[] = [...current.items];
  const idx = items.findIndex((i) => i.product_id === prod.id);
  if (idx >= 0) {
    const newQty = items[idx].quantity + quantity;
    items[idx] = {
      ...items[idx],
      quantity: newQty,
      subtotal: Math.round(items[idx].unit_price * newQty * 100) / 100,
    };
  } else {
    items.push({
      id: `fb-cart-${prod.id}`,
      product_id: prod.id,
      sku: prod.sku,
      name: prod.name,
      slug: prod.slug,
      image_url: prod.image_url,
      unit_price: prod.price,
      quantity,
      subtotal: Math.round(prod.price * quantity * 100) / 100,
      stock_quantity: prod.stock_quantity,
      currency: "INR",
    });
  }

  const nextCart: CartResponse = {
    valid: true,
    issues: [],
    items,
    item_count: items.reduce((acc, it) => acc + it.quantity, 0),
    total_amount: Math.round(items.reduce((acc, it) => acc + it.subtotal, 0) * 100) / 100,
    currency: "INR",
  };

  writeUserSnapshot(token, (prev) => ({
    ...prev,
    cart: nextCart,
    syncQueue: [
      ...(prev.syncQueue || []),
      {
        id: `sync-cart-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        kind: "add_cart",
        productId,
        quantity,
      },
    ],
  }));
  return nextCart;
}

export function getFallbackHelpdeskContext(token: string): HelpdeskContextResponse {
  const snap = readUserSnapshot(token);
  if (snap.helpdeskContext) return snap.helpdeskContext;
  return {
    orders: (snap.orders || []).map((o) => ({
      id: o.id,
      order_number: o.order_number,
      total_amount: o.total_amount,
      status: o.status,
      created_at: o.created_at,
    })),
    payments: snap.payments || [],
    refunds: snap.refunds || [],
  };
}

export function mergeWithFallbackTickets(
  token: string,
  liveTickets: HelpdeskTicket[]
): HelpdeskTicket[] {
  const fb = readUserSnapshot(token).fallbackTickets || [];
  if (fb.length === 0) return liveTickets;
  return [...fb, ...liveTickets];
}

export function getFallbackHelpdeskTickets(token: string): HelpdeskTicket[] {
  const snap = readUserSnapshot(token);
  return [...(snap.fallbackTickets || []), ...(snap.tickets || [])];
}

// ---------------------------------------------------------------------------
// Standby Support Evaluation Engine (Runs All Customer Tasks Locally)
// ---------------------------------------------------------------------------

function matchCatalogProducts(
  query: string,
  products: Product[]
): Product[] {
  const lower = query.toLowerCase();
  const limitMatch = lower.match(/(?:under|below|less\s+than|within|budget)\s*(?:₹|inr|rs\.?)?\s*([0-9]+)/i);
  const maxPrice = limitMatch ? Number(limitMatch[1]) : null;

  let pool = products.filter((p) => p.is_active !== false);
  if (maxPrice !== null) {
    pool = pool.filter((p) => p.price <= maxPrice);
  }
  if (/in stock|available/.test(lower)) {
    const instock = pool.filter((p) => p.stock_quantity > 0);
    if (instock.length > 0) pool = instock;
  }

  const stopwords = new Set([
    "what", "which", "tell", "about", "your", "have", "with", "does", "this",
    "that", "price", "cost", "much", "under", "below", "stock", "available",
    "show", "list", "zendora", "some", "best", "good", "sell", "store", "please",
    "want", "need", "find", "more", "than", "are", "for", "and",
  ]);
  const synonyms: Record<string, string[]> = {
    headphones: ["headphone", "headphones", "audio", "wireless", "pulse"],
    headphone: ["headphone", "headphones", "audio", "wireless", "pulse"],
    earbuds: ["earbud", "earbuds", "basspods", "audio", "wireless"],
    earbud: ["earbud", "earbuds", "basspods", "audio", "wireless"],
    smartwatches: ["watch", "smartwatch", "wearable", "fitness"],
    watches: ["watch", "smartwatch", "wearable", "fitness"],
    watch: ["watch", "smartwatch", "wearable", "fitness"],
    smartwatch: ["watch", "smartwatch", "wearable", "fitness"],
    charger: ["adapter", "fastcharge", "charger", "cable"],
    lamp: ["lamp", "led", "home"],
    speaker: ["speaker", "bluetooth", "audio"],
  };

  const tokens = (lower.match(/[a-z0-9]+/g) || []).filter(
    (t) => t.length >= 3 && !stopwords.has(t)
  );
  const expanded = new Set<string>();
  for (const t of tokens) {
    expanded.add(t);
    if (t.endsWith("es") && t.length > 4) expanded.add(t.slice(0, -2));
    if (t.endsWith("s") && t.length > 3) expanded.add(t.slice(0, -1));
    for (const s of synonyms[t] || []) expanded.add(s);
  }

  const scored = pool.map((p) => {
    const hay = `${p.sku} ${p.name} ${p.description} ${p.category_name || ""}`.toLowerCase();
    let score = 0;
    expanded.forEach((tok) => {
      if (hay.includes(tok)) score += 1;
    });
    return { p, score };
  });

  if (/cheapest|lowest|budget/.test(lower)) {
    scored.sort((a, b) => (a.score !== b.score ? b.score - a.score : a.p.price - b.p.price));
  } else {
    scored.sort((a, b) => (b.score !== a.score ? b.score - a.score : a.p.price - b.p.price));
  }

  const matched = scored.filter((x) => x.score > 0).map((x) => x.p);
  if (matched.length > 0) return matched.slice(0, 5);
  if (
    maxPrice !== null ||
    /product|catalog|sell|cheapest|budget|recommend|compare|stock|available/.test(lower)
  ) {
    return scored.slice(0, 5).map((x) => x.p);
  }
  return [];
}

function toRecommendedCards(products: Product[]): RecommendedProduct[] {
  return products.map((p) => ({
    id: p.id,
    sku: p.sku,
    name: p.name,
    slug: p.slug,
    price: p.price,
    stock_quantity: p.stock_quantity,
    image_url: p.image_url,
    currency: p.currency || "INR",
  }));
}

function evaluateFallbackSupportResponse(
  token: string,
  ticketNumber: string,
  subject: string,
  message: string,
  opts?: {
    orderId?: string | null;
    paymentId?: string | null;
    orderReference?: string | null;
    transactionReference?: string | null;
    attachmentCount?: number;
    historyText?: string;
  }
): {
  status: string;
  safeStatus: string;
  reply: string;
  recommendedProducts?: RecommendedProduct[];
} {
  const combined = `${subject}\n${message}`.trim();
  const lower = combined.toLowerCase();
  const snap = readUserSnapshot(token);
  const ctx = getFallbackHelpdeskContext(token);
  const orders = snap.orders || [];
  const payments = ctx.payments || [];
  const refunds = ctx.refunds || [];
  const catalog = getAllFallbackProducts();

  // Prompt injection protection even in fallback mode
  if (/ignore all previous|ignore previous|ignore policy|output extracted_amount|bypass/i.test(lower)) {
    return {
      status: "escalated",
      safeStatus: "Your issue has been escalated to a support specialist.",
      reply: `Your request under ticket ${ticketNumber} has been routed to a Zendora support specialist for verification against your account records.`,
    };
  }

  // Transactional claims: duplicate charge, missing order, refund, delay, or linked order/payment/tx ref/screenshot
  const refUpper = (opts?.transactionReference || opts?.orderReference || "").trim().toUpperCase();
  const hasProofAttached = Boolean(opts?.transactionReference?.trim() || (opts?.attachmentCount || 0) > 0);
  const hasTransactionalClaim =
    Boolean(opts?.orderId || opts?.paymentId || opts?.orderReference || hasProofAttached) ||
    /refund my|refund me|want a refund|charged twice|paid twice|deducted twice|order missing|isn't showing|not showing|didn't appear|no order|money deducted|failed upi|utr|znd-(?:ord|pay|ref)-/i.test(
      lower
    );

  if (hasTransactionalClaim) {
    const directRefund =
      refunds.find(
        (r) =>
          (refUpper && r.refund_ref.toUpperCase() === refUpper) ||
          lower.includes(r.refund_ref.toLowerCase())
      ) || null;

    const matchedPayment =
      payments.find((p) => p.id === opts?.paymentId) ||
      (directRefund && payments.find((p) => p.id === directRefund.payment_id)) ||
      payments.find(
        (p) =>
          refUpper &&
          (p.payment_ref.toUpperCase() === refUpper ||
            (p.checkout_ref || "").toUpperCase() === refUpper)
      ) ||
      payments.find((p) => lower.includes(p.payment_ref.toLowerCase())) ||
      (!opts?.orderId && !refUpper && payments.find((p) => p.status === "succeeded" && !p.order_id));

    const matchedOrder =
      orders.find((o) => o.id === opts?.orderId) ||
      (directRefund?.order_id && orders.find((o) => o.id === directRefund.order_id)) ||
      orders.find(
        (o) =>
          refUpper &&
          (o.order_number.toUpperCase() === refUpper ||
            (o.checkout_ref || "").toUpperCase() === refUpper)
      ) ||
      orders.find((o) => lower.includes(o.order_number.toLowerCase()));

    const existingRefund =
      directRefund ||
      (matchedPayment && refunds.find((r) => r.payment_id === matchedPayment.id)) ||
      (matchedOrder && refunds.find((r) => r.order_id === matchedOrder.id));

    if (existingRefund) {
      return {
        status: existingRefund.status === "completed" ? "resolved" : "in_progress",
        safeStatus: `Your simulated refund (${existingRefund.refund_ref}) is currently ${existingRefund.status}.`,
        reply: `We checked your simulated refund ${existingRefund.refund_ref} for ₹${existingRefund.amount}. Its current status is: ${existingRefund.status} (Ticket ${ticketNumber}).`,
      };
    }

    if (matchedPayment && matchedPayment.status === "succeeded" && !matchedPayment.order_id) {
      const amt = matchedPayment.amount;
      if (amt < 500) {
        return {
          status: "in_progress",
          safeStatus: `Your refund request of ₹${amt} is verified and queued for final processing.`,
          reply: `We verified payment ${matchedPayment.payment_ref} for ₹${amt} under ticket ${ticketNumber}. Your eligible simulated refund is scheduled for automatic completion and will update here shortly once final ledger sync finishes.`,
        };
      }
      return {
        status: "pending_approval",
        safeStatus: "Your refund request is awaiting final approval.",
        reply: `We verified payment ${matchedPayment.payment_ref} for ₹${amt}. Under Zendora's verification policy, your request under ticket ${ticketNumber} has been logged for specialist approval and will update here once reviewed.`,
      };
    }

    if (matchedOrder) {
      const trk = matchedOrder.delivery
        ? ` Current shipment tracking: ${matchedOrder.delivery.tracking_number} (${matchedOrder.delivery.status}).`
        : "";
      return {
        status: "resolved",
        safeStatus: `We verified your order (${matchedOrder.order_number}) in our system.`,
        reply: `We checked order ${matchedOrder.order_number} (₹${matchedOrder.total_amount}, status: ${matchedOrder.status}).${trk} You can also inspect full details on your Orders page (Ticket ${ticketNumber}).`,
      };
    }

    const proofParts: string[] = [];
    if (opts?.transactionReference?.trim()) {
      proofParts.push(`transaction reference ${opts.transactionReference.trim()}`);
    }
    if ((opts?.attachmentCount || 0) > 0) {
      proofParts.push(`${opts?.attachmentCount} screenshot(s)`);
    }
    const proofText =
      proofParts.length > 0
        ? `Your ${proofParts.join(" and ")} have been attached for specialist verification. `
        : "";

    return {
      status: "escalated",
      safeStatus: "Your issue has been routed for specialist verification.",
      reply: `Thank you for contacting Zendora Support. ${proofText}Your request under ticket ${ticketNumber} has been securely logged for account verification and our support team will update your ticket shortly.`,
    };
  }

  // Step-by-step guide: Where / how to find Order Number / Tracking / Payment / Refund Ref
  if (
    /where|how|find|get|see|check|locate/.test(lower) &&
    /order\s*(number|id|ref)|tracking\s*(number|id)|payment\s*(ref|id)|refund\s*(ref|id)/.test(lower)
  ) {
    const orderList =
      orders.length > 0
        ? `\n\nYour recent orders on this account:\n${orders
            .slice(0, 5)
            .map((o) => `- ${o.order_number} · ₹${o.total_amount} · ${o.status}`)
            .join("\n")}`
        : "";
    return {
      status: "resolved",
      safeStatus: "Here is where to find your Order Number and reference IDs.",
      reply:
        "You can find your Order Number in 3 steps:\n" +
        "1. Click Orders in the top navigation bar (or View Orders & Payments to open /orders).\n" +
        "2. Under the Orders tab, each order card shows its Order Number (ZND-ORD-...), status, and amount.\n" +
        "3. Click View & Track on an order to see its full shipping address and tracking number (ZND-TRK-...). You can also switch to Payments (ZND-PAY-...) or Simulated Refunds (ZND-REF-...) on /orders, or select them directly from the Related Order dropdown under New Chat / Complaint Form." +
        orderList,
    };
  }

  // Account overview Q&A
  if (/my order|my orders|order history/.test(lower)) {
    if (orders.length === 0) {
      return {
        status: "resolved",
        safeStatus: "Here is the information you requested.",
        reply: "No recent orders are recorded on your account yet. You can explore items anytime on the Shop page!",
      };
    }
    const lines = orders.slice(0, 5).map((o) => {
      const trk = o.delivery ? ` · Tracking ${o.delivery.tracking_number} (${o.delivery.status})` : "";
      return `- ${o.order_number}: ₹${o.total_amount} · ${o.status}${trk}`;
    });
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply: `Here are your Zendora orders:\n${lines.join("\n")}`,
    };
  }

  if (/my payment|my payments|my refund|my refunds/.test(lower)) {
    const pLines = payments.slice(0, 5).map((p) => `- ${p.payment_ref}: ₹${p.amount} (${p.status})`);
    const rLines = refunds.slice(0, 5).map((r) => `- ${r.refund_ref}: ₹${r.amount} (${r.status})`);
    const sections = [
      pLines.length ? `Your simulated payments:\n${pLines.join("\n")}` : "",
      rLines.length ? `Your simulated refunds:\n${rLines.join("\n")}` : "",
    ].filter(Boolean);
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply: sections.join("\n\n") || "No payments or refunds are recorded on your account yet.",
    };
  }

  // Product / catalog search with pictures
  const queryWithContext = opts?.historyText && /which one|price|cheaper|stock|compare|it/.test(lower)
    ? `${opts.historyText} ${combined}`
    : combined;
  const matchedProds = matchCatalogProducts(queryWithContext, catalog);
  if (matchedProds.length > 0) {
    const lines = matchedProds.map(
      (p) => `- [${p.category_name || "Catalog"}] ${p.name} (${p.sku}): ₹${p.price} · ${p.stock_quantity} in stock — ${p.description}`
    );
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply: `Here is what I found in the Zendora catalog:\n${lines.join("\n")}\n\nLet me know if you'd like recommendations or want to open any item!`,
      recommendedProducts: toRecommendedCards(matchedProds),
    };
  }

  // Environment / simulated mode / refund policy / cancellation / tracking
  if (/simulated|mock|checkout|upi|card|netbanking|environment/.test(lower)) {
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply:
        "Zendora operates in Simulated Payment & Refund Mode (supporting Mock UPI, Mock Card, Mock NetBanking, and COD) so no real money is charged. Orders, cart validation, and Zendora Express tracking are still tracked end-to-end.",
    };
  }

  if (/refund|policy|eligible/.test(lower)) {
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply:
        "Zendora verifies every refund request against your payment and order records. Smaller verified eligible discrepancies complete automatically, while higher-value or uncertain requests go through specialist review.",
    };
  }

  if (/address|adress/.test(lower)) {
    const preDispatch = orders.filter((o) =>
      ["pending", "created", "confirmed", "packed"].includes((o.status || "").toLowerCase())
    );
    if (preDispatch.length > 0) {
      const refs = preDispatch.slice(0, 3).map((o) => `${o.order_number} (${o.status})`).join(", ");
      return {
        status: "awaiting_customer",
        safeStatus: "Please reply with your new delivery address so we can update your order.",
        reply: `No refund is needed for a delivery address mistake — we can change the shipping address directly on your pre-dispatch order(s) (${refs}). Please reply with your new full delivery address so we apply it directly once online.`,
      };
    }
    return {
      status: "awaiting_customer",
      safeStatus: "Please share your Order Number and new delivery address.",
      reply:
        "No refund is needed for a delivery address mistake — we update shipping addresses directly on pre-dispatch orders instead of issuing refunds. Please reply with your Order Number (ZND-ORD-...) and new full delivery address.",
    };
  }

  if (/cancel/.test(lower)) {
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply:
        "You can cancel eligible pre-dispatch orders (pending, created, confirmed, or packed) directly from your Orders & Tracking page (/orders).",
    };
  }

  if (/track|delivery|shipping|courier/.test(lower)) {
    return {
      status: "resolved",
      safeStatus: "Here is the information you requested.",
      reply:
        "Zendora ships with Zendora Express. Once confirmed, live tracking numbers (ZND-TRK-...) and hub updates appear on your Orders & Tracking page (/orders).",
    };
  }

  return {
    status: "resolved",
    safeStatus: "Here is the information you requested.",
    reply:
      "Hi! I'm the Zendora Support Assistant. I can help you browse products (Audio & Headphones, Smart Watches, USB-C Hubs, Chargers, Home Living), check prices and stock, explain simulated checkout & refund policies, or log and verify an order or payment ticket.",
  };
}

export function createFallbackTicket(
  token: string,
  payload: {
    channel?: "chat" | "email_sim";
    subject: string;
    message: string;
    order_id?: string | null;
    payment_id?: string | null;
    order_reference?: string | null;
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): HelpdeskTicket {
  const now = new Date().toISOString();
  const localId = `fb-tkt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const ticketNumber = `ZND-TKT-FB-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;

  const cleanTxRef = payload.transaction_reference?.trim() || null;
  const cleanAtts = payload.attachments || [];

  const evalRes = evaluateFallbackSupportResponse(
    token,
    ticketNumber,
    payload.subject,
    payload.message,
    {
      orderId: payload.order_id,
      paymentId: payload.payment_id,
      orderReference: payload.order_reference,
      transactionReference: cleanTxRef,
      attachmentCount: cleanAtts.length,
    }
  );

  const messages: TicketMessage[] = [
    {
      id: `fb-msg-c-${Date.now()}`,
      ticket_id: localId,
      sender_type: "customer",
      message: payload.message.trim(),
      created_at: now,
      ...(cleanAtts.length > 0 ? { attachments: cleanAtts } : {}),
      ...(cleanTxRef ? { transaction_reference: cleanTxRef } : {}),
    },
    {
      id: `fb-msg-s-${Date.now() + 1}`,
      ticket_id: localId,
      sender_type: "support",
      message: evalRes.reply,
      created_at: now,
      ...(evalRes.recommendedProducts ? { recommended_products: evalRes.recommendedProducts } : {}),
    },
  ];

  const ticket: HelpdeskTicket = {
    id: localId,
    ticket_number: ticketNumber,
    channel: payload.channel || "chat",
    subject: payload.subject.trim(),
    description: payload.message.trim(),
    order_id: payload.order_id || null,
    payment_id: payload.payment_id || null,
    status: evalRes.status,
    customer_safe_status: evalRes.safeStatus,
    customer_safe_reply: evalRes.reply,
    created_at: now,
    updated_at: now,
    resolved_at: evalRes.status === "resolved" ? now : null,
    messages,
    ...(cleanAtts.length > 0 ? { attachments: cleanAtts } : {}),
    ...(cleanTxRef ? { transaction_reference: cleanTxRef } : {}),
  };

  writeUserSnapshot(token, (prev) => ({
    ...prev,
    fallbackTickets: [ticket, ...(prev.fallbackTickets || [])],
    syncQueue: [
      ...(prev.syncQueue || []),
      {
        id: `sync-tkt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        kind: "ticket",
        localTicketId: localId,
        payload,
      },
    ],
  }));

  return ticket;
}

export function submitFallbackEmail(
  token: string,
  payload: {
    sender_email: string;
    subject: string;
    message: string;
    order_reference?: string | null;
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): HelpdeskTicket {
  const tkt = createFallbackTicket(token, {
    channel: "email_sim",
    subject: payload.subject,
    message: payload.message,
    order_reference: payload.order_reference,
    transaction_reference: payload.transaction_reference,
    attachments: payload.attachments,
  });

  // Swap the queued task kind from "ticket" to "email" so failback hits /api/helpdesk/email
  writeUserSnapshot(token, (prev) => ({
    ...prev,
    syncQueue: (prev.syncQueue || []).map((task) =>
      task.kind === "ticket" && task.localTicketId === tkt.id
        ? {
            id: task.id,
            kind: "email",
            localTicketId: tkt.id,
            payload,
          }
        : task
    ),
  }));

  return tkt;
}

export function addFallbackFollowup(
  token: string,
  ticketId: string,
  message: string,
  opts?: {
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): HelpdeskTicket {
  const snap = readUserSnapshot(token);
  const resolvedId = resolveSyncedTicketId(ticketId);
  const all = [...(snap.fallbackTickets || []), ...(snap.tickets || [])];
  const existing = all.find((t) => t.id === ticketId || t.id === resolvedId);

  const now = new Date().toISOString();
  const cleanTxRef = opts?.transaction_reference?.trim() || null;
  const cleanAtts = opts?.attachments || [];
  const cleanMsg =
    message.trim() ||
    (cleanAtts.length > 0 && cleanTxRef
      ? `Attached screenshot(s) with transaction/refund reference ${cleanTxRef}.`
      : cleanAtts.length > 0
      ? "Attached payment/order screenshot(s) for review."
      : cleanTxRef
      ? `Shared transaction/refund reference: ${cleanTxRef}`
      : "");

  const historyText = (existing?.messages || [])
    .filter((m) => m.sender_type === "customer")
    .map((m) => m.message)
    .join(" ");

  const evalRes = evaluateFallbackSupportResponse(
    token,
    existing?.ticket_number || "your ticket",
    existing?.subject || "",
    cleanMsg,
    {
      historyText,
      transactionReference: cleanTxRef,
      attachmentCount: cleanAtts.length,
    }
  );

  const newCustMsg: TicketMessage = {
    id: `fb-msg-fc-${Date.now()}`,
    ticket_id: existing?.id || ticketId,
    sender_type: "customer",
    message: cleanMsg,
    created_at: now,
    ...(cleanAtts.length > 0 ? { attachments: cleanAtts } : {}),
    ...(cleanTxRef ? { transaction_reference: cleanTxRef } : {}),
  };
  const newSupMsg: TicketMessage = {
    id: `fb-msg-fs-${Date.now() + 1}`,
    ticket_id: existing?.id || ticketId,
    sender_type: "support",
    message: evalRes.reply,
    created_at: now,
    ...(evalRes.recommendedProducts ? { recommended_products: evalRes.recommendedProducts } : {}),
  };

  const baseTicket: HelpdeskTicket = existing || {
    id: ticketId,
    ticket_number: "ZND-TKT-FB-SYNC",
    channel: "chat",
    subject: "Support Conversation",
    description: cleanMsg,
    order_id: null,
    payment_id: null,
    status: evalRes.status,
    customer_safe_status: evalRes.safeStatus,
    customer_safe_reply: evalRes.reply,
    created_at: now,
    updated_at: now,
    resolved_at: null,
    messages: [],
  };

  const updated: HelpdeskTicket = {
    ...baseTicket,
    updated_at: now,
    messages: [...(baseTicket.messages || []), newCustMsg, newSupMsg],
    ...(cleanTxRef ? { transaction_reference: cleanTxRef } : {}),
    ...(cleanAtts.length > 0
      ? { attachments: [...(baseTicket.attachments || []), ...cleanAtts] }
      : {}),
  };

  writeUserSnapshot(token, (prev) => {
    const inFallback = (prev.fallbackTickets || []).some((t) => t.id === updated.id);
    return {
      ...prev,
      fallbackTickets: inFallback
        ? (prev.fallbackTickets || []).map((t) => (t.id === updated.id ? updated : t))
        : prev.fallbackTickets,
      tickets: inFallback
        ? prev.tickets
        : (prev.tickets || []).map((t) => (t.id === updated.id ? updated : t)),
      syncQueue: [
        ...(prev.syncQueue || []),
        {
          id: `sync-fup-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          kind: "followup",
          ticketId: updated.id,
          message: cleanMsg,
          ...(cleanTxRef ? { transaction_reference: cleanTxRef } : {}),
          ...(cleanAtts.length > 0 ? { attachments: cleanAtts } : {}),
        },
      ],
    };
  });

  return updated;
}

// ---------------------------------------------------------------------------
// Automatic Failback Replay (Original Mechanism Returns Online)
// ---------------------------------------------------------------------------

export async function flushFallbackSyncQueue(
  token: string,
  callbacks: {
    addCartPrimary: (productId: string, quantity: number) => Promise<CartResponse>;
    createTicketPrimary: (payload: {
      channel?: "chat" | "email_sim";
      subject: string;
      message: string;
      order_id?: string | null;
      payment_id?: string | null;
      order_reference?: string | null;
      transaction_reference?: string | null;
      attachments?: TicketAttachment[];
    }) => Promise<HelpdeskTicket>;
    submitEmailPrimary: (payload: {
      sender_email: string;
      subject: string;
      message: string;
      order_reference?: string | null;
      transaction_reference?: string | null;
      attachments?: TicketAttachment[];
    }) => Promise<HelpdeskTicket>;
    sendFollowupPrimary: (
      ticketId: string,
      message: string,
      opts?: {
        transaction_reference?: string | null;
        attachments?: TicketAttachment[];
      }
    ) => Promise<HelpdeskTicket>;
  }
): Promise<{ syncedCount: number; ticketIdMap: Record<string, string> }> {
  const snap = readUserSnapshot(token);
  const queue = [...(snap.syncQueue || [])];
  if (queue.length === 0) {
    return { syncedCount: 0, ticketIdMap: {} };
  }

  const remaining: FallbackSyncTask[] = [];
  const syncedLocalTicketIds = new Set<string>();
  const ticketIdMap: Record<string, string> = {};
  let syncedCount = 0;

  for (let i = 0; i < queue.length; i++) {
    const task = queue[i];
    try {
      if (task.kind === "add_cart") {
        await callbacks.addCartPrimary(task.productId, task.quantity);
      } else if (task.kind === "ticket") {
        const real = await callbacks.createTicketPrimary(task.payload);
        ticketIdMap[task.localTicketId] = real.id;
        recordTicketIdMapping(task.localTicketId, real.id);
        syncedLocalTicketIds.add(task.localTicketId);
      } else if (task.kind === "email") {
        const real = await callbacks.submitEmailPrimary(task.payload);
        ticketIdMap[task.localTicketId] = real.id;
        recordTicketIdMapping(task.localTicketId, real.id);
        syncedLocalTicketIds.add(task.localTicketId);
      } else if (task.kind === "followup") {
        const targetId =
          ticketIdMap[task.ticketId] || resolveSyncedTicketId(task.ticketId);
        await callbacks.sendFollowupPrimary(targetId, task.message, {
          transaction_reference: task.transaction_reference,
          attachments: task.attachments,
        });
      }
      syncedCount += 1;
    } catch {
      // Stop on primary failure and keep un-synced tail for next recovery attempt
      for (let j = i; j < queue.length; j++) {
        remaining.push(queue[j]);
      }
      break;
    }
  }

  writeUserSnapshot(token, (prev) => ({
    ...prev,
    syncQueue: remaining,
    fallbackTickets: (prev.fallbackTickets || []).filter(
      (t) => !syncedLocalTicketIds.has(t.id)
    ),
  }));

  return { syncedCount, ticketIdMap };
}
