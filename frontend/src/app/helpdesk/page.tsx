"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  ClipboardList,
  History,
  LifeBuoy,
  Mail,
  MessageSquare,
  Package,
  PanelRightClose,
  PanelRightOpen,
  ReceiptText,
  RotateCcw,
  Send,
  ShieldCheck,
} from "lucide-react";
import { useZendora } from "@/context/ZendoraContext";
import {
  ApiRequestError,
  SERVICE_RECOVERED_EVENT,
  createHelpdeskTicket,
  fetchCustomerPrivacyPreferences,
  fetchHelpdeskContext,
  fetchHelpdeskTickets,
  formatDate,
  formatINR,
  sendHelpdeskFollowup,
  submitSimulatedEmail,
  updateCustomerPrivacyPreferences,
} from "@/lib/api";
import { resolveSyncedTicketId } from "@/lib/fallbackEngine";
import { compressScreenshotFile, MAX_ATTACHMENTS } from "@/lib/imageUpload";
import {
  AttachmentPreviewStrip,
  AttachScreenshotButton,
  MessageEvidenceView,
  ScreenshotLightboxModal,
} from "@/components/TicketEvidenceControls";
import type {
  HelpdeskContextResponse,
  HelpdeskTicket,
  TicketAttachment,
} from "@/lib/types";

const QUICK_PROMPTS = [
  "What wireless headphones or smartwatches are in stock?",
  "How do simulated payments and refunds work on Zendora?",
  "I paid ₹450 but my order isn't showing.",
  "I was charged twice for my order.",
  "My delivery is delayed beyond the expected date.",
  "My refund is still pending.",
];

const ISSUE_TYPES = [
  "Payment deducted, order missing",
  "Duplicate payment charge",
  "Delivery delay or tracking issue",
  "Refund status inquiry",
  "Order cancellation request",
  "General product or account help",
];

function ticketStatusStyle(status: string): string {
  if (status === "resolved" || status === "closed") {
    return "border-teal-200 bg-teal-50 text-[#0D9488]";
  }
  if (status === "pending_approval" || status === "escalated" || status === "in_progress") {
    return "border-amber-200 bg-amber-50 text-amber-800";
  }
  return "border-[#D8DEE8] bg-[#F3F6FA] text-[#0B1733]";
}

