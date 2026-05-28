// server/rate_limit.js - in-process per-IP token bucket.
//
// Render serves one process per service; this Map is safe to keep in
// memory. If the demo ever scales horizontally, swap for Redis (e.g.
// Upstash). Bucket counts session opens, not individual audio chunks,
// because a recruiter session is bursty by nature.

const PER_IP_LIMIT = 5;                  // 5 sessions / IP / hour
const PER_IP_WINDOW_MS = 3_600_000;
const ipBucket = new Map();

export function clientIp(req) {
  // Render puts a proxy in front of the service - read XFF, first hop.
  const xff = req.headers['x-forwarded-for'];
  if (typeof xff === 'string' && xff.length > 0) {
    return xff.split(',')[0].trim();
  }
  return req.socket?.remoteAddress || 'unknown';
}

export function rateLimitOk(ip) {
  const now = Date.now();
  const hits = (ipBucket.get(ip) || []).filter(
    (t) => now - t < PER_IP_WINDOW_MS,
  );
  if (hits.length >= PER_IP_LIMIT) {
    ipBucket.set(ip, hits);
    return false;
  }
  hits.push(now);
  ipBucket.set(ip, hits);
  return true;
}
