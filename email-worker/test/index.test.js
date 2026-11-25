// node --test (Node 20+). No dependencies: the message and fetch are fakes
// shaped like the Workers runtime's ForwardableEmailMessage and fetch.
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  MAX_BYTES,
  allowedSenders,
  handleEmail,
  headerAddress,
  isAllowed,
  normalizeAddress,
} from "../src/index.js";

const ENV = {
  ALLOWED_SENDERS: "Peter@Example.com, other@example.org",
  EMAIL_IN_SECRET: "s3cret",
  WEBHOOK_URL: "https://earbrief.example/email-in",
};
const RAW = "From: a@b.c\r\nSubject: Hi\r\nMessage-ID: <1@b.c>\r\n\r\nBody\r\n";

function fakeMessage(from, raw = RAW, rawSize = raw.length, headerFrom = null) {
  return {
    from,
    headers: new Headers(headerFrom === null ? {} : { from: headerFrom }),
    rawSize,
    raw: new Blob([raw]).stream(),
    rejected: null,
    setReject(reason) {
      this.rejected = reason;
    },
  };
}

function fakeFetch(status = 200) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url, init });
    return new Response("{}", { status });
  };
  return { calls, impl };
}

test("normalizes case and drops a +tag", () => {
  assert.equal(normalizeAddress(" Peter+caf_=x=y.dev@Example.COM "), "peter@example.com");
  assert.equal(normalizeAddress("not-an-address"), "");
});

test("an allowlisted sender is posted raw with the bearer secret", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("peter@example.com");
  assert.equal(await handleEmail(message, ENV, fetch.impl), "delivered");
  assert.equal(fetch.calls.length, 1);
  const { url, init } = fetch.calls[0];
  assert.equal(url, ENV.WEBHOOK_URL);
  assert.equal(init.method, "POST");
  assert.equal(init.headers.authorization, "Bearer s3cret");
  assert.equal(init.headers["content-type"], "message/rfc822");
  assert.equal(new TextDecoder().decode(init.body), RAW);
  assert.equal(message.rejected, null);
});

test("Gmail's auto-forward envelope sender matches its plain address", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("peter+caf_=earbrief-in=peterho.dev@example.com");
  assert.equal(await handleEmail(message, ENV, fetch.impl), "delivered");
});

test("any other sender is dropped silently, without a post or a bounce", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("spammer@example.net");
  assert.equal(await handleEmail(message, ENV, fetch.impl), "dropped");
  assert.equal(fetch.calls.length, 0);
  assert.equal(message.rejected, null);
});

test("an empty allowlist drops everything", async () => {
  const fetch = fakeFetch(200);
  const env = { ...ENV, ALLOWED_SENDERS: "" };
  assert.equal(await handleEmail(fakeMessage("peter@example.com"), env, fetch.impl), "dropped");
  assert.equal(fetch.calls.length, 0);
});

test("a webhook error bounces the message", async () => {
  const fetch = fakeFetch(503);
  const message = fakeMessage("peter@example.com");
  assert.equal(await handleEmail(message, ENV, fetch.impl), "rejected");
  assert.match(message.rejected, /503/);
});

test("an unreachable webhook bounces the message", async () => {
  const message = fakeMessage("peter@example.com");
  const failing = async () => {
    throw new TypeError("network down");
  };
  assert.equal(await handleEmail(message, ENV, failing), "rejected");
  assert.ok(message.rejected);
});

test("an oversized message is refused before it is read or posted", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("peter@example.com", RAW, MAX_BYTES + 1);
  assert.equal(await handleEmail(message, ENV, fetch.impl), "rejected");
  assert.equal(fetch.calls.length, 0);
});

test("a missing secret refuses rather than posting unauthenticated", async () => {
  const fetch = fakeFetch(200);
  const env = { ...ENV, EMAIL_IN_SECRET: "" };
  const message = fakeMessage("peter@example.com");
  assert.equal(await handleEmail(message, env, fetch.impl), "rejected");
  assert.equal(fetch.calls.length, 0);
});

const DOMAINS = { ...ENV, ALLOWED_SENDERS: "peter@example.com, axios.com, @Substack.com" };

test("domain entries match the domain and its subdomains, not look-alikes", () => {
  const allowed = allowedSenders(DOMAINS);
  assert.ok(isAllowed("am@axios.com", allowed));
  assert.ok(isAllowed("bounce-123@mg.substack.com", allowed));
  assert.ok(isAllowed("x@substack.com", allowed));
  assert.ok(!isAllowed("x@notaxios.com", allowed));
  assert.ok(!isAllowed("x@axios.com.evil.net", allowed));
  assert.ok(!isAllowed("other@example.com", allowed));
});

test("a bare top-level domain is never an entry", () => {
  const allowed = allowedSenders({ ALLOWED_SENDERS: "com, .net" });
  assert.equal(allowed.domains.size, 0);
  assert.ok(!isAllowed("anyone@anything.com", allowed));
});

test("reads the address out of a From: header", () => {
  assert.equal(headerAddress("Axios AM <am@axios.com>"), "am@axios.com");
  assert.equal(headerAddress('"Doe, Jane" <jane@substack.com>'), "jane@substack.com");
  assert.equal(headerAddress("news@axios.com"), "news@axios.com");
  assert.equal(headerAddress(""), "");
  assert.equal(headerAddress(null), "");
});

test("a newsletter sent through a mail provider passes on its From: header", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("bounce-mc.us1_123@mail45.mcsv.net", RAW, RAW.length, "Axios AM <am@axios.com>");
  assert.equal(await handleEmail(message, DOMAINS, fetch.impl), "delivered");
  assert.equal(fetch.calls.length, 1);
});

test("a subscribed newsletter passes on its envelope domain", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("bounce-9f@mg.substack.com", RAW, RAW.length, "Someone <writer@gmail.com>");
  assert.equal(await handleEmail(message, DOMAINS, fetch.impl), "delivered");
});

test("neither the envelope nor From: allowlisted is dropped", async () => {
  const fetch = fakeFetch(200);
  const message = fakeMessage("bounce@mail.mcsv.net", RAW, RAW.length, "Deals <promo@shop.example>");
  assert.equal(await handleEmail(message, DOMAINS, fetch.impl), "dropped");
  assert.equal(fetch.calls.length, 0);
  assert.equal(message.rejected, null);
});