export default function HelpdeskPage() {
  const { token, user, isHydrated, logout } = useZendora();

  const [mode, setMode] = useState<"chat" | "form" | "email">("chat");
  const [showSidePanel, setShowSidePanel] = useState(true);
  const [context, setContext] = useState<HelpdeskContextResponse | null>(null);
  const [tickets, setTickets] = useState<HelpdeskTicket[]>([]);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);

  // Shared selected order/payment/refund & external transaction reference
  const [selectedRefValue, setSelectedRefValue] = useState<string>("");
  const [txReference, setTxReference] = useState<string>("");

  // Chat state
  const [chatInput, setChatInput] = useState("");
  const [activeChatTicketId, setActiveChatTicketId] = useState<string | null>(null);
  const [chatClarificationPrompt, setChatClarificationPrompt] = useState<string | null>(null);
  const [chatAttachments, setChatAttachments] = useState<TicketAttachment[]>([]);
  const [showChatTxInput, setShowChatTxInput] = useState(false);

  // Structured complaint form state
  const [formIssueType, setFormIssueType] = useState(ISSUE_TYPES[0]);
  const [formSubject, setFormSubject] = useState("");
  const [formMessage, setFormMessage] = useState("");
  const [formAttachments, setFormAttachments] = useState<TicketAttachment[]>([]);

  // Simulated email form state
  const [emailAddress, setEmailAddress] = useState("");
  const [emailSubject, setEmailSubject] = useState("");
  const [emailRef, setEmailRef] = useState("");
  const [emailTxRef, setEmailTxRef] = useState("");
  const [emailMessage, setEmailMessage] = useState("");
  const [emailAttachments, setEmailAttachments] = useState<TicketAttachment[]>([]);

  // Ticket history follow-up reply input & lightbox preview
  const [historyReply, setHistoryReply] = useState("");
  const [historyAttachments, setHistoryAttachments] = useState<TicketAttachment[]>([]);
  const [historyTxRef, setHistoryTxRef] = useState("");
  const [previewAttachment, setPreviewAttachment] = useState<TicketAttachment | null>(null);
  const [commPref, setCommPref] = useState<
    "standard_concise" | "detailed_updates" | "priority_callback"
  >("standard_concise");
  const [retentionOptOut, setRetentionOptOut] = useState(false);
  const [savingPrivacy, setSavingPrivacy] = useState(false);

  useEffect(() => {
    if (user?.email && !emailAddress) {
      setEmailAddress(user.email);
    }
  }, [user?.email, emailAddress]);

  const loadData = useCallback(async () => {
    if (!token) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [ctx, ticketList, privacyPrefs] = await Promise.all([
        fetchHelpdeskContext(token),
        fetchHelpdeskTickets(token),
        fetchCustomerPrivacyPreferences(token).catch(() => null),
      ]);
      setContext(ctx);
      setTickets(ticketList);
      if (privacyPrefs) {
        setCommPref(privacyPrefs.communication_preference);
        setRetentionOptOut(Boolean(privacyPrefs.retention_opt_out));
      }
      setSelectedTicketId((prev) => {
        const mapped = prev ? resolveSyncedTicketId(prev) : null;
        if (mapped && ticketList.some((t) => t.id === mapped)) {
          return mapped;
        }
        return ticketList[0]?.id || null;
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not load Helpdesk data.";
      const isAuthExpired =
        err instanceof ApiRequestError
          ? err.status === 401 || err.status === 403
          : /expired|invalid authentication/i.test(msg);
      if (isAuthExpired) {
        logout();
      }
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, [token, logout]);

  useEffect(() => {
    if (isHydrated) {
      void loadData();
    }
  }, [isHydrated, loadData]);

  const refreshSilently = useCallback(async () => {
    if (!token || submitting) return;
    setRefreshing(true);
    try {
      const [ctx, ticketList] = await Promise.all([
        fetchHelpdeskContext(token),
        fetchHelpdeskTickets(token),
      ]);
      setContext(ctx);
      setTickets(ticketList);
      setActiveChatTicketId((prev) => (prev ? resolveSyncedTicketId(prev) : prev));
      setSelectedTicketId((prev) => {
        const mapped = prev ? resolveSyncedTicketId(prev) : null;
        if (mapped && ticketList.some((t) => t.id === mapped)) {
          return mapped;
        }
        return ticketList[0]?.id || null;
      });
    } catch {
      // Keep current chat state undisturbed during silent background checks.
    } finally {
      setRefreshing(false);
    }
  }, [token, submitting]);

  useEffect(() => {
    if (!isHydrated || !token) return;
    const onFocusOrVisible = () => {
      if (document.visibilityState === "visible") {
        void refreshSilently();
      }
    };
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void refreshSilently();
      }
    }, 10000);
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
    };
  }, [isHydrated, token, refreshSilently]);

  function parseSelectedReference(val: string): {
    order_id?: string;
    payment_id?: string;
    matchedRefundRef?: string;
  } {
    if (!val) return {};
    const [kind, id] = val.split(":");
    if (kind === "order" && id) return { order_id: id };
    if (kind === "payment" && id) return { payment_id: id };
    if (kind === "refund" && id) {
      const matched = context?.refunds.find((r) => r.id === id);
      if (matched) {
        return {
          payment_id: matched.payment_id,
          order_id: matched.order_id || undefined,
          matchedRefundRef: matched.refund_ref,
        };
      }
    }
    return {};
  }

  async function appendCompressedFiles(
    fileList: FileList | null,
    current: TicketAttachment[],
    setter: React.Dispatch<React.SetStateAction<TicketAttachment[]>>
  ) {
    if (!fileList || fileList.length === 0) return;
    setError(null);
    const available = MAX_ATTACHMENTS - current.length;
    if (available <= 0) {
      setError(`Maximum ${MAX_ATTACHMENTS} screenshots allowed per message.`);
      return;
    }
    const chosen = Array.from(fileList).slice(0, available);
    try {
      const compressed = await Promise.all(chosen.map((f) => compressScreenshotFile(f)));
      setter((prev) => [...prev, ...compressed].slice(0, MAX_ATTACHMENTS));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not attach screenshot.");
    }
  }

  const upsertTicketInList = useCallback((ticket: HelpdeskTicket) => {
    setTickets((prev) => {
      const filtered = prev.filter((t) => t.id !== ticket.id);
      return [ticket, ...filtered];
    });
    setSelectedTicketId(ticket.id);
  }, []);

  useEffect(() => {
    function onServiceRecovered() {
      setActiveChatTicketId((prev) => (prev ? resolveSyncedTicketId(prev) : prev));
      setSelectedTicketId((prev) => (prev ? resolveSyncedTicketId(prev) : prev));
      void loadData();
    }
    window.addEventListener(SERVICE_RECOVERED_EVENT, onServiceRecovered);
    return () => window.removeEventListener(SERVICE_RECOVERED_EVENT, onServiceRecovered);
  }, [loadData]);

  async function handleChatSend(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    const trimmed = chatInput.trim();
    const cleanTx = txReference.trim();
    if (!trimmed && chatAttachments.length === 0 && !cleanTx) return;

    setError(null);
    setSuccessBanner(null);

    if (!activeChatTicketId && trimmed.length === 1 && chatAttachments.length === 0 && !cleanTx) {
      setChatClarificationPrompt(
        "Could you enter a short message or question so I can help?"
      );
      return;
    }
    setChatClarificationPrompt(null);
    setSubmitting(true);

    try {
      let updatedTicket: HelpdeskTicket;
      const effectiveMsg =
        trimmed ||
        (chatAttachments.length > 0 && cleanTx
          ? `Attached payment/refund screenshot with reference ${cleanTx}.`
          : chatAttachments.length > 0
          ? "Attached payment/refund screenshot for verification."
          : `Please check transaction/refund reference ${cleanTx}.`);

      if (activeChatTicketId) {
        const targetId = resolveSyncedTicketId(activeChatTicketId);
        updatedTicket = await sendHelpdeskFollowup(token, targetId, trimmed, {
          transaction_reference: cleanTx || null,
          attachments: chatAttachments,
        });
        if (updatedTicket.id !== activeChatTicketId) {
          setActiveChatTicketId(updatedTicket.id);
        }
      } else {
        const { order_id, payment_id, matchedRefundRef } =
          parseSelectedReference(selectedRefValue);
        const derivedSubject =
          effectiveMsg.length > 72 ? `${effectiveMsg.slice(0, 69)}...` : effectiveMsg;
        updatedTicket = await createHelpdeskTicket(token, {
          channel: "chat",
          subject: derivedSubject,
          message: effectiveMsg,
          order_id,
          payment_id,
          transaction_reference: cleanTx || matchedRefundRef || null,
          attachments: chatAttachments,
        });
        setActiveChatTicketId(updatedTicket.id);
        setSuccessBanner(
          `Ticket ${updatedTicket.ticket_number} created — ${updatedTicket.customer_safe_status}`
        );
      }
      upsertTicketInList(updatedTicket);
      setChatInput("");
      setChatAttachments([]);
      setTxReference("");
      setShowChatTxInput(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send message.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleComplaintFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setSuccessBanner(null);
    setSubmitting(true);
    try {
      const { order_id, payment_id, matchedRefundRef } =
        parseSelectedReference(selectedRefValue);
      const subject = formSubject.trim() || formIssueType;
      const ticket = await createHelpdeskTicket(token, {
        channel: "chat",
        subject,
        message: formMessage.trim(),
        order_id,
        payment_id,
        transaction_reference: txReference.trim() || matchedRefundRef || null,
        attachments: formAttachments,
      });
      upsertTicketInList(ticket);
      setFormSubject("");
      setFormMessage("");
      setTxReference("");
      setFormAttachments([]);
      setSuccessBanner(
        `Complaint submitted under ticket ${ticket.ticket_number}. ${ticket.customer_safe_status}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit complaint.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleEmailSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setSuccessBanner(null);
    setSubmitting(true);
    try {
      const ticket = await submitSimulatedEmail(token, {
        sender_email: emailAddress.trim(),
        subject: emailSubject.trim(),
        message: emailMessage.trim(),
        order_reference: emailRef.trim() || null,
        transaction_reference: emailTxRef.trim() || null,
        attachments: emailAttachments,
      });
      upsertTicketInList(ticket);
      setEmailSubject("");
      setEmailRef("");
      setEmailTxRef("");
      setEmailMessage("");
      setEmailAttachments([]);
      setSuccessBanner(
        `Email logged under ticket ${ticket.ticket_number}. ${ticket.customer_safe_status}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send support email.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleHistoryReply(e: React.FormEvent) {
    e.preventDefault();
    const cleanReply = historyReply.trim();
    const cleanHistTx = historyTxRef.trim();
    if (!token || !selectedTicketId || (!cleanReply && historyAttachments.length === 0 && !cleanHistTx)) {
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const targetId = resolveSyncedTicketId(selectedTicketId);
      const updated = await sendHelpdeskFollowup(token, targetId, cleanReply, {
        transaction_reference: cleanHistTx || null,
        attachments: historyAttachments,
      });
      setTickets((prev) =>
        prev.map((t) =>
          t.id === updated.id || t.id === selectedTicketId ? updated : t
        )
      );
      if (updated.id !== selectedTicketId) {
        setSelectedTicketId(updated.id);
      }
      setHistoryReply("");
      setHistoryTxRef("");
      setHistoryAttachments([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send reply.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSavePrivacyPrefs(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setSavingPrivacy(true);
    setError(null);
    try {
      const updated = await updateCustomerPrivacyPreferences(token, {
        communication_preference: commPref,
        retention_opt_out: retentionOptOut,
      });
      setCommPref(updated.communication_preference);
      setRetentionOptOut(Boolean(updated.retention_opt_out));
      setSuccessBanner("Support memory & privacy preferences saved.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save privacy preferences."
      );
    } finally {
      setSavingPrivacy(false);
    }
  }

  if (!isHydrated) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-12 text-sm text-[#64748B]">
        Loading Zendora Helpdesk...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-xl px-4 py-14 sm:px-6">
        <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-8 text-center">
          <LifeBuoy className="mx-auto h-10 w-10 text-[#14B8A6]" />
          <h1 className="mt-4 text-xl font-bold text-[#0B1733]">
            Zendora Customer Helpdesk
          </h1>
          <p className="mt-2 text-sm text-[#64748B]">
            Sign in to chat with Zendora Support, report order or payment issues, and track your ticket updates.
          </p>
          <Link
            href="/login?next=/helpdesk"
            className="mt-5 inline-block rounded-lg bg-[#14B8A6] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#0D9488]"
          >
            Sign In to Open Helpdesk
          </Link>
        </div>
      </div>
    );
  }

  const activeChatTicket =
    tickets.find((t) => t.id === activeChatTicketId) || null;
  const selectedTicket =
    tickets.find((t) => t.id === selectedTicketId) || null;

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-[#0D9488]">
            <LifeBuoy className="h-3.5 w-3.5" />
            Zendora Customer Care
          </span>
          <h1 className="mt-2 text-2xl font-bold text-[#0B1733] sm:text-3xl">
            Zendora Helpdesk
          </h1>
          <p className="mt-1 text-sm text-[#64748B]">
            Get help with orders, payments, deliveries, or refunds via live chat, complaint form, or support email.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void refreshSilently()}
            disabled={refreshing}
            title="Check for latest support replies and ticket status updates"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-xs font-semibold text-[#0B1733] hover:bg-[#F3F6FA] disabled:opacity-60"
          >
            <RotateCcw className={`h-3.5 w-3.5 text-[#14B8A6] ${refreshing ? "animate-spin" : ""}`} />
            <span>{refreshing ? "Checking..." : "Refresh Updates"}</span>
          </button>

          <button
            type="button"
            onClick={() => setShowSidePanel((prev) => !prev)}
            title={
              showSidePanel
                ? "Hide Ticket History & Refund panel"
                : "Show Ticket History & Refund panel"
            }
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors ${
              showSidePanel
                ? "border-[#D8DEE8] bg-white text-[#0B1733] hover:bg-[#F3F6FA]"
                : "border-[#14B8A6] bg-teal-50 text-[#0F766E] hover:bg-teal-100/70"
            }`}
          >
            {showSidePanel ? (
              <PanelRightClose className="h-3.5 w-3.5 text-[#64748B]" />
            ) : (
              <PanelRightOpen className="h-3.5 w-3.5 text-[#14B8A6]" />
            )}
            <span>
              {showSidePanel ? "Hide History" : `Ticket History (${tickets.length})`}
            </span>
          </button>

          <Link
            href="/orders"
            className="rounded-lg border border-[#D8DEE8] bg-white px-4 py-2 text-xs font-semibold text-[#0B1733] hover:bg-[#F3F6FA]"
          >
            View Orders &amp; Payments
          </Link>
        </div>
      </div>

      {error && (
        <div className="mt-5 rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700">
          {error}
        </div>
      )}

      {successBanner && (
        <div className="mt-5 flex items-center gap-2 rounded-xl border border-teal-200 bg-teal-50 p-3.5 text-sm font-medium text-[#0B1733]">
          <CheckCircle2 className="h-4 w-4 flex-shrink-0 text-[#14B8A6]" />
          <span>{successBanner}</span>
        </div>
      )}

      <div className="mt-8 grid gap-8 lg:grid-cols-12">
        {/* Left Column: Support Channels */}
        <div className={`space-y-5 ${showSidePanel ? "lg:col-span-7" : "lg:col-span-12"}`}>
          {/* Channel Switcher */}
          <div className="grid grid-cols-3 gap-2 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-1.5">
            <button
              type="button"
              onClick={() => setMode("chat")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2.5 text-xs font-semibold transition-colors sm:text-sm ${
                mode === "chat"
                  ? "bg-[#0B1733] text-white shadow-sm"
                  : "text-[#0B1733] hover:bg-white/70"
              }`}
            >
              <MessageSquare className="h-4 w-4" />
              Support Chat
            </button>
            <button
              type="button"
              onClick={() => setMode("form")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2.5 text-xs font-semibold transition-colors sm:text-sm ${
                mode === "form"
                  ? "bg-[#0B1733] text-white shadow-sm"
                  : "text-[#0B1733] hover:bg-white/70"
              }`}
            >
              <ClipboardList className="h-4 w-4" />
              Complaint Form
            </button>
            <button
              type="button"
              onClick={() => setMode("email")}
              className={`flex items-center justify-center gap-1.5 rounded-lg py-2.5 text-xs font-semibold transition-colors sm:text-sm ${
                mode === "email"
                  ? "bg-[#0B1733] text-white shadow-sm"
                  : "text-[#0B1733] hover:bg-white/70"
              }`}
            >
              <Mail className="h-4 w-4" />
              Email Support
            </button>
          </div>

          {/* Channel A: Support Chat */}
          {mode === "chat" && (
            <div className="flex flex-col overflow-hidden rounded-2xl border border-[#D8DEE8] bg-white shadow-sm">
              <div className="flex items-center justify-between border-b border-[#D8DEE8] bg-[#0B1733] px-5 py-3.5 text-white">
                <div>
                  <p className="text-sm font-semibold">Zendora Support Assistant</p>
                  <p className="text-xs text-slate-300">
                    {activeChatTicket
                      ? `Ticket ${activeChatTicket.ticket_number} · ${activeChatTicket.customer_safe_status}`
                      : "Ask about products, store policies, or your orders — or share an issue to open a ticket."}
                  </p>
                </div>
                {activeChatTicket && (
                  <button
                    type="button"
                    onClick={() => {
                      setActiveChatTicketId(null);
                      setChatClarificationPrompt(null);
                    }}
                    className="rounded-lg border border-white/20 px-2.5 py-1 text-xs font-medium hover:bg-white/10"
                  >
                    New Chat
                  </button>
                )}
              </div>

              {/* Context selector & optional transaction/refund ref so customer can link any proof cleanly */}
              {!activeChatTicket && (
                <div className="border-b border-[#D8DEE8] bg-[#F3F6FA] px-5 py-3">
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {context &&
                      (context.orders.length > 0 ||
                        context.payments.length > 0 ||
                        context.refunds.length > 0) && (
                        <div>
                          <label className="block text-xs font-semibold text-[#0B1733]">
                            Related Order, Payment, or Refund (Optional)
                          </label>
                          <select
                            value={selectedRefValue}
                            onChange={(e) => setSelectedRefValue(e.target.value)}
                            className="mt-1.5 w-full rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                          >
                            <option value="">Select an order, payment, or refund (optional)</option>
                            {context.payments.map((p) => (
                              <option key={`payment:${p.id}`} value={`payment:${p.id}`}>
                                Payment {p.payment_ref} · {formatINR(p.amount)} · {p.status}
                                {!p.order_id ? " (No order linked)" : ""}
                              </option>
                            ))}
                            {context.orders.map((o) => (
                              <option key={`order:${o.id}`} value={`order:${o.id}`}>
                                Order {o.order_number} · {formatINR(o.total_amount)} · {o.status}
                              </option>
                            ))}
                            {context.refunds.map((r) => (
                              <option key={`refund:${r.id}`} value={`refund:${r.id}`}>
                                Refund {r.refund_ref} · {formatINR(r.amount)} · {r.status}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}
                    <div
                      className={
                        !context ||
                        (context.orders.length === 0 &&
                          context.payments.length === 0 &&
                          context.refunds.length === 0)
                          ? "sm:col-span-2"
                          : ""
                      }
                    >
                      <label className="block text-xs font-semibold text-[#0B1733]">
                        Transaction / Refund / UTR ID (Optional)
                      </label>
                      <input
                        type="text"
                        value={txReference}
                        onChange={(e) => setTxReference(e.target.value)}
                        placeholder="e.g. UTR..., TXN..., ZND-REF-..., or CHK-..."
                        className="mt-1.5 w-full rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Chat Thread */}
              <div className="max-h-[380px] min-h-[260px] space-y-3 overflow-y-auto p-5">
                <div className="max-w-[85%] rounded-2xl rounded-tl-sm bg-[#F3F6FA] px-4 py-3 text-sm text-[#0B1733]">
                  Hi {user?.full_name.split(" ")[0] || "there"}! How can Zendora Support help you today?
                </div>

                {!activeChatTicket && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {QUICK_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => setChatInput(prompt)}
                        className="rounded-full border border-[#D8DEE8] bg-white px-3 py-1.5 text-xs text-[#0B1733] transition-colors hover:border-[#14B8A6] hover:bg-teal-50"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                )}

                {activeChatTicket?.messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex ${
                      msg.sender_type === "customer" ? "justify-end" : "justify-start"
                    }`}
                  >
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
                        msg.sender_type === "customer"
                          ? "rounded-tr-sm bg-[#14B8A6] text-white"
                          : "rounded-tl-sm bg-[#F3F6FA] text-[#0B1733]"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{msg.message}</p>
                      <MessageEvidenceView
                        attachments={msg.attachments}
                        transactionReference={msg.transaction_reference}
                        isCustomerBubble={msg.sender_type === "customer"}
                        onPreview={setPreviewAttachment}
                      />
                      {msg.sender_type === "support" &&
                        msg.recommended_products &&
                        msg.recommended_products.length > 0 && (
                          <div className="mt-3 grid gap-2 sm:grid-cols-2">
                            {msg.recommended_products.map((prod) => (
                              <Link
                                key={prod.id}
                                href={`/products/${prod.slug}`}
                                className="flex items-center gap-2.5 rounded-xl border border-[#D8DEE8] bg-white p-2 text-left transition-colors hover:border-[#14B8A6]"
                              >
                                {prod.image_url ? (
                                  <img
                                    src={prod.image_url}
                                    alt={prod.name}
                                    className="h-12 w-12 flex-shrink-0 rounded-lg border border-[#D8DEE8] object-cover"
                                  />
                                ) : (
                                  <div className="flex h-12 w-12 flex-shrink-0 items-center justify-center rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] text-[#64748B]">
                                    <Package className="h-5 w-5" />
                                  </div>
                                )}
                                <div className="min-w-0 flex-1">
                                  <p className="truncate text-xs font-bold text-[#0B1733]">
                                    {prod.name}
                                  </p>
                                  <p className="mt-0.5 text-[11px] font-semibold text-[#0F766E]">
                                    {formatINR(prod.price)}{" "}
                                    <span className="font-normal text-[#64748B]">
                                      ·{" "}
                                      {prod.stock_quantity > 0
                                        ? `${prod.stock_quantity} in stock`
                                        : "Out of stock"}
                                    </span>
                                  </p>
                                  <p className="text-[10px] font-medium text-[#14B8A6]">
                                    View product &rarr;
                                  </p>
                                </div>
                              </Link>
                            ))}
                          </div>
                        )}
                      <p
                        className={`mt-1 text-[10px] ${
                          msg.sender_type === "customer"
                            ? "text-teal-50"
                            : "text-[#64748B]"
                        }`}
                      >
                        {msg.sender_type === "customer" ? "You" : "Zendora Support"} ·{" "}
                        {formatDate(msg.created_at)}
                      </p>
                    </div>
                  </div>
                ))}

                {chatClarificationPrompt && (
                  <div className="max-w-[85%] rounded-2xl rounded-tl-sm border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                    {chatClarificationPrompt}
                  </div>
                )}
              </div>

              {/* Chat Input with Screenshot Attachment & Follow-Up Transaction ID */}
              <form
                onSubmit={handleChatSend}
                className="space-y-2 border-t border-[#D8DEE8] p-3"
              >
                {activeChatTicket && showChatTxInput && (
                  <div className="flex items-center gap-2">
                    <ReceiptText className="h-3.5 w-3.5 flex-shrink-0 text-[#14B8A6]" />
                    <input
                      type="text"
                      value={txReference}
                      onChange={(e) => setTxReference(e.target.value)}
                      placeholder="Transaction / Refund / UTR ID (e.g. UTR..., ZND-REF-...)"
                      className="flex-1 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                    />
                  </div>
                )}

                <AttachmentPreviewStrip
                  attachments={chatAttachments}
                  onRemove={(idx) =>
                    setChatAttachments((prev) => prev.filter((_, i) => i !== idx))
                  }
                  onPreview={setPreviewAttachment}
                />

                <div className="flex flex-wrap items-center gap-2">
                  <AttachScreenshotButton
                    compact
                    disabled={submitting}
                    count={chatAttachments.length}
                    onSelectFiles={(files) =>
                      void appendCompressedFiles(files, chatAttachments, setChatAttachments)
                    }
                  />
                  {activeChatTicket && (
                    <button
                      type="button"
                      onClick={() => setShowChatTxInput((v) => !v)}
                      title="Attach a Transaction ID or Refund Ref"
                      className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-2 text-xs font-medium transition-colors ${
                        showChatTxInput
                          ? "border-[#14B8A6] bg-teal-50 text-[#0F766E]"
                          : "border-[#D8DEE8] bg-[#F3F6FA] text-[#0B1733] hover:border-[#14B8A6]"
                      }`}
                    >
                      <ReceiptText className="h-3.5 w-3.5 text-[#14B8A6]" />
                      <span className="hidden sm:inline">UTR/Ref</span>
                    </button>
                  )}
                  <input
                    type="text"
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    onPaste={(e) => {
                      const items = e.clipboardData?.files;
                      if (items && items.length > 0) {
                        const imgs = Array.from(items).filter((f) =>
                          f.type.startsWith("image/")
                        );
                        if (imgs.length > 0) {
                          e.preventDefault();
                          void appendCompressedFiles(
                            items,
                            chatAttachments,
                            setChatAttachments
                          );
                        }
                      }
                    }}
                    placeholder={
                      activeChatTicket
                        ? "Reply or paste/attach a screenshot..."
                        : "Ask anything, share a screenshot, or report an issue..."
                    }
                    className="min-w-[160px] flex-1 rounded-lg border border-[#D8DEE8] px-3.5 py-2.5 text-sm text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={
                      submitting ||
                      (!chatInput.trim() &&
                        chatAttachments.length === 0 &&
                        !txReference.trim())
                    }
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#14B8A6] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
                  >
                    <Send className="h-4 w-4" />
                    Send
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* Channel B: Structured Complaint Form */}
          {mode === "form" && (
            <form
              onSubmit={handleComplaintFormSubmit}
              className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm"
            >
              <div>
                <h2 className="text-lg font-bold text-[#0B1733]">Submit a Complaint</h2>
                <p className="text-xs text-[#64748B]">
                  Choose the issue type and provide details so our team can assist you quickly.
                </p>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Issue Category
                </label>
                <select
                  value={formIssueType}
                  onChange={(e) => setFormIssueType(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-sm text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                >
                  {ISSUE_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>

              {context &&
                (context.orders.length > 0 ||
                  context.payments.length > 0 ||
                  context.refunds.length > 0) && (
                <div>
                  <label className="block text-xs font-semibold text-[#0B1733]">
                    Affected Order, Payment, or Refund (Optional)
                  </label>
                  <select
                    value={selectedRefValue}
                    onChange={(e) => setSelectedRefValue(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#D8DEE8] bg-white px-3 py-2 text-sm text-[#0B1733] focus:border-[#14B8A6] focus:outline-none"
                  >
                    <option value="">None selected</option>
                    {context.payments.map((p) => (
                      <option key={`form-pay:${p.id}`} value={`payment:${p.id}`}>
                        Payment {p.payment_ref} · {formatINR(p.amount)}
                        {!p.order_id ? " (No order linked)" : ""}
                      </option>
                    ))}
                    {context.orders.map((o) => (
                      <option key={`form-ord:${o.id}`} value={`order:${o.id}`}>
                        Order {o.order_number} · {formatINR(o.total_amount)} · {o.status}
                      </option>
                    ))}
                    {context.refunds.map((r) => (
                      <option key={`form-ref:${r.id}`} value={`refund:${r.id}`}>
                        Refund {r.refund_ref} · {formatINR(r.amount)} · {r.status}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Transaction / Refund / UTR ID (Optional)
                </label>
                <input
                  type="text"
                  value={txReference}
                  onChange={(e) => setTxReference(e.target.value)}
                  placeholder="e.g. UTR..., TXN..., ZND-REF-..., or CHK-..."
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Subject
                </label>
                <input
                  type="text"
                  value={formSubject}
                  onChange={(e) => setFormSubject(e.target.value)}
                  placeholder={formIssueType}
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Complaint Details
                </label>
                <textarea
                  required
                  minLength={5}
                  rows={4}
                  value={formMessage}
                  onChange={(e) => setFormMessage(e.target.value)}
                  placeholder="Describe what happened and what resolution you need..."
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] p-3 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#0B1733]">
                    Payment / Error Screenshots (Optional)
                  </span>
                  <AttachScreenshotButton
                    disabled={submitting}
                    count={formAttachments.length}
                    onSelectFiles={(files) =>
                      void appendCompressedFiles(files, formAttachments, setFormAttachments)
                    }
                  />
                </div>
                <AttachmentPreviewStrip
                  attachments={formAttachments}
                  onRemove={(idx) =>
                    setFormAttachments((prev) => prev.filter((_, i) => i !== idx))
                  }
                  onPreview={setPreviewAttachment}
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-lg bg-[#14B8A6] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#0D9488] disabled:opacity-50"
              >
                {submitting ? "Submitting..." : "Submit Complaint"}
              </button>
            </form>
          )}

          {/* Channel C: Simulated Email Support */}
          {mode === "email" && (
            <form
              onSubmit={handleEmailSubmit}
              className="space-y-4 rounded-2xl border border-[#D8DEE8] bg-white p-6 shadow-sm"
            >
              <div>
                <h2 className="text-lg font-bold text-[#0B1733]">Email Zendora Support</h2>
                <p className="text-xs text-[#64748B]">
                  Send an email complaint directly into your Zendora Helpdesk ticket queue.
                </p>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Your Email Address
                </label>
                <input
                  type="email"
                  required
                  value={emailAddress}
                  onChange={(e) => setEmailAddress(e.target.value)}
                  placeholder="you@example.com"
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Subject
                </label>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={emailSubject}
                  onChange={(e) => setEmailSubject(e.target.value)}
                  placeholder="Missing order confirmation"
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-semibold text-[#0B1733]">
                    Order / Payment Ref (Optional)
                  </label>
                  <input
                    type="text"
                    value={emailRef}
                    onChange={(e) => setEmailRef(e.target.value)}
                    placeholder="e.g. ZND-ORD-... or ZND-PAY-..."
                    className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#0B1733]">
                    Transaction / Refund / UTR ID (Optional)
                  </label>
                  <input
                    type="text"
                    value={emailTxRef}
                    onChange={(e) => setEmailTxRef(e.target.value)}
                    placeholder="e.g. UTR..., TXN..., ZND-REF-..."
                    className="mt-1 w-full rounded-lg border border-[#D8DEE8] px-3 py-2 text-sm focus:border-[#14B8A6] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#0B1733]">
                  Message
                </label>
                <textarea
                  required
                  minLength={5}
                  rows={4}
                  value={emailMessage}
                  onChange={(e) => setEmailMessage(e.target.value)}
                  placeholder="Write your email message to Zendora Support..."
                  className="mt-1 w-full rounded-lg border border-[#D8DEE8] p-3 text-sm focus:border-[#14B8A6] focus:outline-none"
                />
              </div>

              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#0B1733]">
                    Attachments / Screenshots (Optional)
                  </span>
                  <AttachScreenshotButton
                    disabled={submitting}
                    count={emailAttachments.length}
                    onSelectFiles={(files) =>
                      void appendCompressedFiles(files, emailAttachments, setEmailAttachments)
                    }
                  />
                </div>
                <AttachmentPreviewStrip
                  attachments={emailAttachments}
                  onRemove={(idx) =>
                    setEmailAttachments((prev) => prev.filter((_, i) => i !== idx))
                  }
                  onPreview={setPreviewAttachment}
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-lg bg-[#0B1733] py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-50"
              >
                {submitting ? "Sending Email..." : "Send Support Email"}
              </button>
            </form>
          )}
        </div>

        {/* Right Column: Customer Ticket History & Refund Status */}
        {showSidePanel && (
        <div className="space-y-6 lg:col-span-5">
          <div className="rounded-2xl border border-[#D8DEE8] bg-white p-5 shadow-sm">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="flex items-center gap-1.5 text-base font-bold text-[#0B1733]">
                  <History className="h-4 w-4 text-[#14B8A6]" />
                  Your Ticket History ({tickets.length})
                </h2>
                <p className="mt-0.5 text-xs text-[#64748B]">
                  Select a ticket to view status updates and replies.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowSidePanel(false)}
                title="Hide Ticket History panel"
                aria-label="Hide Ticket History panel"
                className="rounded-md p-1.5 text-[#64748B] transition-colors hover:bg-[#F3F6FA] hover:text-[#0B1733]"
              >
                <PanelRightClose className="h-4 w-4" />
              </button>
            </div>

            {loading ? (
              <div className="mt-4 space-y-2">
                {[1, 2].map((s) => (
                  <div
                    key={s}
                    className="h-16 animate-pulse rounded-xl bg-[#F3F6FA]"
                  />
                ))}
              </div>
            ) : tickets.length === 0 ? (
              <div className="mt-4 rounded-xl border border-[#D8DEE8] bg-[#F3F6FA] p-5 text-center text-xs text-[#64748B]">
                You haven&apos;t submitted any support tickets yet.
              </div>
            ) : (
              <div className="mt-4 max-h-[260px] space-y-2.5 overflow-y-auto pr-1">
                {tickets.map((t) => {
                  const isSelected = t.id === selectedTicket?.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setSelectedTicketId(t.id)}
                      className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                        isSelected
                          ? "border-[#14B8A6] bg-teal-50/40"
                          : "border-[#D8DEE8] bg-white hover:bg-[#F3F6FA]"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-bold text-[#0B1733]">
                          {t.ticket_number}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded-full bg-[#F3F6FA] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#64748B]">
                            {t.channel === "email_sim" ? "Email" : "Chat"}
                          </span>
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${ticketStatusStyle(
                              t.status
                            )}`}
                          >
                            {t.status.replace("_", " ")}
                          </span>
                        </div>
                      </div>
                      <p className="mt-1 line-clamp-1 text-sm font-semibold text-[#0B1733]">
                        {t.subject}
                      </p>
                      <p className="mt-0.5 text-xs text-[#64748B]">
                        {t.customer_safe_status}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}

            {/* Selected Ticket Details */}
            {selectedTicket && (
              <div className="mt-5 border-t border-[#D8DEE8] pt-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-bold text-[#0B1733]">
                    {selectedTicket.ticket_number}
                  </p>
                  <span className="text-[11px] text-[#64748B]">
                    {formatDate(selectedTicket.created_at)}
                  </span>
                </div>
                <p className="mt-1 text-xs font-medium text-[#0D9488]">
                  Status: {selectedTicket.customer_safe_status}
                </p>
                {selectedTicket.support_guidance && (
                  <div className="mt-2 rounded-lg border border-teal-200 bg-teal-50/70 p-2.5 text-[11px] text-[#0B1733]">
                    <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                      <span className="rounded bg-white px-2 py-0.5 text-[10px] text-[#0D9488]">
                        {selectedTicket.support_guidance.attention_tier}
                      </span>
                      <span className="rounded bg-white px-2 py-0.5 text-[10px] text-[#0B1733]">
                        Complexity: {selectedTicket.support_guidance.handling_complexity}
                      </span>
                      <span className="rounded bg-white px-2 py-0.5 text-[10px] text-[#64748B]">
                        Window: {selectedTicket.support_guidance.handling_window}
                      </span>
                    </div>
                    <p className="mt-1 text-[#334155]">
                      {selectedTicket.support_guidance.guidance_note}
                    </p>
                  </div>
                )}
                {selectedTicket.transaction_reference && (
                  <p className="mt-1 inline-flex items-center gap-1 rounded bg-[#F3F6FA] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#0B1733]">
                    <ReceiptText className="h-3 w-3 text-[#14B8A6]" />
                    Ref: {selectedTicket.transaction_reference}
                  </p>
                )}

                <div className="mt-3 max-h-48 space-y-2 overflow-y-auto rounded-xl bg-[#F3F6FA] p-3">
                  {selectedTicket.messages.map((m) => (
                    <div
                      key={m.id}
                      className={`rounded-lg px-3 py-2 text-xs ${
                        m.sender_type === "customer"
                          ? "bg-white text-[#0B1733]"
                          : "border border-teal-200 bg-teal-50 text-[#0B1733]"
                      }`}
                    >
                      <p className="font-semibold">
                        {m.sender_type === "customer" ? "You" : "Zendora Support"}
                      </p>
                      <p className="mt-0.5 whitespace-pre-wrap">{m.message}</p>
                      <MessageEvidenceView
                        attachments={m.attachments}
                        transactionReference={m.transaction_reference}
                        onPreview={setPreviewAttachment}
                      />
                      {m.sender_type === "support" &&
                        m.recommended_products &&
                        m.recommended_products.length > 0 && (
                          <div className="mt-2 grid gap-1.5">
                            {m.recommended_products.map((prod) => (
                              <Link
                                key={`hist-${m.id}-${prod.id}`}
                                href={`/products/${prod.slug}`}
                                className="flex items-center gap-2 rounded-lg border border-[#D8DEE8] bg-white p-1.5 hover:border-[#14B8A6]"
                              >
                                {prod.image_url ? (
                                  <img
                                    src={prod.image_url}
                                    alt={prod.name}
                                    className="h-9 w-9 flex-shrink-0 rounded object-cover"
                                  />
                                ) : (
                                  <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded bg-[#F3F6FA] text-[#64748B]">
                                    <Package className="h-4 w-4" />
                                  </div>
                                )}
                                <div className="min-w-0 flex-1">
                                  <p className="truncate text-[11px] font-semibold text-[#0B1733]">
                                    {prod.name}
                                  </p>
                                  <p className="text-[10px] text-[#0F766E]">
                                    {formatINR(prod.price)} · View product &rarr;
                                  </p>
                                </div>
                              </Link>
                            ))}
                          </div>
                        )}
                    </div>
                  ))}
                </div>

                <form onSubmit={handleHistoryReply} className="mt-3 space-y-2">
                  <AttachmentPreviewStrip
                    attachments={historyAttachments}
                    onRemove={(idx) =>
                      setHistoryAttachments((prev) => prev.filter((_, i) => i !== idx))
                    }
                    onPreview={setPreviewAttachment}
                  />
                  <input
                    type="text"
                    value={historyTxRef}
                    onChange={(e) => setHistoryTxRef(e.target.value)}
                    placeholder="Optional Transaction / Refund / UTR ID"
                    className="w-full rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] px-3 py-1.5 text-xs focus:border-[#14B8A6] focus:outline-none"
                  />
                  <div className="flex gap-2">
                    <AttachScreenshotButton
                      compact
                      disabled={submitting}
                      count={historyAttachments.length}
                      onSelectFiles={(files) =>
                        void appendCompressedFiles(
                          files,
                          historyAttachments,
                          setHistoryAttachments
                        )
                      }
                    />
                    <input
                      type="text"
                      value={historyReply}
                      onChange={(e) => setHistoryReply(e.target.value)}
                      placeholder="Add a follow-up note..."
                      className="flex-1 rounded-lg border border-[#D8DEE8] px-3 py-2 text-xs focus:border-[#14B8A6] focus:outline-none"
                    />
                    <button
                      type="submit"
                      disabled={
                        submitting ||
                        (!historyReply.trim() &&
                          historyAttachments.length === 0 &&
                          !historyTxRef.trim())
                      }
                      className="rounded-lg bg-[#0B1733] px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                    >
                      Reply
                    </button>
                  </div>
                </form>
              </div>
            )}
          </div>

          {/* Support Memory & Privacy Card */}
          <form
            onSubmit={(e) => void handleSavePrivacyPrefs(e)}
            className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-5 space-y-3"
          >
            <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
              <ShieldCheck className="h-4 w-4 text-[#14B8A6]" />
              Support Memory &amp; Privacy
            </h2>
            <div>
              <label className="block text-[11px] font-semibold text-[#64748B]">
                Preferred Response Style
              </label>
              <select
                value={commPref}
                onChange={(e) =>
                  setCommPref(
                    e.target.value as
                      | "standard_concise"
                      | "detailed_updates"
                      | "priority_callback"
                  )
                }
                className="mt-1 w-full rounded-lg border border-[#D8DEE8] bg-white px-2.5 py-1.5 text-xs text-[#0B1733]"
              >
                <option value="standard_concise">Standard Concise</option>
                <option value="detailed_updates">Detailed Step-by-Step</option>
                <option value="priority_callback">Priority Follow-Up</option>
              </select>
            </div>
            <label className="flex items-start gap-2 text-xs text-[#0B1733]">
              <input
                type="checkbox"
                checked={retentionOptOut}
                onChange={(e) => setRetentionOptOut(e.target.checked)}
                className="mt-0.5 rounded border-[#D8DEE8]"
              />
              <span>Opt out of prior-ticket memory recall in automated replies</span>
            </label>
            <button
              type="submit"
              disabled={savingPrivacy}
              className="rounded-lg bg-[#0B1733] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {savingPrivacy ? "Saving..." : "Save Privacy Preferences"}
            </button>
          </form>

          {/* Refund Status Card */}
          <div className="rounded-2xl border border-[#D8DEE8] bg-[#F3F6FA] p-5">
            <h2 className="flex items-center gap-2 text-sm font-bold text-[#0B1733]">
              <RotateCcw className="h-4 w-4 text-[#14B8A6]" />
              Your Refund Status
            </h2>
            {!context || context.refunds.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">
                No refunds recorded on your account.
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {context.refunds.map((ref) => (
                  <div
                    key={ref.id}
                    className="flex items-center justify-between rounded-xl border border-[#D8DEE8] bg-white p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-[#0B1733]">{ref.refund_ref}</p>
                      <p className="text-[#64748B]">
                        Status: <span className="font-medium capitalize">{ref.status}</span> · Simulated
                      </p>
                    </div>
                    <span className="font-bold text-[#0B1733]">
                      {formatINR(ref.amount)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
        )}
      </div>
      <ScreenshotLightboxModal
        attachment={previewAttachment}
        onClose={() => setPreviewAttachment(null)}
      />
    </div>
  );
}
