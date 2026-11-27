"""Yama v3: tek programlık, sadece sana özel uzak masaüstü.

PC'de çalışır: ekranı yakalar, telefondan/başka PC'den gelen fare-klavye komutlarını uygular
ve bağlantı sayfasını kendisi sunar. Ayrı sunucu gerekmez.

Kullanım:  python yama.py [--port 8080] [--password PAROLA] [--confirm] [--view-only]
"""
import argparse, asyncio, hashlib, hmac, io, json, os, re, secrets, socket, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor

from aiohttp import web, WSMsgType

DPI_MODE = "yok"
if sys.platform == "win32":  # doğru fare koordinatları için DPI farkındalığı (pynput'tan ÖNCE)
    import ctypes
    for _name, _fn in (
        ("PerMonitorV2", lambda: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))),
        ("PerMonitor", lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0),
        ("System", lambda: ctypes.windll.user32.SetProcessDPIAware()),
    ):
        try:
            if _fn():
                DPI_MODE = _name
                break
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


# ---------------------------------------------------------------------------
# Windows girdi katmanı: SendInput + tarama kodu (scancode) + basılı tutma süresi.
# Oyunlar (ör. Metin2) pynput'un sanal tuş/anlık tıklamasını görmez; bu katman onları çözer.
# ---------------------------------------------------------------------------
import ctypes

_ULONG_PTR = ctypes.c_size_t


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", _ULONG_PTR)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", _ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_uint32), ("wParamL", ctypes.c_uint16), ("wParamH", ctypes.c_uint16)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


_MOVE, _LDOWN, _LUP, _RDOWN, _RUP, _MDOWN, _MUP = 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40
_WHEEL, _HWHEEL, _VDESK, _ABS = 0x800, 0x1000, 0x4000, 0x8000
_KEYUP, _EXT, _SCAN, _UNI = 0x2, 0x1, 0x8, 0x4
_MBTN = {"left": (_LDOWN, _LUP), "right": (_RDOWN, _RUP), "middle": (_MDOWN, _MUP)}
# VK kodları
_VK = {"Enter": 0x0D, "Backspace": 0x08, "Tab": 0x09, "Escape": 0x1B, "ArrowLeft": 0x25, "ArrowUp": 0x26,
       "ArrowRight": 0x27, "ArrowDown": 0x28, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21,
       "PageDown": 0x22, " ": 0x20, "Control": 0xA2, "Alt": 0xA4, "Shift": 0xA0, "Meta": 0x5B}
for _n in range(1, 13):
    _VK[f"F{_n}"] = 0x70 + _n - 1
_EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x5B, 0x5C, 0xA3, 0xA5}
HOLD = 0.04  # tuş/fare basılı tutma süresi (sn): oyunların kare kare okuyabilmesi için

_user32 = None  # test için değiştirilebilir


def _u32():
    global _user32
    if _user32 is None:
        u = ctypes.windll.user32
        u.VkKeyScanW.restype = ctypes.c_int16
        u.SendInput.argtypes = (ctypes.c_uint, ctypes.c_void_p, ctypes.c_int)
        u.SendInput.restype = ctypes.c_uint
        u.GetForegroundWindow.restype = ctypes.c_void_p
        _user32 = u
    return _user32


def _send(*inputs):
    arr = (_INPUT * len(inputs))(*inputs)
    n = _u32().SendInput(len(inputs), ctypes.addressof(arr), ctypes.sizeof(_INPUT))
    if n != len(inputs):
        raise OSError("SendInput başarısız (yönetici pencere? UIPI)")


def _mi(flags, dx=0, dy=0, data=0):
    i = _INPUT(); i.type = 0
    i.u.mi = _MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    return i


def _ki(vk, up=False):
    scan = _u32().MapVirtualKeyW(vk, 0)
    flags = _SCAN | (_EXT if vk in _EXTENDED else 0) | (_KEYUP if up else 0)
    i = _INPUT(); i.type = 1
    i.u.ki = _KEYBDINPUT(0, scan, flags, 0, 0)
    return i


def w_move_abs(px, py):
    u = _u32()
    vx, vy, vw, vh = u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    nx = int((px - vx + 0.5) * 65536 / max(1, vw))   # piksel merkezine
    ny = int((py - vy + 0.5) * 65536 / max(1, vh))
    _send(_mi(_MOVE | _ABS | _VDESK, nx, ny))


def w_button(b, down):
    d, u_ = _MBTN.get(b, _MBTN["left"])
    _send(_mi(d if down else u_))


