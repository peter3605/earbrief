// earbrief's email-in Worker (EAR-B8).
//
// Cloudflare Email Routing delivers each message sent to the ingest address
// here. The Worker:
//   1. drops it silently unless its envelope sender or its From: header is on
//      ALLOWED_SENDERS, so a leaked address yields nothing and tells a
//      spammer nothing;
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

// ALLOWED_SENDERS is comma-separated. Each entry is either an address
// (`me@gmail.com`, compared after normalizeAddress) or a domain (`axios.com`,
// or `@axios.com`), which also matches its subdomains, so `substack.com`
// covers `mg.substack.com`. Domains are what make subscribing a newsletter
// straight to the ingest address work: its sending address varies per message.
export function allowedSenders(env) {
  const addresses = new Set();
  const domains = new Set();
  for (const entry of String(env.ALLOWED_SENDERS || "").split(",")) {
    const value = entry.trim().toLowerCase();
    if (!value) continue;
    if (value.lastIndexOf("@") > 0) {
      const address = normalizeAddress(value);
      if (address) addresses.add(address);
    } else {
      // At least two non-empty labels: `com` or `.net` would allow everyone.
      const domain = value.replace(/^@/, "").replace(/\.$/, "");
      if (/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(domain)) domains.add(domain);
    }
  }
  return { addresses, domains };
}

export function isAllowed(address, allowed) {
  const sender = normalizeAddress(address);
  if (!sender) return false;
  if (allowed.addresses.has(sender)) return true;
  let domain = sender.slice(sender.lastIndexOf("@") + 1);
  while (domain.includes(".")) {
    if (allowed.domains.has(domain)) return true;
    domain = domain.slice(domain.indexOf(".") + 1);
  }
  return false;
}

// The address in a From: header, e.g. `Axios AM <am@axios.com>` -> am@axios.com.
export function headerAddress(value) {
  const text = String(value || "");
  const angled = text.match(/<([^<>\s]+@[^<>\s]+)>/);
  if (angled) return angled[1];
  const bare = text.match(/[^\s<>"',;:]+@[^\s<>"',;:]+/);
  return bare ? bare[0] : "";
}

export async function handleEmail(message, env, fetchImpl = fetch) {
  const allowed = allowedSenders(env);
  // The envelope sender of a newsletter is usually its mail provider's bounce
  // address (`bounce-…@mcsv.net`), while From: names the newsletter itself, so
  // either one being allowlisted lets the message through.
  const from = headerAddress(message.headers?.get?.("from"));
  if (!isAllowed(message.from, allowed) && !isAllowed(from, allowed)) {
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
