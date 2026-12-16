import type {
  AuthResponse,
  CartResponse,
  Category,
  CheckoutResponse,
  CustomerPrivacyPreferences,
  DemoScenarioCode,
  DemoScenarioInfo,
  Delivery,
  HelpdeskContextResponse,
  HelpdeskTicket,
  Order,
  Payment,
  PaymentMethodCode,
  Product,
  Refund,
  TicketAttachment,
} from "./types";
import {
  addFallbackCartItem,
  addFallbackFollowup,
  cacheCatalogCategories,
  cacheCatalogProducts,
  cacheCustomerCart,
  cacheCustomerOrderDetail,
  cacheCustomerOrders,
  cacheCustomerPayments,
  cacheCustomerRefunds,
  cacheHelpdeskContext,
  cacheHelpdeskTickets,
  createFallbackTicket,
  getFallbackCart,
  getFallbackCategories,
  getFallbackHelpdeskContext,
  getFallbackHelpdeskTickets,
  getFallbackOrderDetail,
  getFallbackOrderTracking,
  getFallbackOrders,
  getFallbackPayments,
  getFallbackProductDetail,
  getFallbackProducts,
  getFallbackRefunds,
  mergeWithFallbackTickets,
  resolveSyncedTicketId,
  submitFallbackEmail,
} from "./fallbackEngine";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export type ServiceHealthStatus = "ok" | "degraded" | "down";

export const SERVICE_STATUS_EVENT = "zendora:service-status";
export const SERVICE_RECOVERED_EVENT = "zendora:service-recovered";

export class ApiRequestError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function isServiceUnavailableError(err: unknown): boolean {
  if (err instanceof ApiRequestError) {
    return err.status === 0 || err.status >= 500;
  }
  if (err instanceof Error) {
    return /server is temporarily down|unable to reach zendora|temporarily unavailable|failed to fetch/i.test(
      err.message
    );
  }
  return false;
}

function emitServiceStatus(status: ServiceHealthStatus, message: string | null) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent(SERVICE_STATUS_EVENT, {
      detail: { status, message },
    })
  );
}

export async function checkBackendHealth(): Promise<{
  online: boolean;
  status: ServiceHealthStatus;
  message: string | null;
}> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 4000);
  try {
    const resp = await fetch(`${API_BASE_URL}/health/db`, {
      method: "GET",
      cache: "no-store",
      signal: controller.signal,
    });
    if (resp.ok) {
      return { online: true, status: "ok", message: null };
    }
    const body = await resp.json().catch(() => ({}));
    const msg =
      typeof body?.detail === "string"
        ? body.detail
        : "Our server is experiencing a temporary database interruption. Automatic recovery checks are running.";
    return { online: false, status: "degraded", message: msg };
  } catch {
    return {
      online: false,
      status: "down",
      message:
        "Our server is temporarily down or unreachable. Your login session is safe and we are reconnecting automatically.",
    };
  } finally {
    window.clearTimeout(timer);
  }
}

export function formatINR(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: Number.isInteger(amount) ? 0 : 2,
  }).format(amount);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
    });
  } catch {
    const msg =
      "Our server is temporarily down or unreachable right now. Automatic reconnection is active — your session is safe.";
    emitServiceStatus("down", msg);
    throw new ApiRequestError(msg, 0);
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data?.detail;
    let errMsg = `Request failed (${response.status})`;
    if (typeof detail === "string") {
      errMsg = detail;
    } else if (
      detail &&
      typeof detail === "object" &&
      typeof detail.message === "string"
    ) {
      const issues = Array.isArray(detail.issues)
        ? ` (${detail.issues.join(", ")})`
        : "";
      errMsg = `${detail.message}${issues}`;
    }

    if (response.status >= 500) {
      emitServiceStatus("degraded", errMsg);
    } else {
      emitServiceStatus("ok", null);
    }
    throw new ApiRequestError(errMsg, response.status);
  }
  emitServiceStatus("ok", null);
  return data as T;
}

export async function fetchCategories(): Promise<Category[]> {
  try {
    const res = await apiRequest<{ categories: Category[] }>("/api/categories");
    cacheCatalogCategories(res.categories);
    return res.categories;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackCategories();
    }
    throw err;
  }
}