def w_click(b, n=1):
    for k in range(max(1, min(n, 3))):
        w_button(b, True); time.sleep(HOLD); w_button(b, False)
        if k < n - 1:
            time.sleep(0.05)


def w_scroll(dx, dy):
    if dy:
        _send(_mi(_WHEEL, data=int(dy) * 120))
    if dx:
        _send(_mi(_HWHEEL, data=int(dx) * 120))


def _vk_of(k):
    if k in _VK:
        return _VK[k]
    if isinstance(k, str) and len(k) == 1:
        r = _u32().VkKeyScanW(ord(k))
        if r != -1 and r != 0xFFFF:
            return r & 0xFF
    return None


def w_key(k, mods):
    vk = _vk_of(k)
    if vk is None:
        return False
    mvks = [_VK[x] for x in mods if x in _VK]
    for m in mvks: _send(_ki(m))
    _send(_ki(vk)); time.sleep(HOLD); _send(_ki(vk, True))
    for m in reversed(mvks): _send(_ki(m, True))
    return True


def w_text(txt):
    """Harfleri tarama koduyla yazar; klavye düzeninde olmayan karakterleri Unicode olarak gönderir."""
    for ch in txt:
        r = _u32().VkKeyScanW(ord(ch))
        if r in (-1, 0xFFFF):
            i = _INPUT(); i.type = 1; i.u.ki = _KEYBDINPUT(0, ord(ch), _UNI, 0, 0)
            j = _INPUT(); j.type = 1; j.u.ki = _KEYBDINPUT(0, ord(ch), _UNI | _KEYUP, 0, 0)
            _send(i, j)
            continue
        vk, st = r & 0xFF, (r >> 8) & 0xFF
        mods = ([0xA0] if st & 1 else []) + ([0xA2] if st & 2 else []) + ([0xA4] if st & 4 else [])
        for m in mods: _send(_ki(m))
        _send(_ki(vk)); time.sleep(0.02); _send(_ki(vk, True))
        for m in reversed(mods): _send(_ki(m, True))
        time.sleep(0.005)


WIN_INPUT = sys.platform == "win32"


DEBUG = False
_warned = set()


def _elevated_pid(pid):
    """True = yönetici yetkili, False = normal, None = okunamadı (genelde erişim reddi = yetkili)."""
    k32, adv = ctypes.windll.kernel32, ctypes.windll.advapi32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    adv.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    adv.GetTokenInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    tok = ctypes.c_void_p()
    try:
        if not adv.OpenProcessToken(h, 0x8, ctypes.byref(tok)):
            return None
        el, sz = ctypes.c_uint32(), ctypes.c_uint32()
        if adv.GetTokenInformation(tok, 20, ctypes.byref(el), ctypes.sizeof(el), ctypes.byref(sz)):
            return bool(el.value)
        return None
    finally:
        if tok.value:
            k32.CloseHandle(tok)
        k32.CloseHandle(h)


def fg_info():
    """(başlık, pid, yetkili_mi) — ön plandaki pencere."""
    u = _u32()
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return "(yok)", 0, None
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 256)
    pid = ctypes.c_uint32()
    u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    return buf.value or "(başlıksız)", pid.value, _elevated_pid(pid.value)


def i_am_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def diagnose(kind):
    """Girdi göndermeden önce: ön plandaki pencere yetki bakımından engel olur mu? Bir kez uyarır."""
    try:
        title, pid, el = fg_info()
        if DEBUG:
            print(f"[girdi] {kind} -> ön plan: '{title}' (pid {pid}, yetkili={el})")
        if not i_am_admin() and el in (True, None) and title not in _warned:
            _warned.add(title)
            print(f"\n!! UYARI: '{title}' penceresi YÖNETİCİ yetkisiyle çalışıyor olabilir, Yama değil.\n"
                  f"   Windows bu durumda girdiyi HATA VERMEDEN yutar (tıklama/tuş çalışmaz).\n"
                  f"   Çözüm: baslat.bat'a sağ tık > Yönetici olarak çalıştır.\n")
    except Exception as e:
        if DEBUG:
            print("[girdi] tanı hatası:", e)


