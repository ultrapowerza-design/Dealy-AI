import { createHmac, randomUUID } from "node:crypto";

const EVENT_URL = process.env.EVENT_WEBHOOK_URL || process.env.LOG_WEBHOOK_URL || "";
const EVENT_SECRET = process.env.EVENT_WEBHOOK_SECRET || process.env.LOG_WEBHOOK_SECRET || "";
const BOT_NAME = process.env.BOT_NAME || "Dealy";
const FOLLOWUP_URL = process.env.FOLLOWUP_WEBHOOK_URL || "";
const FOLLOWUP_SECRET = process.env.FOLLOWUP_WEBHOOK_SECRET || "";

function classify(row) {
  const error = String(row.error || "");
  if (row.needsFollowUp) return "handoff_required";
  if (/BLOCKED \(output\)|leak/i.test(error)) return "security_output_block";
  if (/BLOCKED/.test(error)) return "security_input_block";
  if (/GATE DOWN/i.test(error)) return "gate_down";
  if (error) return "chat_error";
  return null;
}

async function postEvent(event) {
  if (!EVENT_URL || !EVENT_SECRET) return;
  const timestamp = String(Date.now());
  const body = JSON.stringify({ ...event, secret: EVENT_SECRET });
  const signature = createHmac("sha256", EVENT_SECRET)
    .update(`${timestamp}.${body}`)
    .digest("hex");

  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const res = await fetch(EVENT_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Bot-Event": event.event,
          "X-Bot-Timestamp": timestamp,
          "X-Bot-Signature": `sha256=${signature}`
        },
        body,
        redirect: "follow",
        signal: AbortSignal.timeout(10_000)
      });
      if (res.ok) return;
      throw new Error(`HTTP ${res.status}`);
    } catch (err) {
      if (attempt === 3) {
        console.error("STAFF EVENT WEBHOOK ERROR:", err.message);
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 300 * 2 ** (attempt - 1)));
    }
  }
}

export function emitStaffEvent(row) {
  const event = classify(row);
  if (!event) return;
  const tools = (row.tools ?? []).map((tool) =>
    `${tool.name}: ${tool.args?.query ?? tool.args?.category ?? ""}`
  ).filter(Boolean);

  postEvent({
    event,
    version: 1,
    bot: BOT_NAME,
    time: row.time,
    session: row.session,
    visitor: row.visitor,
    message: {
      question: String(row.question || "").slice(0, 500),
      reply: String(row.reply || "").slice(0, 500)
    },
    data: {
      error: row.error,
      needsFollowUp: Boolean(row.needsFollowUp),
      tools
    }
  }).catch((err) => console.error("STAFF EVENT ERROR:", err.message));
}

export function followUpConfigured() {
  if (!FOLLOWUP_URL || !FOLLOWUP_SECRET) return false;
  try {
    const url = new URL(FOLLOWUP_URL);
    return url.protocol === "https:" ||
      (process.env.NODE_ENV !== "production" && url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname));
  } catch {
    return false;
  }
}

export async function sendFollowUpRequest({ requestId, name, preferredContact, contact, reason }) {
  if (!followUpConfigured()) throw new Error("Follow-up webhook is not configured");

  const event = {
    event: "followup_requested",
    version: 1,
    requestId: requestId || randomUUID(),
    bot: BOT_NAME,
    time: new Date().toISOString(),
    notification: {
      channel: "email",
      recipient: process.env.FOLLOWUP_EMAIL || "support@dealy.co.za"
    },
    customer: { name, preferredContact, contact, reason, consent: true }
  };
  const timestamp = String(Date.now());
  const body = JSON.stringify({ ...event, secret: FOLLOWUP_SECRET });
  const signature = createHmac("sha256", FOLLOWUP_SECRET)
    .update(`${timestamp}.${body}`)
    .digest("hex");
  let lastError;

  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const response = await fetch(FOLLOWUP_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Bot-Event": event.event,
          "X-Bot-Timestamp": timestamp,
          "X-Bot-Signature": `sha256=${signature}`,
          "Idempotency-Key": event.requestId
        },
        body,
        redirect: "follow",
        signal: AbortSignal.timeout(10_000)
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return event.requestId;
    } catch (err) {
      lastError = err;
      if (attempt < 3) await new Promise((resolve) => setTimeout(resolve, 300 * 2 ** (attempt - 1)));
    }
  }

  throw lastError;
}