export async function fetchProducts(params?: {
  category?: string;
  search?: string;
  inStock?: boolean;
}): Promise<Product[]> {
  const qs = new URLSearchParams();
  if (params?.category) qs.set("category", params.category);
  if (params?.search) qs.set("search", params.search);
  if (params?.inStock) qs.set("in_stock", "true");
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  try {
    const res = await apiRequest<{ products: Product[] }>(`/api/products${suffix}`);
    if (!params?.category && !params?.search && !params?.inStock) {
      cacheCatalogProducts(res.products);
    }
    return res.products;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackProducts(params);
    }
    throw err;
  }
}

export async function fetchProductDetail(idOrSlug: string): Promise<Product> {
  try {
    const res = await apiRequest<{ product: Product }>(
      `/api/products/${encodeURIComponent(idOrSlug)}`
    );
    return res.product;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      const fallback = getFallbackProductDetail(idOrSlug);
      if (fallback) return fallback;
    }
    throw err;
  }
}

export async function loginCustomer(
  email: string,
  password: string
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/auth/customer/login", {
    method: "POST",
    body: { email, password },
  });
}

export async function registerCustomer(payload: {
  full_name: string;
  email: string;
  phone?: string;
  password: string;
}): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/auth/customer/register", {
    method: "POST",
    body: payload,
  });
}

export async function fetchCart(token: string): Promise<CartResponse> {
  try {
    const cart = await apiRequest<CartResponse>("/api/cart", { token });
    cacheCustomerCart(token, cart);
    return cart;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackCart(token);
    }
    throw err;
  }
}

export async function addCartItemPrimary(
  token: string,
  productId: string,
  quantity = 1
): Promise<CartResponse> {
  const cart = await apiRequest<CartResponse>("/api/cart/items", {
    method: "POST",
    token,
    body: { product_id: productId, quantity },
  });
  cacheCustomerCart(token, cart);
  return cart;
}

export async function addCartItem(
  token: string,
  productId: string,
  quantity = 1
): Promise<CartResponse> {
  try {
    return await addCartItemPrimary(token, productId, quantity);
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return addFallbackCartItem(token, productId, quantity);
    }
    throw err;
  }
}

export async function updateCartItemQty(
  token: string,
  itemId: string,
  quantity: number
): Promise<CartResponse> {
  return apiRequest<CartResponse>(`/api/cart/items/${itemId}`, {
    method: "PATCH",
    token,
    body: { quantity },
  });
}

export async function removeCartItem(
  token: string,
  itemId: string
): Promise<CartResponse> {
  return apiRequest<CartResponse>(`/api/cart/items/${itemId}`, {
    method: "DELETE",
    token,
  });
}

export async function validateCartBackend(token: string): Promise<CartResponse> {
  return apiRequest<CartResponse>("/api/cart/validate", {
    method: "POST",
    token,
  });
}

export async function submitCheckout(
  token: string,
  payload: {
    shipping_address: string;
    payment_method: PaymentMethodCode;
    demo_scenario: DemoScenarioCode;
  }
): Promise<CheckoutResponse> {
  return apiRequest<CheckoutResponse>("/api/checkout", {
    method: "POST",
    token,
    body: payload,
  });
}

export async function fetchOrders(token: string): Promise<Order[]> {
  try {
    const res = await apiRequest<{ orders: Order[] }>("/api/orders", { token });
    cacheCustomerOrders(token, res.orders);
    return res.orders;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackOrders(token);
    }
    throw err;
  }
}

export async function fetchOrderDetail(token: string, orderId: string): Promise<Order> {
  try {
    const res = await apiRequest<{ order: Order }>(`/api/orders/${orderId}`, { token });
    cacheCustomerOrderDetail(token, res.order);
    return res.order;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      const fallback = getFallbackOrderDetail(token, orderId);
      if (fallback) return fallback;
    }
    throw err;
  }
}

export async function fetchOrderTracking(
  token: string,
  orderId: string
): Promise<{ order_id: string; order_number: string; order_status: string; delivery: Delivery }> {
  try {
    return await apiRequest(`/api/orders/${orderId}/tracking`, { token });
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      const fallback = getFallbackOrderTracking(token, orderId);
      if (fallback) return fallback;
    }
    throw err;
  }
}

export async function cancelOrder(
  token: string,
  orderId: string,
  reason: string
): Promise<{ message: string; order: Order; refund: Refund | null }> {
  return apiRequest(`/api/orders/${orderId}/cancel`, {
    method: "POST",
    token,
    body: { reason },
  });
}

export async function fetchPayments(token: string): Promise<Payment[]> {
  try {
    const res = await apiRequest<{ payments: Payment[] }>("/api/payments", { token });
    cacheCustomerPayments(token, res.payments);
    return res.payments;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackPayments(token);
    }
    throw err;
  }
}

