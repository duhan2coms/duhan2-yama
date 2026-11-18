"""Yama PC ajanı: ekranı yakalar, telefondan gelen fare/klavye olaylarını uygular.

Kullanım:
  python host.py --server wss://sunucu.example.com --token PAROLA [--room yama] [--fps 12] [--quality 55] [--scale 0.6]
Parola ayrıca YAMA_TOKEN ortam değişkeninden okunabilir.
"""
import argparse, asyncio, io, json, os, sys, time

import mss
import websockets
from PIL import Image
from pynput.keyboard import Controller as Kb, Key
from pynput.mouse import Button, Controller as Mouse

mouse, kb = Mouse(), Kb()
BTN = {"left": Button.left, "right": Button.right, "middle": Button.middle}
KEYS = {
    "Enter": Key.enter, "Backspace": Key.backspace, "Tab": Key.tab, "Escape": Key.esc,
    "ArrowUp": Key.up, "ArrowDown": Key.down, "ArrowLeft": Key.left, "ArrowRight": Key.right,
    "Delete": Key.delete, "Home": Key.home, "End": Key.end, "PageUp": Key.page_up,
    "PageDown": Key.page_down, " ": Key.space, "Control": Key.ctrl, "Alt": Key.alt,
    "Shift": Key.shift, "Meta": Key.cmd,
}
for i in range(1, 13):
    KEYS[f"F{i}"] = getattr(Key, f"f{i}")


class Screen:
    def __init__(self, monitor_idx, scale, quality):
        self.sct = mss.mss()
        self.mon = self.sct.monitors[monitor_idx]
        self.scale, self.quality = scale, quality

    def frame(self):
        shot = self.sct.grab(self.mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if self.scale != 1:
            img = img.resize((int(img.width * self.scale), int(img.height * self.scale)), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=self.quality, optimize=False)
        return buf.getvalue(), shot.size


def apply(scr, m, allow_input):
    if not allow_input:
        return
    mon = scr.mon
    t = m.get("t")
    if t == "move":
        mouse.position = (mon["left"] + int(m["x"] * mon["width"]), mon["top"] + int(m["y"] * mon["height"]))
    elif t == "rel":
        x, y = mouse.position
        mouse.position = (x + int(m["dx"] * mon["width"]), y + int(m["dy"] * mon["height"]))
    elif t == "down":
        mouse.press(BTN.get(m.get("b", "left"), Button.left))
    elif t == "up":
        mouse.release(BTN.get(m.get("b", "left"), Button.left))
    elif t == "click":
        mouse.click(BTN.get(m.get("b", "left"), Button.left), int(m.get("n", 1)))
    elif t == "scroll":
        mouse.scroll(0, int(m.get("dy", 0)))
    elif t == "text":
        kb.type(str(m.get("s", ""))[:500])
    elif t == "key":
        mods = [KEYS[x] for x in m.get("mods", []) if x in KEYS]
        k = KEYS.get(m["k"]) or (m["k"] if len(m["k"]) == 1 else None)
        if k is None:
            return
        for x in mods: kb.press(x)
        kb.press(k); kb.release(k)
        for x in reversed(mods): kb.release(x)


async def session(args):
    scr = Screen(args.monitor, args.scale, args.quality)
    url = args.server.rstrip("/") + "/"
    async with websockets.connect(url, max_size=2**20, ping_interval=20) as ws:
        await ws.send(json.dumps({"type": "auth", "role": "host", "room": args.room, "token": args.token}))
        print("Sunucuya bağlandı, telefon bekleniyor...")
        state = {"viewer": False, "inflight": 0, "ok": not args.confirm}

        async def ask():
            ans = await asyncio.to_thread(input, "Uzak bağlantı isteği geldi. İzin verilsin mi? [e/H] ")
            if ans.strip().lower() in ("e", "evet", "y", "yes"):
                state["ok"] = True; print("İzin verildi.")
            else:
                state["viewer"] = False
                await ws.send(json.dumps({"type": "denied"})); print("Reddedildi.")

        async def sender():
            interval = 1 / args.fps
            while True:
                t0 = time.time()
                if state["viewer"] and state["ok"] and state["inflight"] < 2:
                    data, size = await asyncio.to_thread(scr.frame)
                    state["inflight"] += 1
                    await ws.send(data)
                await asyncio.sleep(max(0.005, interval - (time.time() - t0)))

        async def receiver():
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                m = json.loads(raw)
                if m.get("type") == "ready":
                    state["viewer"] = m.get("peer", False)
                elif m.get("type") == "peer" and m.get("role") == "viewer":
                    state["viewer"] = m["online"]; state["inflight"] = 0
                    print("Telefon", "bağlandı" if m["online"] else "ayrıldı")
                    if m["online"] and args.confirm:
                        state["ok"] = False; asyncio.create_task(ask())
                    if m["online"]:
                        w, h = scr.mon["width"], scr.mon["height"]
                        await ws.send(json.dumps({"type": "info", "w": w, "h": h}))
                elif m.get("type") == "ack":
                    state["inflight"] = max(0, state["inflight"] - 1)
                elif m.get("type") == "cfg":
                    scr.quality = max(20, min(90, int(m.get("quality", scr.quality))))
                    scr.scale = max(0.2, min(1.0, float(m.get("scale", scr.scale))))
                else:
                    await asyncio.to_thread(apply, scr, m, not args.view_only and state["ok"])

        await asyncio.gather(sender(), receiver())


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True, help="ws://host:8080 veya wss://alan.adı")
    p.add_argument("--token", default=os.environ.get("YAMA_TOKEN"))
    p.add_argument("--room", default="yama")
    p.add_argument("--fps", type=int, default=12)
    p.add_argument("--quality", type=int, default=55)
    p.add_argument("--scale", type=float, default=0.6)
    p.add_argument("--monitor", type=int, default=1, help="1 = ana ekran")
    p.add_argument("--confirm", action="store_true", help="her bağlantıda terminalden onay iste")
    p.add_argument("--view-only", action="store_true", help="sadece izle, kontrol yok")
    args = p.parse_args()
    if not args.token:
        sys.exit("Parola gerekli: --token veya YAMA_TOKEN")
    while True:
        try:
            await session(args)
        except (OSError, websockets.ConnectionClosed) as e:
            print("Bağlantı koptu, 3 sn sonra yeniden denenecek:", e)
        await asyncio.sleep(3)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
