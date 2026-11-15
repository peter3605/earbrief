// earbrief's email-in Worker (EAR-B8).
//
// Cloudflare Email Routing delivers each message sent to the ingest address
// here. The Worker:
//   1. drops it silently unless the envelope sender is on ALLOWED_SENDERS, so
//      a leaked address yields nothing and tells a spammer nothing;
//   2. refuses anything over MAX_BYTES;
//   3. posts the raw RFC 822 bytes to WEBHOOK_URL with
//      `Authorization: Bearer <EMAIL_IN_SECRET>`;
//   4. bounces the message (setReject) if the webhook does not answer 2xx, so
//      the person who forwarded it learns it did not land.
//
// Parsing is the webhook's job (src/earbrief/email_in.py), where it is tested
// against saved newsletters; this stays small enough to read in one go.

// Matches email_in.MAX_EMAIL_BYTES on the webhook.
export const MAX_BYTES = 5_000_000;

// Lowercased, with a +tag dropped from the local part, so Gmail's auto-forward
// envelope sender `me+caf_=...@gmail.com` matches an allowlisted `me@gmail.com`.
export function normalizeAddress(address) {
  const value = String(address || "").trim().toLowerCase();
  const at = value.lastIndexOf("@");
  if (at <= 0) return "";
  const local = value.slice(0, at).split("+")[0];
  return `${local}@${value.slice(at + 1)}`;
}

export function allowedSenders(env) {
  return new Set(
    String(env.ALLOWED_SENDERS || "")
      .split(",")
      .map(normalizeAddress)
      .filter(Boolean),
  );
}

export async function handleEmail(message, env, fetchImpl = fetch) {
  const allowed = allowedSenders(env);
  const sender = normalizeAddress(message.from);
  if (!sender || !allowed.has(sender)) {
    // Not a reject: a bounce would confirm the address exists.
    console.log("email-in: dropped a message from a sender not on the allowlist");
    return "dropped";
  }
  if (!env.EMAIL_IN_SECRET || !env.WEBHOOK_URL) {
    message.setReject("earbrief email-in is not configured");
    return "rejected";
  }
  if (message.rawSize > MAX_BYTES) {
    message.setReject(`message too large for earbrief (${message.rawSize} bytes)`);
    return "rejected";
  }

  const raw = await new Response(message.raw).arrayBuffer();
  let response;
  try {
    response = await fetchImpl(env.WEBHOOK_URL, {
      method: "POST",
      headers: {
        authorization: `Bearer ${env.EMAIL_IN_SECRET}`,
        "content-type": "message/rfc822",
      },
      body: raw,
    });
  } catch (error) {
    console.log(`email-in: webhook unreachable: ${error}`);
    message.setReject("earbrief could not be reached; try again later");
    return "rejected";
  }
  if (!response.ok) {
    console.log(`email-in: webhook answered ${response.status}`);
    message.setReject(`earbrief refused the message (HTTP ${response.status})`);
    return "rejected";
  }
  console.log(`email-in: delivered (${response.status})`);
  return "delivered";
}

export default {
  async email(message, env, _ctx) {
    await handleEmail(message, env);
  },
};
