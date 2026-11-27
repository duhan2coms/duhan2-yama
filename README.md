# Yama – Özel Uzak Masaüstü

Tek programlık, AnyDesk benzeri, sadece sana özel. Uzaktan kontrol edeceğin PC'de çalışır;
telefon ya da başka bir PC tarayıcıdan bağlanır. Ayrı sunucu gerekmez.

## Kurulum (Windows)
1. Python kur (python.org, kurarken **Add Python to PATH** işaretli olsun).
2. Zip'i aç, `baslat.bat`'a çift tıkla. İlk seferde gereken paketleri kurar.
3. Ekranda **adres** ve **parola** çıkar (QR kod da var).
4. Telefonda ya da diğer PC'nin tarayıcısında o adresi aç, parolayı gir.

Elle başlatmak: `python -m pip install -r requirements.txt` sonra `python yama.py`.

Seçenekler: `--password PAROLA` (sabit parola, en az 8 karakter), `--port 8080`,
`--confirm` (her bağlantıda PC'de onay sorar), `--view-only` (sadece izle),
`--monitor 2` (ikinci ekran), `--fps`, `--quality`, `--scale`.

## Nasıl bağlanırım?
- **Aynı Wi-Fi/ağ:** ekranda yazan `http://192.168.x.x:8080` adresi.
- **Başka ağdan (internet):** PC'ye doğrudan port açma. Güvenli yol: PC'ye ve telefona/diğer PC'ye
  **Tailscale** kur (ücretsiz), adres olarak PC'nin Tailscale IP'sini kullan. Alternatif: Cloudflare Tunnel (HTTPS verir).
- Windows güvenlik duvarı ilk çalıştırmada sorarsa **izin ver**.

## Kontroller
- **Telefon:** tek parmak sürükle = imleç, dokun = sol tık, uzun bas+sürükle = sürükle-bırak,
  iki parmak dokun = sağ tık, iki parmak dikey = kaydır, iki parmak aç/kapa = yakınlaştır.
  Alt çubukta klavye, Ctrl, Esc, Tab, kalite, mod.
- **PC tarayıcısı:** fare, tekerlek ve fiziksel klavye (Ctrl+C gibi kısayollar dahil) doğrudan çalışır.

## Güvenlik
- Parolasız bağlanılamaz; 5 hatalı denemede IP 10 dk kilitlenir. Aynı anda tek bağlantı vardır.
- Düz HTTP'de parola ağda açık gider. Sadece güvendiğin ağda ya da Tailscale içinde kullan.
- Başkasının PC'sinde ancak o kişi programı kendisi başlatırsa çalışır; `--confirm` ile her bağlantıya izin sorar.


## Yenilikler (v3)
- **Fare:** parmak hızına göre hızlanan imleç (yavaşta hassas, hızlıda uzağa), kaybolmayan küçük hareketler,
  ekran karesinden bağımsız hızlı imleç; yakınlaştırınca görünüm imleci takip eder.
- **Hareketler:** dokun = sol tık, çift dokun = çift tık, **dokun + basılı tut + sürükle = sürükle-bırak**,
  basılı tut = sağ tık, iki parmak dokun = sağ tık, üç parmak dokun = orta tık,
  iki parmak sürükle = kaydır (dikey/yatay), iki parmak aç/kapa = yakınlaştır.
  "Sürükle" düğmesi: açıkken tek parmakla sürüklemek sol tuşu basılı tutar. "Hız" düğmesi imleç hızını ayarlar.
- **Tuşlar:** Win, Alt+Tab, Ctrl+C/V/X/A/Z, Alt+F4, Del, F5, oklar...
- **Pano:** telefondan PC'ye metin koy / PC panosunu getir / PC'de yaz.
- **Dosya gönder:** telefondan PC'ye (PC'de `İndirilenler\Yama`). En fazla 500 MB.
- **Çift ekran:** "Ekran" düğmesiyle ekranlar arası geçiş.
- **Kalıcı parola:** ilk açılışta üretilir, `~/.yama/config.json` içinde saklanır (`--new-password` ile yenilenir).
- **Otomatik başlatma:** `otomatik_baslat_kur.bat`'ı yönetici olarak çalıştır; Windows açılınca Yama yönetici
  yetkisiyle kendiliğinden başlar. Kaldırmak için `otomatik_baslat_kaldir.bat`.
- Ekran değişmiyorsa kare gönderilmez (daha az veri).

## Oyunlarda (Metin2 vb.) kullanım
- **Yama'yı yönetici olarak çalıştır** (`baslat.bat` > sağ tık > Yönetici olarak çalıştır). Oyun yönetici olarak
  açılmışsa Yama da yönetici olmalı, yoksa Windows girdiyi engeller.
- Windows'ta fare/klavye `SendInput` ile **tarama koduyla** ve kısa basılı tutma süresiyle gönderilir (oyunların okuyabilmesi için).
- Oyunu **pencere** ya da **kenarlıksız pencere** modunda aç. Tam ekran (exclusive) modda ekran görüntüsü siyah gelebilir.
- Çalışmazsa `yama.py` penceresinde "SendInput başarısız" yazısı var mı bak ve bana yaz.

## Fare modları (alt çubukta "Mod")
- **Doğrudan** (varsayılan): parmağın değdiği yerde imleç, dokun = orada tık.
- **İz sürücü:** imleç parmakla göreli kayar, dokun = imlecin olduğu yere tık (dokunduğun yere DEĞİL).
- **Karma:** sürükleyince imleç göreli ve hassas kayar, dokun = dokunduğun yere tık.
Seçim hatırlanır. Her tıklamadan sonra telefonun üstünde tıklamanın nereye gittiği yazar.
