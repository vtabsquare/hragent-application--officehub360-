// The key this server shows the portal server for its own calls (16 plan, A2).
// INTERNAL_SERVICE_KEY when set; otherwise made from JWT_SECRET, the same way backend/callers.py does it.
// One of the two must be in this server's .env, with the same value as on the portal server.
const crypto = require("crypto");

let warned = false;

function serviceHeaders() {
  const own = (process.env.INTERNAL_SERVICE_KEY || "").trim();
  const secret = process.env.JWT_SECRET || "";
  const key = own || (secret ? crypto.createHmac("sha256", secret).update("portal-internal").digest("hex") : "");
  if (!key && !warned) {
    warned = true;
    console.warn("[SERVICE KEY] Set INTERNAL_SERVICE_KEY (same value as the portal server), or automatic attendance status is refused.");
  }
  return key ? { "X-Portal-Service": key } : {};
}

module.exports = { serviceHeaders };
