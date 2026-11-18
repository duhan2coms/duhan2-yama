# Yama – Özel Uzak Masaüstü (PC ↔ Telefon)

AnyDesk benzeri, sadece sana özel. Üç parça:

| Parça | Nerede çalışır | Görev |
|---|---|---|
| `server/` | Bir sunucu (VPS) veya evdeki PC | Röle + telefon sayfasını sunar |
| `host/host.py` | Kontrol edilecek PC | Ekranı yakalar, fare/klavyeyi uygular |
| `viewer/index.html` | Telefon tarayıcısı | Ekranı gösterir, dokunmatik kontrol |

## Kurulum
1. **Sunucu** (Node 18+):
   ```
   cd server && npm install
   YAMA_TOKEN="en-az-12-karakterlik-parola" PORT=8080 npm start
   ```
2. **PC**:
   ```
   pip install -r host/requirements.txt
   python host/host.py --server ws://SUNUCU:8080 --token "parola"
   ```
   (Windows/macOS için ek ayar gerekmez; macOS'ta Erişilebilirlik + Ekran Kaydı izni ver.)
3. **Telefon**: tarayıcıda `http://SUNUCU:8080` aç, oda adı (`yama`) ve parolayı gir.

## Güvenlik
- Parola olmadan bağlanılamaz; 5 hatalı denemede IP 10 dk kilitlenir.
- Internet üzerinden kullanacaksan **mutlaka HTTPS/WSS** kullan (Caddy/nginx ters vekil + Let's Encrypt, veya Tailscale/WireGuard ile sunucuyu hiç açmadan). Düz `ws://` yalnızca ev ağında/Tailscale içinde kullanılmalı.
- `--view-only` ile sadece izleme modu.

## Telefon kontrolleri
- Tek parmak sürükle: imleç (iz sürücü modu) · dokun: sol tık · uzun bas+sürükle: sürükle-bırak
- İki parmak dokun: sağ tık · iki parmak dikey: kaydır · iki parmak açma/kapama: yakınlaştır
- Alt çubuk: klavye, Ctrl, Esc, Tab, kalite, mod (iz sürücü/doğrudan)

## Notlar
Görüntü JPEG kareleri olarak WebSocket'ten akar (basit ve her ağda çalışır). İleride gecikmeyi azaltmak için WebRTC'ye geçilebilir.

## Başka birinin PC'sine bağlanmak (ör. Musa)
Musa'nın PC'sinde `host.py`'yi **Musa'nın kendisi** bilerek başlatmalı (gizli çalışmaz; terminalde görünür). Önerilen:
```
python host/host.py --server wss://SUNUCU --token "parola" --room musa --confirm
```
- `--room musa`: Musa'nın PC'si ayrı odada; kendi PC'n `yama` odasında kalır.
- `--confirm`: her bağlantıda Musa'ya "izin verilsin mi?" diye sorar; onaylamadan ekran gitmez.
- Sen telefondan veya PC tarayıcısından sunucu adresini açıp oda olarak `musa` yazarsın. PC tarayıcısında fiziksel klavye ve fare de çalışır.
