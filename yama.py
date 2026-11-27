"""Yama v2: tek programlık, sadece sana özel uzak masaüstü.

Bu program PC'de çalışır: ekranı yakalar, telefondan gelen fare/klavye komutlarını uygular
ve telefon sayfasını kendisi sunar. Ayrı sunucu gerekmez.

Kullanım:  python yama.py [--port 8080] [--password PAROLA] [--confirm] [--view-only]
"""
import argparse, asyncio, hmac, io, json, os, secrets, socket, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

from aiohttp import web, WSMsgType

if sys.platform == "win32":  # doğru fare koordinatları için DPI farkındalığı
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

import mss
from PIL import Image
from pynput.keyboard import Controller as Kb, Key
from pynput.mouse import Button, Controller as Mouse

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
BTN = {"left": Button.left, "right": Button.right, "middle": Button.middle}
KEYS = {
    "Enter": Key.enter, "Backspace": Key.backspace, "Tab": Key.tab, "Escape": Key.esc,
    "ArrowUp": Key.up, "ArrowDown": Key.down, "ArrowLeft": Key.left, "ArrowRight": Key.right,
    "Delete": Key.delete, "Home": Key.home, "End": Key.end, "PageUp": Key.page_up,
    "PageDown": Key.page_down, " ": Key.space, "Control": Key.ctrl, "Alt": Key.alt,
    "Shift": Key.shift, "Meta": Key.cmd,
}
for _i in range(1, 13):
    KEYS[f"F{_i}"] = getattr(Key, f"f{_i}")

# Ekran yakalama ve girdi tek iş parçacığında yapılır (mss iş parçacığına bağlıdır)
worker = ThreadPoolExecutor(max_workers=1)
_local = threading.local()
mouse, kb = Mouse(), Kb()


def grab(monitor_idx, scale, quality):
    if not hasattr(_local, "sct"):
        _local.sct = mss.mss()
    mon = _local.sct.monitors[monitor_idx]
    shot = _local.sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if scale != 1:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    px, py = mouse.position
    cur = {"type": "cur", "x": round((px - mon["left"]) / mon["width"], 4), "y": round((py - mon["top"]) / mon["height"], 4)}
    return buf.getvalue(), cur


def list_monitors():
    if not hasattr(_local, "sct"):
        _local.sct = mss.mss()
    n = len(_local.sct.monitors) - 1
    ids = list(range(1, n + 1)) + ([0] if n > 1 else [])
    return [{"id": i, "name": "Hepsi" if i == 0 else f"Ekran {i}"} for i in ids]


def monitor_rect(idx):
    if not hasattr(_local, "sct"):
        _local.sct = mss.mss()
    return _local.sct.monitors[idx]


def apply_input(idx, m):
    mon = monitor_rect(idx)
    t = m.get("t")
    if t == "move":
        mouse.position = (mon["left"] + int(float(m["x"]) * mon["width"]), mon["top"] + int(float(m["y"]) * mon["height"]))
    elif t == "rel":
        x, y = mouse.position
        mouse.position = (x + int(float(m["dx"]) * mon["width"]), y + int(float(m["dy"]) * mon["height"]))
    elif t == "down":
        mouse.press(BTN.get(m.get("b"), Button.left))
    elif t == "up":
        mouse.release(BTN.get(m.get("b"), Button.left))
    elif t == "click":
        mouse.click(BTN.get(m.get("b"), Button.left), int(m.get("n", 1)))
    elif t == "scroll":
        mouse.scroll(0, int(m.get("dy", 0)))
    elif t == "text":
        kb.type(str(m.get("s", ""))[:500])
    elif t == "key":
        mods = [KEYS[x] for x in m.get("mods", []) if x in KEYS]
        k = KEYS.get(m.get("k")) or (m["k"] if isinstance(m.get("k"), str) and len(m["k"]) == 1 else None)
        if k is None:
            return
        for x in mods: kb.press(x)
        kb.press(k); kb.release(k)
        for x in reversed(mods): kb.release(x)


class State:
    def __init__(self, args):
        self.args = args
        self.current = None      # aktif telefon bağlantısı
        self.fails = {}          # ip -> (sayaç, kilit bitişi)


async def index(request):
    return web.FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-store"})