def selftest():
    print("TANI: 8 saniye içinde Not Defteri'ni aç ve yazı alanına tıkla (oyunu değil).")
    for i in range(8, 0, -1):
        print(f"  {i}...", end="\r", flush=True); time.sleep(1)
    title, pid, el = fg_info()
    print(f"\nÖn plandaki pencere: '{title}'  yetkili={el}   Yama yönetici={i_am_admin()}")
    try:
        w_text("yama test 123"); w_key("Enter", []); w_text("sag tik testi ->")
        w_move_abs(300, 300); time.sleep(0.2); w_click("left")
        print("Gönderildi. Not Defteri'nde 'yama test 123' yazısı göründü mü?")
        print("  GÖRÜNDÜYSE: Yama çalışıyor, sorun oyuna özel (yetki ya da oyunun koruması).")
        print("  GÖRÜNMEDİYSE: Yama'yı yönetici olarak çalıştırmayı dene.")
    except Exception as e:
        print("SendInput hatası:", e)

# İki ayrı iş parçacığı: ekran yakalama fareyi asla geciktirmesin.
grab_worker = ThreadPoolExecutor(max_workers=1)
input_worker = ThreadPoolExecutor(max_workers=1)
_local = threading.local()
mouse, kb = Mouse(), Kb()


def get_monitors():
    with mss.mss() as s:
        return [dict(m) for m in s.monitors]


MONS = get_monitors()      # 0 = tüm ekranlar, 1.. = tek tek
_acc = [0.0, 0.0]          # göreli harekette kesirli piksel birikimi


def grab(monitor_idx, scale, quality, state):
    """Ekranı yakalar. Önceki kareyle aynıysa None döner (bant genişliği tasarrufu)."""
    if not hasattr(_local, "sct"):
        _local.sct = mss.mss()
    shot = _local.sct.grab(_local.sct.monitors[monitor_idx])
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if scale != 1:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
    key = (monitor_idx, scale, quality)
    h = hashlib.blake2b(img.tobytes(), digest_size=8).digest()
    changed = not (state.get("key") == key and state.get("h") == h)
    state["key"], state["h"] = key, h
    if not changed:
        return None
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def cursor_norm(idx):
    mon = MONS[idx]
    px, py = mouse.position
    return {"type": "cur", "x": round((px - mon["left"]) / mon["width"], 4),
            "y": round((py - mon["top"]) / mon["height"], 4)}


def clamp_set(mon, x, y):
    x = min(mon["left"] + mon["width"] - 1, max(mon["left"], x))
    y = min(mon["top"] + mon["height"] - 1, max(mon["top"], y))
    px, py = int(round(x)), int(round(y))
    global WIN_INPUT
    if WIN_INPUT:
        try:
            w_move_abs(px, py); return
        except Exception as e:
            print("SendInput başarısız, pynput'a dönülüyor:", e); WIN_INPUT = False
    mouse.position = (px, py)


def _win_apply(m):
    """Windows'ta girdiyi SendInput ile uygular. Başarılıysa True, yapamazsa False (pynput'a düşülür)."""
    global WIN_INPUT
    t = m.get("t")
    try:
        if t in ("down", "click", "key", "text"):
            diagnose(t)
        if t == "down":
            w_button(m.get("b"), True)
        elif t == "up":
            w_button(m.get("b"), False)
        elif t == "click":
            w_click(m.get("b"), int(m.get("n", 1)))
        elif t == "scroll":
            w_scroll(int(m.get("dx", 0)), int(m.get("dy", 0)))
        elif t == "text":
            w_text(str(m.get("s", ""))[:5000])
        elif t == "key":
            return w_key(m.get("k"), m.get("mods", []))
        return True
    except Exception as e:
        print("SendInput başarısız, pynput'a dönülüyor:", e)
        WIN_INPUT = False
        return False


def click_info():
    """Tıklama sonrası telefona gösterilecek: ön plandaki pencere, yetki ve imlecin bulunduğu ekran."""
    px, py = mouse.position
    where = next((i for i, mo in enumerate(MONS) if i and mo["left"] <= px < mo["left"] + mo["width"]
                  and mo["top"] <= py < mo["top"] + mo["height"]), None)
    info = {"pos": [int(px), int(py)], "screen": where}
    if WIN_INPUT:
        try:
            title, pid, el = fg_info()
            info.update({"fg": title, "el": el, "admin": i_am_admin()})
        except Exception:
            pass
    return info


