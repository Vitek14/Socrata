import { baseUrl } from "./client";

export interface SocraticStreamHandlers {
  onDelta?: (text: string) => void;
  onMeta?: (data: Record<string, unknown>) => void;
  onTurn?: (data: Record<string, unknown>) => void;
  onDone?: (data: Record<string, unknown>) => void;
  onError?: (detail: string) => void;
}

/**
 * Consume the SSE dialogue stream.
 *
 * Uses fetch + ReadableStream so the same code works in the browser and in a
 * future Tauri webview without a native HTTP client.
 */
export async function streamSocratic(
  path: string,
  body: unknown,
  handlers: SocraticStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${baseUrl()}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok || !response.body) {
    let detail = `Dialogue request failed (${response.status})`;
    try {
      const parsed = await response.json();
      if (typeof parsed?.detail === "string") detail = parsed.detail;
    } catch {
      /* ignore */
    }
    handlers.onError?.(detail);
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let separator = buffer.indexOf("\n\n");
    while (separator !== -1) {
      const rawBlock = buffer.slice(0, separator);
      buffer = buffer.slice(separator + 2);
      dispatchBlock(rawBlock, handlers);
      separator = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) dispatchBlock(buffer, handlers);
}

function dispatchBlock(block: string, handlers: SocraticStreamHandlers): void {
  let event = "message";
  const dataLines: string[] = [];

  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }

  const raw = dataLines.join("\n");
  if (!raw) return;

  let payload: Record<string, unknown>;
  try {
    payload = JSON.parse(raw);
  } catch {
    return;
  }

  switch (event) {
    case "delta":
      handlers.onDelta?.(String(payload.text ?? ""));
      break;
    case "meta":
      handlers.onMeta?.(payload);
      break;
    case "turn":
      handlers.onTurn?.(payload);
      break;
    case "done":
      handlers.onDone?.(payload);
      break;
    case "error":
      handlers.onError?.(String(payload.detail ?? "Unknown error"));
      break;
    default:
      break;
  }
}
