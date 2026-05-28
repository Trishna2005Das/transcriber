// server/index.js - long-lived Node WebSocket server, deployed to Render.
//
// Hosts:
//   GET  /api/health        -> {"status":"ok"}  (warm-up + uptime probe)
//   GET  /                  -> service descriptor (avoids returning HTML)
//   WS   /api/ws            -> live transcription stream
//
// Render runs this as a persistent process (free tier sleeps after 15
// min idle). Vercel can't host this because its serverless runtime
// terminates upgrade requests at the edge.

import http from 'node:http';
import express from 'express';
import cors from 'cors';
import { WebSocketServer } from 'ws';

import { handleWebSocket } from './ws_handler.js';
import { GROQ_MODEL_NAME } from './groq.js';

const PORT = Number(process.env.PORT) || 8080;
const ALLOWED_ORIGINS = (
  process.env.ALLOWED_ORIGINS ||
  'https://transcriber.cyrussaas.com,http://localhost:3000,http://localhost:5173'
)
  .split(',')
  .map((s) => s.trim())
  .filter(Boolean);

const app = express();
app.use(cors({ origin: ALLOWED_ORIGINS, credentials: false }));

app.get('/api/health', (_req, res) => {
  res.json({ status: 'ok', model: GROQ_MODEL_NAME });
});

app.get('/', (_req, res) => {
  res.json({
    service: 'transcriber-api',
    endpoints: ['/api/health', '/api/ws'],
  });
});

const server = http.createServer(app);
const wss = new WebSocketServer({ noServer: true });

server.on('upgrade', (req, socket, head) => {
  const url = new URL(req.url, `http://${req.headers.host}`);

  if (url.pathname !== '/api/ws') {
    socket.write('HTTP/1.1 404 Not Found\r\n\r\n');
    socket.destroy();
    return;
  }

  // Defense in depth - CORS does not cover WS upgrades, so check Origin
  // manually. Native ws clients (no Origin header) are allowed through.
  const origin = req.headers.origin;
  if (origin && !ALLOWED_ORIGINS.includes(origin)) {
    socket.write('HTTP/1.1 403 Forbidden\r\n\r\n');
    socket.destroy();
    console.warn(
      JSON.stringify({ event: 'ws_origin_rejected', origin }),
    );
    return;
  }

  wss.handleUpgrade(req, socket, head, (ws) => {
    handleWebSocket(ws, req);
  });
});

server.listen(PORT, () => {
  console.log(
    JSON.stringify({
      event: 'server_started',
      port: PORT,
      allowed_origins: ALLOWED_ORIGINS,
    }),
  );
});

// Graceful shutdown so Render's SIGTERM does not kill in-flight calls.
const shutdown = (signal) => {
  console.log(JSON.stringify({ event: 'shutdown', signal }));
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10_000).unref();
};
process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