def apply_input(idx, m):
    mon = MONS[idx]
    t = m.get("t")
    if t == "move":      # mutlak konum (doğrudan mod / fare)
        _acc[0] = _acc[1] = 0.0
        clamp_set(mon, mon["left"] + float(m["x"]) * mon["width"], mon["top"] + float(m["y"]) * mon["height"])
    elif t == "rel":     # göreli hareket: kesirli pikselleri biriktir, hiçbir hareket kaybolmasın
        _acc[0] += float(m["dx"]) * mon["width"]
        _acc[1] += float(m["dy"]) * mon["height"]
        ix, iy = int(_acc[0]), int(_acc[1])
        _acc[0] -= ix
        _acc[1] -= iy
        if ix or iy:
            x, y = mouse.position
            clamp_set(mon, x + ix, y + iy)
    elif t in ("down", "up", "click", "scroll", "text", "key") and WIN_INPUT and _win_apply(m):
        return
    elif t == "down":
        mouse.press(BTN.get(m.get("b"), Button.left))
    elif t == "up":
        mouse.release(BTN.get(m.get("b"), Button.left))
    elif t == "click":
        mouse.click(BTN.get(m.get("b"), Button.left), int(m.get("n", 1)))
    elif t == "scroll":
        mouse.scroll(int(m.get("dx", 0)), int(m.get("dy", 0)))
    elif t == "text":
        kb.type(str(m.get("s", ""))[:5000])
    elif t == "clipset":
        import pyperclip
        pyperclip.copy(str(m.get("s", ""))[:100000])
    elif t == "key":
        mods = [KEYS[x] for x in m.get("mods", []) if x in KEYS]
        k = KEYS.get(m.get("k")) or (m["k"] if isinstance(m.get("k"), str) and len(m["k"]) == 1 else None)
        if k is None:
            return
        for x in mods: kb.press(x)
        kb.press(k); kb.release(k)
        for x in reversed(mods): kb.release(x)


def list_monitors():
    n = len(MONS) - 1
    ids = list(range(1, n + 1)) + ([0] if n > 1 else [])
    return [{"id": i, "name": "Hepsi" if i == 0 else f"Ekran {i}"} for i in ids]


class State:
    def __init__(self, args):
        self.args = args
        self.current = None      # aktif bağlantı
        self.fails = {}          # ip -> (sayaç, kilit bitişi)


def check_password(st, ip, tok):
    """True/False; çok hatalı denemede IP'yi 10 dk kilitler."""
    n, until = st.fails.get(ip, (0, 0))
    if until > time.time():
        return None
    if isinstance(tok, str) and hmac.compare_digest(tok.encode(), st.args.password.encode()):
        st.fails.pop(ip, None)
        return True
    n += 1
    st.fails[ip] = (0, time.time() + 600) if n >= 5 else (n, 0)
    return False


async def index(request):
    return web.FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-store"})


