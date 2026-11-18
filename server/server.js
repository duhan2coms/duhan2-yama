// Yama röle sunucusu: PC (host) ile telefon (viewer) arasında köprü kurar.
// Ortak gizli anahtar (YAMA_TOKEN) olmadan kimse bağlanamaz.
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { WebSocketServer } = require('ws');

const PORT = parseInt(process.env.PORT || '8080', 10);
const TOKEN = process.env.YAMA_TOKEN;
if (!TOKEN || TOKEN.length < 12) {
  console.error('HATA: YAMA_TOKEN ortam değişkenini en az 12 karakterlik bir parola olarak ayarla.');
  process.exit(1);
}
const VIEWER_DIR = path.join(__dirname, '..', 'viewer');
const sha = (s) => crypto.createHash('sha256').update(String(s)).digest();
const TOKEN_HASH = sha(TOKEN);
const okToken = (t) => crypto.timingSafeEqual(sha(t), TOKEN_HASH);

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  const url = req.url.split('?')[0];
  const file = url === '/' ? 'index.html' : url.replace(/^\/+/, '');
  const full = path.join(VIEWER_DIR, file);
  if (!full.startsWith(VIEWER_DIR + path.sep)) { res.writeHead(403); return res.end(); }
  fs.readFile(full, (err, data) => {
    if (err) { res.writeHead(404); return res.end('Bulunamadı'); }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
    res.end(data);
  });
});

const rooms = new Map(); // room -> { host, viewer }
const fails = new Map(); // ip -> { n, until }

function locked(ip) { const f = fails.get(ip); return f && f.until > Date.now(); }
function fail(ip) {
  const f = fails.get(ip) || { n: 0, until: 0 };
  f.n += 1;
  if (f.n >= 5) { f.until = Date.now() + 10 * 60 * 1000; f.n = 0; }
  fails.set(ip, f);
}

const wss = new WebSocketServer({ server, maxPayload: 8 * 1024 * 1024 });
wss.on('connection', (ws, req) => {
  const ip = (req.headers['x-forwarded-for'] || req.socket.remoteAddress || '').split(',')[0].trim();
  let room = null, role = null;
  const authTimer = setTimeout(() => ws.close(4001, 'auth zaman aşımı'), 8000);

  ws.on('message', (data, isBinary) => {
    if (!role) { // ilk mesaj: kimlik doğrulama
      if (isBinary) return ws.close(4002);
      if (locked(ip)) return ws.close(4003, 'çok fazla deneme');
      let m; try { m = JSON.parse(data.toString()); } catch { return ws.close(4002); }
      if (m.type !== 'auth' || typeof m.token !== 'string' || !okToken(m.token) ||
          !['host', 'viewer'].includes(m.role) || !/^[\w-]{1,64}$/.test(m.room || '')) {
        fail(ip); ws.send(JSON.stringify({ type: 'error', msg: 'Kimlik doğrulama başarısız' })); return ws.close(4004);
      }
      clearTimeout(authTimer);
      role = m.role; room = m.room;
      const r = rooms.get(room) || {};
      if (r[role] && r[role].readyState === 1) r[role].close(4005, 'başka cihaz bağlandı');
      r[role] = ws; rooms.set(room, r);
      ws.send(JSON.stringify({ type: 'ready', peer: !!(r[role === 'host' ? 'viewer' : 'host']) }));
      const peer = r[role === 'host' ? 'viewer' : 'host'];
      if (peer && peer.readyState === 1) peer.send(JSON.stringify({ type: 'peer', role, online: true }));
      return;
    }
    const peer = rooms.get(room)?.[role === 'host' ? 'viewer' : 'host'];
    if (peer && peer.readyState === 1) peer.send(data, { binary: isBinary });
  });

  ws.on('close', () => {
    clearTimeout(authTimer);
    if (!role) return;
    const r = rooms.get(room);
    if (!r) return;
    if (r[role] === ws) {
      delete r[role];
      const peer = r[role === 'host' ? 'viewer' : 'host'];
      if (peer && peer.readyState === 1) peer.send(JSON.stringify({ type: 'peer', role, online: false }));
      if (!r.host && !r.viewer) rooms.delete(room);
    }
  });
  ws.on('error', () => {});
});

server.listen(PORT, () => console.log(`Yama sunucusu :${PORT} portunda çalışıyor`));