export async function fetchRefunds(token: string): Promise<Refund[]> {
  try {
    const res = await apiRequest<{ refunds: Refund[] }>("/api/refunds", { token });
    cacheCustomerRefunds(token, res.refunds);
    return res.refunds;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackRefunds(token);
    }
    throw err;
  }
}

export async function fetchDemoScenarios(): Promise<DemoScenarioInfo[]> {
  const res = await apiRequest<{ scenarios: DemoScenarioInfo[] }>("/api/demo/scenarios");
  return res.scenarios;
}

export async function fetchHelpdeskContext(
  token: string
): Promise<HelpdeskContextResponse> {
  try {
    const ctx = await apiRequest<HelpdeskContextResponse>("/api/helpdesk/context", { token });
    cacheHelpdeskContext(token, ctx);
    return ctx;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackHelpdeskContext(token);
    }
    throw err;
  }
}

export async function fetchHelpdeskTickets(token: string): Promise<HelpdeskTicket[]> {
  try {
    const res = await apiRequest<{ tickets: HelpdeskTicket[] }>(
      "/api/helpdesk/tickets",
      { token }
    );
    const merged = mergeWithFallbackTickets(token, res.tickets);
    cacheHelpdeskTickets(token, merged);
    return merged;
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return getFallbackHelpdeskTickets(token);
    }
    throw err;
  }
}

export async function createHelpdeskTicketPrimary(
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
): Promise<HelpdeskTicket> {
  const res = await apiRequest<{ ticket: HelpdeskTicket }>(
    "/api/helpdesk/tickets",
    {
      method: "POST",
      token,
      body: payload,
    }
  );
  return res.ticket;
}

export async function createHelpdeskTicket(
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
): Promise<HelpdeskTicket> {
  try {
    return await createHelpdeskTicketPrimary(token, payload);
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return createFallbackTicket(token, payload);
    }
    throw err;
  }
}

export async function submitSimulatedEmailPrimary(
  token: string,
  payload: {
    sender_email: string;
    subject: string;
    message: string;
    order_reference?: string | null;
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): Promise<HelpdeskTicket> {
  const res = await apiRequest<{ ticket: HelpdeskTicket }>(
    "/api/helpdesk/email",
    {
      method: "POST",
      token,
      body: payload,
    }
  );
  return res.ticket;
}

export async function submitSimulatedEmail(
  token: string,
  payload: {
    sender_email: string;
    subject: string;
    message: string;
    order_reference?: string | null;
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): Promise<HelpdeskTicket> {
  try {
    return await submitSimulatedEmailPrimary(token, payload);
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return submitFallbackEmail(token, payload);
    }
    throw err;
  }
}

export async function sendHelpdeskFollowupPrimary(
  token: string,
  ticketId: string,
  message: string,
  opts?: {
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): Promise<HelpdeskTicket> {
  const targetId = resolveSyncedTicketId(ticketId);
  const res = await apiRequest<{ ticket: HelpdeskTicket }>(
    `/api/helpdesk/tickets/${targetId}/messages`,
    {
      method: "POST",
      token,
      body: {
        message,
        ...(opts?.transaction_reference
          ? { transaction_reference: opts.transaction_reference }
          : {}),
        ...(opts?.attachments && opts.attachments.length > 0
          ? { attachments: opts.attachments }
          : {}),
      },
    }
  );
  return res.ticket;
}

export async function sendHelpdeskFollowup(
  token: string,
  ticketId: string,
  message: string,
  opts?: {
    transaction_reference?: string | null;
    attachments?: TicketAttachment[];
  }
): Promise<HelpdeskTicket> {
  try {
    return await sendHelpdeskFollowupPrimary(token, ticketId, message, opts);
  } catch (err) {
    if (isServiceUnavailableError(err)) {
      return addFallbackFollowup(token, ticketId, message, opts);
    }
    throw err;
  }
}

export async function fetchCustomerPrivacyPreferences(
  token: string
): Promise<CustomerPrivacyPreferences> {
  return apiRequest<CustomerPrivacyPreferences>("/api/helpdesk/privacy", { token });
}

export async function updateCustomerPrivacyPreferences(
  token: string,
  payload: {
    communication_preference?: "standard_concise" | "detailed_updates" | "priority_callback";
    retention_opt_out?: boolean;
  }
): Promise<CustomerPrivacyPreferences> {
  return apiRequest<CustomerPrivacyPreferences>("/api/helpdesk/privacy", {
    method: "PATCH",
    token,
    body: payload,
  });
}