async def ws_handler(request):
    st: State = request.app["st"]
    a = st.args
    ip = request.remote or "?"
    loop = asyncio.get_running_loop()
    ws = web.WebSocketResponse(max_msg_size=1 << 20, heartbeat=20)
    await ws.prepare(request)

    # 1) kimlik doğrulama: ilk mesaj parola
    try:
        msg = await asyncio.wait_for(ws.receive(), timeout=8)
        m = json.loads(msg.data) if msg.type == WSMsgType.TEXT else {}
    except Exception:
        await ws.close(code=4001); return ws
    ok = check_password(st, ip, m.get("token") if m.get("type") == "auth" else None)
    if ok is None:
        await ws.close(code=4003, message=b"cok fazla deneme"); return ws
    if not ok:
        await ws.send_str(json.dumps({"type": "error", "msg": "Parola yanlış"}))
        await ws.close(code=4004); return ws

    # 2) isteğe bağlı: PC sahibi onayı
    if a.confirm:
        print(f"\n>> {ip} bağlanmak istiyor.")
        ans = await loop.run_in_executor(None, input, "İzin verilsin mi? [e/H] ")
        if ans.strip().lower() not in ("e", "evet", "y", "yes"):
            await ws.send_str(json.dumps({"type": "denied"}))
            await ws.close(code=4006); return ws

    # 3) tek oturum: eskisini at
    if st.current is not None and not st.current.closed:
        await st.current.close(code=4005)
    st.current = ws
    MONS[:] = get_monitors()
    print(f"[{time.strftime('%H:%M:%S')}] Bağlandı: {ip}")
    await ws.send_str(json.dumps({"type": "ready", "peer": True}))
    await ws.send_str(json.dumps({"type": "peer", "role": "host", "online": True}))

    mon_idx = a.monitor if 0 <= a.monitor < len(MONS) else 1
    cfg = {"scale": a.scale, "quality": a.quality, "monitor": mon_idx}
    mons = list_monitors()
    await ws.send_str(json.dumps({"type": "monitors", "list": mons, "current": cfg["monitor"]}))
    inflight = {"n": 0}
    fstate = {}

    sent_at = {"t": 0.0}

    async def stream():
        interval = 1 / a.fps
        while not ws.closed:
            t0 = time.time()
            if t0 - sent_at["t"] > 2.0:          # ekran sabit olsa da en geç 2 sn'de bir kare (kaçan kare kurtarılır)
                fstate.clear()
                inflight["n"] = 0
            if inflight["n"] < 2:
                data = await loop.run_in_executor(grab_worker, grab, cfg["monitor"], cfg["scale"], cfg["quality"], fstate)
                if data is not None:
                    inflight["n"] += 1
                    sent_at["t"] = time.time()
                    await ws.send_bytes(data)
            await asyncio.sleep(max(0.005, interval - (time.time() - t0)))

    async def cursor_stream():
        """İmleç konumu kareden bağımsız ve sık gönderilir (telefondaki imleç gerçeğe yapışık kalsın)."""
        last = None
        while not ws.closed:
            c = cursor_norm(cfg["monitor"])
            if c != last:
                last = c
                await ws.send_str(json.dumps(c))
            await asyncio.sleep(0.04)

    tasks = [asyncio.create_task(stream()), asyncio.create_task(cursor_stream())]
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
            elif t == "refresh":
                fstate.clear(); sent_at["t"] = 0.0
            elif t == "clip_get":
                def _paste():
                    import pyperclip
                    return pyperclip.paste()
                try:
                    txt = await loop.run_in_executor(input_worker, _paste)
                    await ws.send_str(json.dumps({"type": "clip", "s": txt[:100000]}))
                except Exception as e:
                    await ws.send_str(json.dumps({"type": "clip_err", "msg": str(e)[:200]}))
            elif t == "cfg":
                cfg["quality"] = max(20, min(90, int(m.get("quality", cfg["quality"]))))
                cfg["scale"] = max(0.2, min(1.0, float(m.get("scale", cfg["scale"]))))
                if "monitor" in m and int(m["monitor"]) in [x["id"] for x in mons] and int(m["monitor"]) != cfg["monitor"]:
                    cfg["monitor"] = int(m["monitor"])
                    fstate.clear()
                    mon = MONS[cfg["monitor"]]
                    print(f"[{time.strftime('%H:%M:%S')}] Ekran değişti -> {cfg['monitor']}  ({mon['width']}x{mon['height']} @ {mon['left']},{mon['top']})")
                    if not a.view_only:  # gerçek imleç de yeni ekrana geçsin (tıklama doğru ekrana gitsin)
                        try:
                            await loop.run_in_executor(input_worker, apply_input, cfg["monitor"], {"t": "move", "x": 0.5, "y": 0.5})
                        except Exception as e:
                            print("imleç taşınamadı:", e)
                    await ws.send_str(json.dumps({"type": "monitors", "list": mons, "current": cfg["monitor"]}))
            elif not a.view_only and "t" in m:
                try:
                    await loop.run_in_executor(input_worker, apply_input, cfg["monitor"], m)
                    if m.get("t") == "clipset":
                        await ws.send_str(json.dumps({"type": "clip_ok"}))
                    elif m.get("t") == "click":
                        info = await loop.run_in_executor(input_worker, click_info)
                        await ws.send_str(json.dumps({"type": "clickres", "ok": True, **info}))
                except Exception as e:
                    print("girdi hatası:", e)
                    if m.get("t") == "click":
                        await ws.send_str(json.dumps({"type": "clickres", "ok": False, "msg": str(e)[:150]}))
                    if m.get("t") == "clipset":
                        await ws.send_str(json.dumps({"type": "clip_err", "msg": str(e)[:200]}))
    finally:
        for tk in tasks:
            tk.cancel()
        if st.current is ws:
            st.current = None
        print(f"[{time.strftime('%H:%M:%S')}] Ayrıldı")
    return ws


MAX_UPLOAD = 500 * 1024 * 1024