async def ws_handler(request):
    st: State = request.app["st"]
    a = st.args
    ip = request.remote or "?"
    ws = web.WebSocketResponse(max_msg_size=1 << 20, heartbeat=20)
    await ws.prepare(request)

    n, until = st.fails.get(ip, (0, 0))
    if until > time.time():
        await ws.close(code=4003, message=b"cok fazla deneme"); return ws

    # 1) kimlik doğrulama: ilk mesaj parola olmalı
    try:
        msg = await asyncio.wait_for(ws.receive(), timeout=8)
        m = json.loads(msg.data) if msg.type == WSMsgType.TEXT else {}
    except Exception:
        await ws.close(code=4001); return ws
    tok = m.get("token") if m.get("type") == "auth" else None
    if not isinstance(tok, str) or not hmac.compare_digest(tok.encode(), a.password.encode()):
        n += 1
        st.fails[ip] = (0, time.time() + 600) if n >= 5 else (n, 0)
        await ws.send_str(json.dumps({"type": "error", "msg": "Parola yanlış"}))
        await ws.close(code=4004); return ws
    st.fails.pop(ip, None)

    # 2) isteğe bağlı: PC sahibi onayı
    if a.confirm:
        print(f"\n>> {ip} bağlanmak istiyor.")
        ans = await asyncio.get_running_loop().run_in_executor(None, input, "İzin verilsin mi? [e/H] ")
        if ans.strip().lower() not in ("e", "evet", "y", "yes"):
            await ws.send_str(json.dumps({"type": "denied"}))
            await ws.close(code=4006); return ws

    # 3) tek oturum: eskisini at
    if st.current is not None and not st.current.closed:
        await st.current.close(code=4005)
    st.current = ws
    print(f"[{time.strftime('%H:%M:%S')}] Telefon bağlandı: {ip}")
    await ws.send_str(json.dumps({"type": "ready", "peer": True}))
    await ws.send_str(json.dumps({"type": "peer", "role": "host", "online": True}))

    cfg = {"scale": a.scale, "quality": a.quality, "monitor": a.monitor}
    mons = await asyncio.get_running_loop().run_in_executor(worker, list_monitors)
    await ws.send_str(json.dumps({"type": "monitors", "list": mons, "current": cfg["monitor"]}))
    inflight = {"n": 0}

    async def stream():
        loop = asyncio.get_running_loop()
        interval = 1 / a.fps
        while not ws.closed:
            t0 = time.time()
            if inflight["n"] < 2:
                data, cur = await loop.run_in_executor(worker, grab, cfg["monitor"], cfg["scale"], cfg["quality"])
                inflight["n"] += 1
                await ws.send_bytes(data)
                await ws.send_str(json.dumps(cur))
            await asyncio.sleep(max(0.005, interval - (time.time() - t0)))

    task = asyncio.create_task(stream())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                m = json.loads(msg.data)
            except ValueError:
                continue
            t = m.get("type")
            if t == "ack":
                inflight["n"] = max(0, inflight["n"] - 1)
            elif t == "cfg":
                cfg["quality"] = max(20, min(90, int(m.get("quality", cfg["quality"]))))
                cfg["scale"] = max(0.2, min(1.0, float(m.get("scale", cfg["scale"]))))
                if "monitor" in m and int(m["monitor"]) in [x["id"] for x in mons]:
                    cfg["monitor"] = int(m["monitor"])
                    await ws.send_str(json.dumps({"type": "monitors", "list": mons, "current": cfg["monitor"]}))
            elif not a.view_only and "t" in m:
                try:
                    await asyncio.get_running_loop().run_in_executor(worker, apply_input, cfg["monitor"], m)
                except Exception as e:
                    print("girdi hatası:", e)
    finally:
        task.cancel()
        if st.current is ws:
            st.current = None
        print(f"[{time.strftime('%H:%M:%S')}] Telefon ayrıldı")
    return ws


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1)); return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--password", default=os.environ.get("YAMA_PASSWORD"))
    p.add_argument("--fps", type=int, default=12)
    p.add_argument("--quality", type=int, default=55)
    p.add_argument("--scale", type=float, default=0.6)
    p.add_argument("--monitor", type=int, default=1, help="1 = ana ekran")
    p.add_argument("--confirm", action="store_true", help="her bağlantıda terminalden onay iste")
    p.add_argument("--view-only", action="store_true", help="sadece izle")
    a = p.parse_args()
    if not a.password:
        a.password = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        generated = True
    else:
        generated = False
    if len(a.password) < 8:
        sys.exit("Parola en az 8 karakter olmalı.")

    if sys.platform == "win32":
        try:
            import ctypes
            if not ctypes.windll.shell32.IsUserAnAdmin():
                print("UYARI: Yönetici olarak çalışmıyorsun. Yönetici yetkili pencerelerde (bazı oyunlar, Görev Yöneticisi)\n"
                      "       tıklama/klavye çalışmaz. baslat.bat'a sağ tık > Yönetici olarak çalıştır.\n")
        except Exception:
            pass
    url = f"http://{lan_ip()}:{a.port}"
    print("=" * 50)
    print(" YAMA çalışıyor")
    print(f" Telefonda aç : {url}")
    print(f" Parola       : {a.password}" + ("  (rastgele üretildi)" if generated else ""))
    print(" Aynı Wi-Fi'de olman gerekir. Durdurmak için Ctrl+C.")
    print("=" * 50)
    try:
        import qrcode
        q = qrcode.QRCode(border=1); q.add_data(url); q.print_ascii(invert=True)
    except Exception:
        pass

    app = web.Application()
    app["st"] = State(a)
    app.add_routes([web.get("/", index), web.get("/ws", ws_handler)])
    web.run_app(app, host=a.host, port=a.port, print=None)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
