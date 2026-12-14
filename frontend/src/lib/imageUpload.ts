import type { TicketAttachment } from "./types";

export const MAX_ATTACHMENTS = 2;
const MAX_RAW_FILE_BYTES = 10 * 1024 * 1024;
const MAX_DATA_URL_CHARS = 420_000;

function loadImageElement(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Could not decode image file."));
    img.src = src;
  });
}

function encodeCanvas(
  img: HTMLImageElement,
  maxDim: number,
  mimeType: "image/jpeg" | "image/webp" | "image/png",
  quality: number
): string {
  const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
  const width = Math.max(1, Math.round((img.width || 1) * scale));
  const height = Math.max(1, Math.round((img.height || 1) * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Browser canvas is unavailable.");
  }
  if (mimeType === "image/jpeg") {
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, width, height);
  }
  ctx.drawImage(img, 0, 0, width, height);
  return canvas.toDataURL(mimeType, quality);
}

/**
 * Resize and compress a screenshot cleanly before sending to backend or fallback queue.
 */
export async function compressScreenshotFile(
  file: File
): Promise<TicketAttachment> {
  const allowed = new Set(["image/png", "image/jpeg", "image/webp"]);
  if (!allowed.has(file.type)) {
    throw new Error(
      `Unsupported image type (${file.type || "unknown"}). Please upload a PNG, JPG, or WebP screenshot.`
    );
  }
  if (file.size > MAX_RAW_FILE_BYTES) {
    throw new Error("Screenshot must be smaller than 10 MB.");
  }

  const objectUrl = URL.createObjectURL(file);
  try {
    const img = await loadImageElement(objectUrl);

    const attempts: Array<{
      maxDim: number;
      mime: "image/jpeg" | "image/webp" | "image/png";
      quality: number;
    }> = [
      {
        maxDim: 1080,
        mime: file.type === "image/png" ? "image/png" : "image/jpeg",
        quality: 0.82,
      },
      { maxDim: 960, mime: "image/jpeg", quality: 0.78 },
      { maxDim: 760, mime: "image/jpeg", quality: 0.65 },
      { maxDim: 560, mime: "image/jpeg", quality: 0.55 },
    ];

    for (const attempt of attempts) {
      const dataUrl = encodeCanvas(
        img,
        attempt.maxDim,
        attempt.mime,
        attempt.quality
      );
      if (dataUrl.length <= MAX_DATA_URL_CHARS) {
        const approxBytes = Math.round((dataUrl.split(",")[1]?.length || 0) * 0.75);
        return {
          name: file.name.slice(0, 100) || "screenshot.jpg",
          mime_type: attempt.mime,
          size_bytes: Math.max(1, approxBytes),
          data_url: dataUrl,
        };
      }
    }

    throw new Error(
      "Screenshot could not be compressed under the upload size limit. Please crop or choose a smaller image."
    );
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
