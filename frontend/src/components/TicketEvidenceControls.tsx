"use client";

import React, { useEffect } from "react";
import { Image as ImageIcon, Paperclip, ReceiptText, X } from "lucide-react";
import type { TicketAttachment } from "@/lib/types";

export function AttachmentPreviewStrip({
  attachments,
  onRemove,
  onPreview,
}: {
  attachments: TicketAttachment[];
  onRemove: (idx: number) => void;
  onPreview: (att: TicketAttachment) => void;
}) {
  if (attachments.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {attachments.map((att, idx) => (
        <div
          key={`${att.name}-${idx}`}
          className="group relative flex items-center gap-2 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] p-1.5 pr-6 text-xs text-[#0B1733]"
        >
          <button
            type="button"
            onClick={() => onPreview(att)}
            className="flex items-center gap-2 text-left"
            title="Click to zoom screenshot"
          >
            <img
              src={att.data_url}
              alt={att.name}
              className="h-9 w-9 rounded border border-[#D8DEE8] object-cover"
            />
            <div className="max-w-[140px]">
              <p className="truncate font-semibold">{att.name}</p>
              {att.size_bytes && (
                <p className="text-[10px] text-[#64748B]">
                  {Math.max(1, Math.round(att.size_bytes / 1024))} KB
                </p>
              )}
            </div>
          </button>
          <button
            type="button"
            onClick={() => onRemove(idx)}
            aria-label={`Remove ${att.name}`}
            className="absolute right-1 top-1 rounded-full bg-white p-0.5 text-[#64748B] shadow-sm hover:bg-red-50 hover:text-red-600"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      ))}
    </div>
  );
}

export function MessageEvidenceView({
  attachments,
  transactionReference,
  isCustomerBubble = false,
  onPreview,
}: {
  attachments?: TicketAttachment[];
  transactionReference?: string | null;
  isCustomerBubble?: boolean;
  onPreview: (att: TicketAttachment) => void;
}) {
  const hasAtts = Boolean(attachments && attachments.length > 0);
  const hasTx = Boolean(transactionReference && transactionReference.trim());
  if (!hasAtts && !hasTx) return null;

  return (
    <div className="mt-2 space-y-2">
      {hasTx && (
        <div
          className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${
            isCustomerBubble
              ? "bg-white/20 text-white"
              : "border border-[#D8DEE8] bg-white text-[#0B1733]"
          }`}
        >
          <ReceiptText className="h-3 w-3 flex-shrink-0" />
          <span>Ref: {transactionReference}</span>
        </div>
      )}
      {hasAtts && (
        <div className="grid grid-cols-2 gap-2">
          {attachments!.map((att, idx) => (
            <button
              key={`${att.name}-${idx}`}
              type="button"
              onClick={() => onPreview(att)}
              className="group overflow-hidden rounded-lg border border-black/15 bg-white text-left transition-transform hover:scale-[1.01]"
              title="Click to view full screenshot"
            >
              <img
                src={att.data_url}
                alt={att.name}
                className="h-24 w-full object-cover"
              />
              <div className="flex items-center gap-1 px-2 py-1 text-[10px] text-[#0B1733]">
                <ImageIcon className="h-3 w-3 flex-shrink-0 text-[#14B8A6]" />
                <span className="truncate">{att.name}</span>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function AttachScreenshotButton({
  disabled,
  count,
  max = 2,
  onSelectFiles,
  compact = false,
}: {
  disabled?: boolean;
  count: number;
  max?: number;
  onSelectFiles: (files: FileList | null) => void;
  compact?: boolean;
}) {
  const atLimit = count >= max;
  return (
    <label
      className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#D8DEE8] bg-[#F3F6FA] font-medium text-[#0B1733] transition-colors hover:border-[#14B8A6] hover:bg-teal-50 ${
        compact ? "px-2.5 py-2 text-xs" : "px-3 py-2 text-xs"
      } ${disabled || atLimit ? "cursor-not-allowed opacity-50" : ""}`}
      title={
        atLimit
          ? `Maximum ${max} screenshots attached`
          : "Attach PNG, JPG, or WebP screenshot"
      }
    >
      <Paperclip className="h-3.5 w-3.5 text-[#14B8A6]" />
      <span>
        {compact
          ? count > 0
            ? `Screenshot (${count}/${max})`
            : "Screenshot"
          : atLimit
          ? `Max ${max} screenshots attached`
          : `Attach Screenshot (${count}/${max})`}
      </span>
      <input
        type="file"
        accept="image/png,image/jpeg,image/webp"
        multiple
        disabled={disabled || atLimit}
        className="hidden"
        onChange={(e) => {
          onSelectFiles(e.target.files);
          e.target.value = "";
        }}
      />
    </label>
  );
}

export function ScreenshotLightboxModal({
  attachment,
  onClose,
}: {
  attachment: TicketAttachment | null;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!attachment) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [attachment, onClose]);

  if (!attachment) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`Screenshot preview: ${attachment.name}`}
    >
      <div
        className="relative max-h-[90vh] max-w-3xl overflow-hidden rounded-2xl bg-white p-3 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-2 flex items-center justify-between gap-4 border-b border-[#D8DEE8] pb-2">
          <p className="truncate text-xs font-semibold text-[#0B1733]">
            {attachment.name}
          </p>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close preview"
            className="rounded-lg p-1 text-[#64748B] hover:bg-[#F3F6FA] hover:text-[#0B1733]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <img
          src={attachment.data_url}
          alt={attachment.name}
          className="max-h-[75vh] w-auto max-w-full rounded-lg object-contain"
        />
      </div>
    </div>
  );
}