async def upload(request):
    st: State = request.app["st"]
    ip = request.remote or "?"
    ok = check_password(st, ip, request.headers.get("X-Yama-Token", ""))
    if ok is None:
        return web.json_response({"ok": False, "msg": "çok fazla deneme"}, status=429)
    if not ok:
        return web.json_response({"ok": False, "msg": "parola yanlış"}, status=401)
    if st.args.view_only:
        return web.json_response({"ok": False, "msg": "sadece izleme modu"}, status=403)
    name = os.path.basename(urllib.parse.unquote(request.headers.get("X-Filename", "dosya")))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "dosya"
    folder = os.path.join(os.path.expanduser("~"), "Downloads", "Yama")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, name)
    if os.path.exists(dest):
        root, ext = os.path.splitext(name)
        dest = os.path.join(folder, f"{root}_{int(time.time())}{ext}")
    size = 0
    try:
        with open(dest, "wb") as f:
            async for chunk in request.content.iter_chunked(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise ValueError("dosya çok büyük (en fazla 500 MB)")
                f.write(chunk)
    except Exception as e:
        try: os.remove(dest)
        except OSError: pass
        return web.json_response({"ok": False, "msg": str(e)}, status=413)
    print(f"[{time.strftime('%H:%M:%S')}] Dosya alındı: {dest} ({size} bayt)")
    return web.json_response({"ok": True, "name": os.path.basename(dest)})


CONFIG = os.path.join(os.path.expanduser("~"), ".yama", "config.json")


def load_password(new=False):
    """Parola bir kere üretilip kaydedilir. (parola, yeni_mi)"""
    if not new:
        try:
            with open(CONFIG, encoding="utf-8") as f:
                pw = json.load(f).get("password")
            if isinstance(pw, str) and len(pw) >= 8:
                return pw, False
        except (OSError, ValueError):
            pass
    pw = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump({"password": pw}, f)
    except OSError:
        pass
    return pw, True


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
    p.add_argument("--new-password", action="store_true", help="kayıtlı parolayı yenile")
    p.add_argument("--fps", type=int, default=15)
    p.add_argument("--quality", type=int, default=55)
    p.add_argument("--scale", type=float, default=0.6)
    p.add_argument("--monitor", type=int, default=1, help="1 = ana ekran, 0 = hepsi")
    p.add_argument("--debug", action="store_true", help="her girdiyi ve ön plandaki pencereyi yaz")
    p.add_argument("--selftest", action="store_true", help="girdi tanı testi (Not Defteri ile)")
    p.add_argument("--confirm", action="store_true", help="her bağlantıda terminalden onay iste")
    p.add_argument("--view-only", action="store_true", help="sadece izle")
    a = p.parse_args()
    global DEBUG
    DEBUG = a.debug
    if a.selftest:
        if sys.platform != "win32":
            sys.exit("--selftest sadece Windows'ta çalışır.")
        selftest(); return
    note = ""
    if not a.password:
        a.password, fresh = load_password(a.new_password)
        note = "  (yeni üretildi ve kaydedildi)" if fresh else "  (kayıtlı)"
    if len(a.password) < 8:
        sys.exit("Parola en az 8 karakter olmalı.")

    if sys.platform == "win32":
        try:
            import ctypes
            if not ctypes.windll.shell32.IsUserAnAdmin():
                print("UYARI: Yönetici olarak çalışmıyorsun. Yönetici yetkili pencerelerde (bazı oyunlar,\n"
                      "       Görev Yöneticisi) tıklama/klavye çalışmaz. Sağ tık > Yönetici olarak çalıştır.\n")
        except Exception:
            pass
    url = f"http://{lan_ip()}:{a.port}"
    print("=" * 50)
    print(" YAMA v3.3 çalışıyor   girdi: " + ("SendInput (tarama kodu)" if WIN_INPUT else "pynput"))
    print(f" Aç      : {url}")
    print(f" Parola  : {a.password}" + note)
    print(" DPI modu: " + DPI_MODE + "   Ekranlar: " + " | ".join(
        f"{i}: {mo['width']}x{mo['height']} @({mo['left']},{mo['top']})" for i, mo in enumerate(MONS) if i))
    print(" Tailscale ile: PC'nin 100.x.x.x adresini kullan. Durdurmak için Ctrl+C.")
    print("=" * 50)
    try:
        import qrcode
        q = qrcode.QRCode(border=1); q.add_data(url); q.print_ascii(invert=True)
    except Exception:
        pass

    app = web.Application()
    app["st"] = State(a)
    app.add_routes([web.get("/", index), web.get("/ws", ws_handler), web.post("/upload", upload)])
    web.run_app(app, host=a.host, port=a.port, print=None)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
