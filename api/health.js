// api/health.js — Trivial liveness probe.
//
// Two purposes:
//   1. Anyone (Vercel's own monitoring, an uptime checker) can confirm the
//      function is reachable.
//   2. The frontend pings it on page load to warm the Lambda before the
//      visitor clicks "Start recording" (otherwise the first WS upgrade
//      pays a 1-2s cold start).

export default function handler(req, res) {
  res.status(200).json({
    status: 'ok',
    service: 'transcriber-demo',
    groq_configured: Boolean(process.env.GROQ_API_KEY),
  });
}
