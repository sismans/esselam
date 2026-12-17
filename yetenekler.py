"""Esselam — günlük yetenekler (Siri / Google Asistan'da olup bilgisayarı yormayanlar).

İnternetsiz:  hesap, namaz vakitleri (astronomik hesap, Diyanet temkinleri), müzik/video kontrolü,
              pil, ekran görüntüsü, karanlık tema, gece ışığı, parlaklık, Wi-Fi, Bluetooth,
              klasörler, notlar, atasözü, bilgisayarı uyutma.
İnternetli:   hava durumu (Open-Meteo), döviz (open.er-api.com), Vikipedi özetleri.
              Bunlara yalnızca soru sorulunca, anahtar/hesap gerekmeden bağlanılır.
"""
import datetime as dt
import json
import math
import os
import random
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

KIMLIK = "Esselam/0.11 (+https://github.com/sismans/esselam)"   # Vikimedya kuralı: tanıtıcı kimlik ve iletişim


def _getir(url, zaman_asimi=6):
    istek = urllib.request.Request(url, headers={"User-Agent": KIMLIK})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
        return json.loads(yanit.read().decode("utf-8"))


def _ondalik(x, basamak=2):
    """3.5 -> '3,5'; 4.0 -> '4'; 1234567 -> '1.234.567'"""
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}".replace(",", ".")
    metin = f"{x:,.{basamak}f}".rstrip("0").rstrip(".")
    return metin.replace(",", "_").replace(".", ",").replace("_", ".")


# ================================================================ sayılar ve hesap

BIRLER = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7,
          "sekiz": 8, "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50,
          "altmış": 60, "yetmiş": 70, "seksen": 80, "doksan": 90}
BUYUK = {"bin": 1000, "milyon": 10 ** 6, "milyar": 10 ** 9}
_SAYI_EKLERI = ("ün", "un", "in", "ın", "nin", "nın", "nun", "nün", "ü", "u", "i", "ı", "e", "a",
                "ye", "ya", "de", "da", "te", "ta", "den", "dan", "ten", "tan", "si", "sı", "su", "sü", "inde", "ında", "ünde", "unda", "nde", "nda", "ine", "ına", "üne", "una")


ISLECLER = {"artı": "+", "eksi": "-", "çarpı": "*", "kere": "*", "kez": "*", "x": "*", "bölü": "/", "yüzde": "%",
            "üzeri": "^", "üssü": "^"}


def _kelime_sayi(k):
    """Tek kelimenin sayı değeri (ekli olabilir): 'yüzün' -> 100, '25i' -> 25."""
    r = re.fullmatch(r"(\d+)(?:virgül(\d+))?[a-zçğıöşü]*", k)       # "2virgül5" = 2,5 (sadeleştirmeden)
    if r:
        return float(r.group(1) + ("." + r.group(2) if r.group(2) else ""))
    if k in ISLECLER:
        return None
    degerler = dict(BIRLER, yüz=100, **BUYUK)
    for kok in sorted(degerler, key=len, reverse=True):
        if k == kok or (k.startswith(kok) and k[len(kok):] in _SAYI_EKLERI):
            return degerler[kok]
    return None


def sayilari_oku(kelimeler):
    """Kelime listesini [sayı veya işleç] dizisine çevirir: 'iki yüz elli artı üç' -> [250, '+', 3]."""
    cikti, toplam, grup, sayi_var = [], 0, 0, False

    def bitir():
        nonlocal toplam, grup, sayi_var
        if sayi_var:
            cikti.append(toplam + grup)
        toplam, grup, sayi_var = 0, 0, False

    for k in kelimeler:
        deger = _kelime_sayi(k)
        if deger is not None and not k[0].isdigit():
            kok = next((x for x in ("milyar", "milyon", "bin", "yüz") if k.startswith(x)), None)
            if kok == "yüz" and not k.startswith("yüzde"):
                grup = (grup or 1) * 100
            elif kok in BUYUK:
                toplam += (grup or 1) * BUYUK[kok]
                grup = 0
            elif kok is None:
                grup += deger
            sayi_var = True
            continue
        if deger is not None:                  # rakamla yazılmış sayı
            bitir()
            cikti.append(deger)
            continue
        if k.startswith("buçuk") and sayi_var:
            grup += 0.5
            continue
        bitir()
        islec = ISLECLER.get(k)
        if islec:
            cikti.append(islec)
        elif k == "virgül":
            cikti.append(",")
    bitir()
    # "iki virgül beş" -> 2,5 ; "üç virgül on dört" -> 3,14
    i = 1
    while i < len(cikti) - 1:
        a, b = cikti[i - 1], cikti[i + 1]
        if cikti[i] == "," and not isinstance(a, str) and not isinstance(b, str) and b == int(b):
            cikti[i - 1:i + 2] = [a + b / 10 ** len(str(int(b)))]
        else:
            i += 1
    return [x for x in cikti if x != ","]


def hesapla(kelimeler):
    """Basit sesli hesap: 'yirmi üç çarpı on dört', 'iki yüzün yüzde on beşi', 'yüz bölü üç'."""
    dizi = sayilari_oku(kelimeler)
    if not any(isinstance(x, str) for x in dizi) or not any(isinstance(x, float) or isinstance(x, int)
                                                            for x in dizi):
        return None
    # yüzde: "200'ün yüzde 15'i" -> 200 * 15 / 100 ; "yüzde 15'i 200" de olur
    while "%" in dizi:
        i = dizi.index("%")
        if i + 1 >= len(dizi) or isinstance(dizi[i + 1], str):
            return None
        oran = dizi[i + 1]
        if i > 0 and not isinstance(dizi[i - 1], str):
            dizi[i - 1:i + 2] = [dizi[i - 1] * oran / 100]
        elif i + 2 < len(dizi) and not isinstance(dizi[i + 2], str):
            dizi[i:i + 3] = [dizi[i + 2] * oran / 100]
        else:
            return None
    # önce üs, sonra çarpma/bölme, sonra toplama/çıkarma
    try:
        for islecler in (("^",), ("*", "/"), ("+", "-")):
            i = 1
            while i < len(dizi) - 1:
                if dizi[i] in islecler:
                    a, b = dizi[i - 1], dizi[i + 1]
                    if isinstance(a, str) or isinstance(b, str):
                        return None
                    if dizi[i] == "^" and abs(b) > 1000:
                        return None
                    sonuc = {"*": lambda: a * b, "/": lambda: a / b, "+": lambda: a + b,
                             "-": lambda: a - b, "^": lambda: a ** b}[dizi[i]]()
                    dizi[i - 1:i + 2] = [sonuc]
                else:
                    i += 1
    except ZeroDivisionError:
        return "sifira"
    if len(dizi) != 1 or isinstance(dizi[0], str):
        return None
    return dizi[0]


_HESAP_DOLGU = {"sayısının", "sayının", "sayı", "sayısı", "nedir", "kaçtır", "kaç", "ne", "eder", "yapar",
                "hesapla", "bul", "söyle", "acaba", "bana", "kökünü", "olur", "aç"}


def ozel_hesap(kelimeler):
    """Kök, kare, küp: "27'nin küp kökü", "yüz kırk dörtün karekökü", "on ikinin karesi", "üçün küpü".
    Ses tanıma "küp kökü"nü "küp köpüğü" diye duyabilir; küpün yanındaki "kök/köp…" kök sayılır.
    Dönüş: sonuç (sayı) ya da None."""
    k = [w for w in kelimeler if w not in _HESAP_DOLGU]
    metin = " ".join(k)
    r = (re.search(r"\b(?P<islem>karekök\w*|kare kök\w*|kare köp\w*)", metin) or
         re.search(r"\b(?P<islem>küp ?k[öo][kp]\w*|küpkök\w*)", metin) or
         re.search(r"\b(?P<islem>karesi\w*|karesini)\b", metin) or
         re.search(r"\b(?P<islem>küpü\w*)\b", metin))
    if not r:
        return None
    islem = r.group("islem")
    once, sonra = metin[:r.start()].split(), metin[r.end():].split()
    dizi = sayilari_oku(once) or sayilari_oku(sonra)
    if len(dizi) == 2 and dizi[0] == "-" and not isinstance(dizi[1], str):
        dizi = [-dizi[1]]                                         # "eksi sekizin küp kökü"
    if len(dizi) != 1 or isinstance(dizi[0], str):
        return None
    x = dizi[0]
    if islem.startswith("kare") and " " not in islem.strip() and not islem.startswith("karek"):
        return x * x                                              # karesi
    if islem.startswith("küpü"):
        return x ** 3
    if islem.startswith("küp"):
        kok = abs(x) ** (1 / 3)
        if abs(round(kok) ** 3 - abs(x)) < 1e-9:
            kok = round(kok)
        return kok if x >= 0 else -kok
    if x < 0:
        return "eksi"
    kok = math.sqrt(x)
    return round(kok) if abs(round(kok) ** 2 - x) < 1e-9 else kok


# ================================================================ konum (şehir)

def sehir_bul(ad):
    """Şehir adından enlem/boylam (Open-Meteo, bir kez internet). (ad, enlem, boylam) ya da None."""
    url = ("https://geocoding-api.open-meteo.com/v1/search?count=5&language=tr&format=json&name="
           + urllib.parse.quote(ad))
    sonuclar = _getir(url).get("results") or []
    if not sonuclar:
        return None
    tr = [s for s in sonuclar if s.get("country_code") == "TR"]
    s = (tr or sonuclar)[0]
    return s["name"], s["latitude"], s["longitude"]


def konum(ayar):
    if ayar.get("enlem") is not None and ayar.get("boylam") is not None:
        return ayar.get("sehir", ""), ayar["enlem"], ayar["boylam"]
    return None


# ================================================================ namaz vakitleri

VAKITLER = ["İmsak", "Güneş", "Öğle", "İkindi", "Akşam", "Yatsı"]
_TEMKIN = [0, -7, 5, 4, 7, 0]           # Diyanet temkinleri (dakika)


def namaz_vakitleri(enlem, boylam, gun=None):
    """Diyanet yöntemi (imsak 18°, yatsı 17°, ikindi gölge = 1 boy) ile vakitler: {ad: datetime}."""
    gun = gun or dt.date.today()
    yerel = dt.datetime.combine(gun, dt.time(12)).astimezone()
    tz = yerel.utcoffset().total_seconds() / 3600
    jd = (dt.datetime(gun.year, gun.month, gun.day, 12) - dt.datetime(2000, 1, 1, 12)).days + 2451545.0 \
        - boylam / 360
    d = jd - 2451545.0
    g = math.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    lam = math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    e = math.radians(23.439 - 0.00000036 * d)
    ra = (math.degrees(math.atan2(math.cos(e) * math.sin(lam), math.cos(lam))) / 15) % 24
    egim = math.asin(math.sin(e) * math.sin(lam))
    zd = q / 15 - ra
    zd = (zd + 12) % 24 - 12
    ogle = 12 + tz - boylam / 15 - zd
    en = math.radians(enlem)

    def fark(aci):
        x = (-math.sin(math.radians(aci)) - math.sin(egim) * math.sin(en)) / (math.cos(egim) * math.cos(en))
        return math.degrees(math.acos(max(-1, min(1, x)))) / 15

    ikindi_aci = -math.degrees(math.atan(1 / (1 + math.tan(abs(en - egim)))))
    saatler = [ogle - fark(18), ogle - fark(0.833), ogle, ogle + fark(ikindi_aci),
               ogle + fark(0.833), ogle + fark(17)]
    sonuc = {}
    for ad, s, temkin in zip(VAKITLER, saatler, _TEMKIN):
        dakika = round(s * 60) + temkin
        sonuc[ad] = dt.datetime.combine(gun, dt.time(0)) + dt.timedelta(minutes=dakika)
    return sonuc


# ================================================================ hava durumu

HAVA_KODU = {0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
             51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 56: "dondurucu çisenti",
             57: "dondurucu çisenti", 61: "hafif yağmurlu", 63: "yağmurlu", 65: "şiddetli yağmurlu",
             66: "dondurucu yağmur", 67: "dondurucu yağmur", 71: "hafif kar yağışlı", 73: "kar yağışlı",
             75: "yoğun kar yağışlı", 77: "kar taneli", 80: "sağanak yağışlı", 81: "sağanak yağışlı",
             82: "şiddetli sağanaklı", 85: "kar sağanaklı", 86: "yoğun kar sağanaklı", 95: "gök gürültülü",
             96: "dolu ihtimalli fırtınalı", 99: "dolulu fırtınalı"}


def hava(enlem, boylam):
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={enlem}&longitude={boylam}"
           "&current=temperature_2m,weather_code,wind_speed_10m,apparent_temperature"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
           "&timezone=auto&forecast_days=3")
    return _getir(url)


def _derece(x):
    return f"eksi {abs(round(x))}" if round(x) < 0 else f"{round(x)}"


def hava_soyle(veri, gun_no, sehir, yagis_sor=False):
    if gun_no == 0:
        s = veri["current"]
        g = veri["daily"]
        durum = HAVA_KODU.get(s["weather_code"], "değişken")
        yagis = g["precipitation_probability_max"][0]
        metin = (f"{sehir} şu an {durum}, {_derece(s['temperature_2m'])} derece. "
                 f"Bugün en yüksek {_derece(g['temperature_2m_max'][0])}, "
                 f"en düşük {_derece(g['temperature_2m_min'][0])} derece.")
    else:
        g = veri["daily"]
        durum = HAVA_KODU.get(g["weather_code"][gun_no], "değişken")
        yagis = g["precipitation_probability_max"][gun_no]
        ad = "Yarın" if gun_no == 1 else "Öbür gün"
        metin = (f"{ad} {sehir} {durum}. En yüksek {_derece(g['temperature_2m_max'][gun_no])}, "
                 f"en düşük {_derece(g['temperature_2m_min'][gun_no])} derece.")
    if yagis is not None and (yagis >= 30 or yagis_sor):
        metin += f" Yağış ihtimali yüzde {yagis}." if yagis else " Yağış beklenmiyor."
        kod = veri["daily"]["weather_code"][gun_no] if gun_no else veri["daily"]["weather_code"][0]
        if yagis_sor and yagis:
            tur = ("kar" if kod in (71, 73, 75, 77, 85, 86) else
                   "karla karışık yağmur" if kod in (66, 67) else
                   "gök gürültülü sağanak" if kod >= 95 else
                   "yağmur" if kod in (51, 53, 55, 56, 57, 61, 63, 65, 80, 81, 82) else None)
            if tur:
                metin += f" Beklenen yağış {tur}."
    return metin


# ================================================================ döviz

PARA = {"dolar": ("USD", "dolar"), "euro": ("EUR", "euro"), "avro": ("EUR", "euro"), "yuro": ("EUR", "euro"),
        "sterlin": ("GBP", "sterlin"), "pound": ("GBP", "sterlin"), "riyal": ("SAR", "riyal"),
        "manat": ("AZN", "manat"), "ruble": ("RUB", "ruble"), "yen": ("JPY", "yen"),
        "frank": ("CHF", "İsviçre frangı"), "frangı": ("CHF", "İsviçre frangı"), "dinar": ("KWD", "dinar"),
        "dirhem": ("AED", "dirhem")}


def kur(kod):
    veri = _getir("https://open.er-api.com/v6/latest/" + kod)
    return veri["rates"]["TRY"]


# ================================================================ Vikipedi

def vikipedi(konu):
    ara = _getir("https://tr.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1"
                 "&srsearch=" + urllib.parse.quote(konu))
    bulunan = ara.get("query", {}).get("search", [])
    if not bulunan:
        return None
    baslik = bulunan[0]["title"]
    ozet = _getir("https://tr.wikipedia.org/api/rest_v1/page/summary/"
                  + urllib.parse.quote(baslik.replace(" ", "_")))
    metin = re.sub(r"\s*\([^)]*\)", "", ozet.get("extract", "")).strip()
    cumleler = re.split(r"(?<=[.!?])\s+", metin)
    sonuc = ""
    for c in cumleler:
        if len(sonuc) + len(c) > 320 and sonuc:
            break
        sonuc += (" " if sonuc else "") + c
    return baslik, sonuc


# ================================================================ müzik / video (MPRIS)

def _bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION)


def _oynaticilar():
    from gi.repository import GLib
    bus = _bus()
    adlar = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "ListNames", None, None, 0, 3000, None).unpack()[0]
    sonuc = []
    for ad in adlar:
        if not ad.startswith("org.mpris.MediaPlayer2."):
            continue
        try:
            durum = bus.call_sync(ad, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                                  GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus")),
                                  None, 0, 2000, None).unpack()[0]
        except Exception:
            continue
        sonuc.append((ad, durum))
    return sonuc


def medya(komut):
    """komut: Pause, Play, Next, Previous. Uygun oynatıcı yoksa False."""
    oynaticilar = _oynaticilar()
    if komut == "Pause":
        hedef = [a for a, d in oynaticilar if d == "Playing"]
    elif komut == "Play":
        hedef = [a for a, d in oynaticilar if d == "Paused"]
    else:
        hedef = [a for a, d in oynaticilar if d == "Playing"] or [a for a, d in oynaticilar]
    for ad in hedef[:1]:
        _bus().call_sync(ad, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", komut,
                         None, None, 0, 3000, None)
        return True
    return False


def calan_var(durum="Playing"):
    try:
        return any(d == durum for _, d in _oynaticilar())
    except Exception:
        return False


# ================================================================ sistem

def pil():
    """(yüzde, şarj oluyor mu, kalan dakika) ya da None (masaüstü bilgisayar)."""
    from gi.repository import Gio, GLib
    try:
        sistem = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        ozellik = sistem.call_sync("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice",
                                   "org.freedesktop.DBus.Properties", "GetAll",
                                   GLib.Variant("(s)", ("org.freedesktop.UPower.Device",)),
                                   None, 0, 3000, None).unpack()[0]
    except Exception:
        return None
    if not ozellik.get("IsPresent"):
        return None
    return ozellik["Percentage"], ozellik["State"] in (1, 4), ozellik.get("TimeToEmpty", 0) // 60


def parlaklik(yon):
    yontem = "StepUp" if yon == "artir" else "StepDown"
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.SettingsDaemon.Power",
                    "--object-path", "/org/gnome/SettingsDaemon/Power",
                    "--method", f"org.gnome.SettingsDaemon.Power.Screen.{yontem}"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def gsettings(sema, anahtar, deger):
    subprocess.run(["gsettings", "set", sema, anahtar, deger], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def wifi(acik):
    subprocess.run(["nmcli", "radio", "wifi", "on" if acik else "off"], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def bluetooth(acik):
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.SettingsDaemon.Rfkill",
                    "--object-path", "/org/gnome/SettingsDaemon/Rfkill", "--method",
                    "org.freedesktop.DBus.Properties.Set", "org.gnome.SettingsDaemon.Rfkill",
                    "BluetoothAirplaneMode", f"<{'false' if acik else 'true'}>"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ekran_goruntusu():
    klasor = Path(_kullanici_klasoru("PICTURES")) / "Ekran Görüntüleri"
    klasor.mkdir(parents=True, exist_ok=True)
    yol = klasor / f"Ekran görüntüsü {dt.datetime.now():%Y-%m-%d %H-%M-%S}.png"
    time.sleep(1.2)                         # konuşma bitsin, pencere yerleşsin
    subprocess.run(["gnome-screenshot", "-f", str(yol)], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    return yol


def _kullanici_klasoru(tur):
    try:
        yol = subprocess.run(["xdg-user-dir", tur], capture_output=True, text=True).stdout.strip()
        if yol:
            return yol
    except FileNotFoundError:
        pass
    return str(Path.home())


KLASOR_ADI = {"DOWNLOAD": "İndirilenler", "DOCUMENTS": "Belgeler", "DESKTOP": "Masaüstü",
              "PICTURES": "Resimler", "MUSIC": "Müzik", "VIDEOS": "Videolar", "HOME": "Ev"}
KLASORLER = {"indirilen": "DOWNLOAD", "indirdiklerim": "DOWNLOAD", "belgeler": "DOCUMENTS",
             "belgelerim": "DOCUMENTS", "masaüstü": "DESKTOP", "resimler": "PICTURES",
             "resimlerim": "PICTURES", "fotoğraflar": "PICTURES", "fotoğraflarım": "PICTURES",
             "müzikler": "MUSIC", "müziklerim": "MUSIC", "videolar": "VIDEOS", "videolarım": "VIDEOS",
             "ev klasörü": "HOME", "kişisel klasör": "HOME"}


def klasor_ac(tur):
    from gi.repository import Gio
    yol = str(Path.home()) if tur == "HOME" else _kullanici_klasoru(tur)
    Gio.AppInfo.launch_default_for_uri(Path(yol).as_uri(), None)


# ================================================================ notlar

def not_dosyasi():
    return Path(_kullanici_klasoru("DOCUMENTS")) / "Esselam Notları.txt"


def not_ekle(metin):
    yol = not_dosyasi()
    yol.parent.mkdir(parents=True, exist_ok=True)
    with open(yol, "a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%d.%m.%Y %H:%M}  {metin}\n")


def notlar(adet=5):
    try:
        satirlar = [s.strip() for s in not_dosyasi().read_text(encoding="utf-8").splitlines() if s.strip()]
    except OSError:
        return []
    return [s.split("  ", 1)[-1] for s in satirlar[-adet:]]


ATASOZLERI = [
    "Damlaya damlaya göl olur.", "Sakla samanı, gelir zamanı.", "Komşu komşunun külüne muhtaçtır.",
    "Bir elin nesi var, iki elin sesi var.", "Tatlı dil yılanı deliğinden çıkarır.",
    "Ağaç yaşken eğilir.", "İşleyen demir ışıldar.", "Sabreden derviş muradına ermiş.",
    "Bin bilsen de bir bilene danış.", "Acele işe şeytan karışır.", "Gülme komşuna, gelir başına.",
    "Ayağını yorganına göre uzat.", "Az olsun, öz olsun.", "Bugünün işini yarına bırakma.",
    "Dost kara günde belli olur.", "Söz gümüşse sükût altındır.",
]


# ================================================================ altın (Harem Altın)

def _ws_oku(sok):
    """Tek bir websocket çerçevesi okur (sunucudan gelen, maskesiz)."""
    def tam(n):
        veri = b""
        while len(veri) < n:
            parca = sok.recv(n - len(veri))
            if not parca:
                raise ConnectionError("bağlantı kapandı")
            veri += parca
        return veri
    b1, b2 = tam(2)
    uzunluk = b2 & 0x7F
    if uzunluk == 126:
        uzunluk = int.from_bytes(tam(2), "big")
    elif uzunluk == 127:
        uzunluk = int.from_bytes(tam(8), "big")
    yuk = tam(uzunluk)
    return b1 & 0x0F, yuk


def _ws_yaz(sok, metin):
    veri = metin.encode()
    maske = os.urandom(4)
    baslik = bytes([0x81, 0x80 | len(veri)]) if len(veri) < 126 else \
        bytes([0x81, 0xFE]) + len(veri).to_bytes(2, "big")
    sok.sendall(baslik + maske + bytes(b ^ maske[i % 4] for i, b in enumerate(veri)))


def harem_fiyatlari(zaman_asimi=8):
    """Harem Altın'ın canlı fiyat yayınından bir kez fiyat alır: {kod: {"alis":.., "satis":..}}."""
    import base64
    import socket
    import ssl
    host = "hrmsocketonly.haremaltin.com"
    ham = socket.create_connection((host, 443), timeout=zaman_asimi)
    sok = ssl.create_default_context().wrap_socket(ham, server_hostname=host)
    try:
        anahtar = base64.b64encode(os.urandom(16)).decode()
        sok.sendall((f"GET /socket.io/?EIO=4&transport=websocket HTTP/1.1\r\nHost: {host}\r\n"
                     f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {anahtar}\r\n"
                     f"Sec-WebSocket-Version: 13\r\nOrigin: https://www.haremaltin.com\r\n"
                     f"User-Agent: Mozilla/5.0 {KIMLIK}\r\n\r\n").encode())
        yanit = b""
        while b"\r\n\r\n" not in yanit:
            parca = sok.recv(1024)
            if not parca:
                raise ConnectionError("el sıkışma yok")
            yanit += parca
        if b" 101 " not in yanit.split(b"\r\n")[0]:
            raise ConnectionError(yanit.split(b"\r\n")[0].decode(errors="replace"))
        bitis = time.time() + zaman_asimi
        while time.time() < bitis:
            tur, yuk = _ws_oku(sok)
            if tur == 8:
                break
            mesaj = yuk.decode("utf-8", errors="replace")
            if mesaj.startswith("0"):
                _ws_yaz(sok, "40")                    # varsayılan kanala bağlan
            elif mesaj == "2":
                _ws_yaz(sok, "3")                     # ping -> pong
            elif mesaj.startswith("42"):
                olay = json.loads(mesaj[2:])
                if olay[0] == "price_changed":
                    return olay[1].get("data", {})
        raise TimeoutError("fiyat gelmedi")
    finally:
        try:
            sok.close()
        except OSError:
            pass


# söylenen ad -> (Harem kodu, okunuşu, birim)
ALTIN_TURLERI = [
    ("çeyrek", "CEYREK_YENI", "çeyrek altın", "adet"), ("yarım", "YARIM_YENI", "yarım altın", "adet"),
    ("gremse", "GREMESE_YENI", "gremse altın", "adet"), ("ata beşli", "ATA5_YENI", "beşli ata", "adet"),
    ("beşli", "ATA5_YENI", "beşli ata", "adet"), ("ata", "ATA_YENI", "ata altın", "adet"),
    ("cumhuriyet", "ATA_YENI", "ata altın", "adet"), ("tam", "TEK_YENI", "tam altın", "adet"),
    ("has", "ALTIN", "has altın", "gram"), ("22 ayar", "AYAR22", "22 ayar altın", "gram"),
    ("yirmi iki ayar", "AYAR22", "22 ayar altın", "gram"), ("bilezik", "AYAR22", "22 ayar altın", "gram"),
    ("14 ayar", "AYAR14", "14 ayar altın", "gram"), ("on dört ayar", "AYAR14", "14 ayar altın", "gram"),
    ("ons", "ONS", "ons altın", "dolar"), ("gümüş", "GUMUSTRY", "gram gümüş", "gram"),
    ("gram", "KULCEALTIN", "gram altın", "gram"),
]


def altin_soyle(m, miktar=1):
    """'çeyrek altın kaç lira' -> Harem Altın'ın son alış/satış fiyatı."""
    tur = next((t for t in ALTIN_TURLERI if re.search(rf"\b{t[0]}", m)), ALTIN_TURLERI[-1])
    _, kod, ad, birim = tur
    veri = harem_fiyatlari().get(kod)
    if not veri:
        return None
    alis, satis = float(veri["alis"]), float(veri["satis"])
    basamak = 0 if satis >= 1000 else 2
    para = "dolar" if birim == "dolar" else "lira"
    if miktar != 1:
        metin = (f"{_ondalik(miktar)} {ad} Harem Altın'da yaklaşık {_ondalik(round(satis * miktar, basamak))} "
                 f"{para}. Bozdurursanız {_ondalik(round(alis * miktar, basamak))} {para}.")
    else:
        metin = (f"Harem Altın'da {ad}: satış {_ondalik(round(satis, basamak))}, "
                 f"alış {_ondalik(round(alis, basamak))} {para}.")
    try:
        an = dt.datetime.strptime(veri["tarih"], "%d-%m-%Y %H:%M:%S")
        if an.date() != dt.date.today():
            aylar = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
            saat = f"{an.hour}" if an.minute == 0 else f"{an.hour} {an.minute:02d}"
            metin += f" Piyasa kapalı; bu, {an.day} {aylar[an.month - 1]} saat {saat} fiyatı."
    except (KeyError, ValueError):
        pass
    return metin


# ================================================================ pencereler (Esselam GNOME eklentisi)

EKLENTI = "esselam@esselam"


class EklentiYok(Exception):
    pass


def _pencere_cagir(yontem, imza=None, deger=None):
    from gi.repository import GLib
    try:
        return _bus().call_sync("org.esselam.Pencere", "/org/esselam/Pencere", "org.esselam.Pencere", yontem,
                                GLib.Variant(imza, deger) if imza else None, None, 0, 3000, None).unpack()[0]
    except GLib.Error as hata:
        raise EklentiYok(str(hata)) from hata


def pencere_one_getir(aranan):
    """Uygulama adı / pencere başlığı içinde 'aranan' geçen pencereyi öne getirir. Bulunan başlık ya da ''."""
    return _pencere_cagir("OneGetir", "(s)", (aranan,))


def pencere_listesi():
    return json.loads(_pencere_cagir("Pencereler"))


def etkin_pencere(islem):
    return _pencere_cagir("EtkinPencere", "(s)", (islem,))


def masaustunu_goster():
    return _pencere_cagir("MasaustunuGoster")


def hepsini_kapat():
    return _pencere_cagir("HepsiniKapat")


def tus(tuslar, uygulama=""):
    """'ctrl+Tab' gibi bir kısayolu kullanıcının penceresine (ya da 'uygulama'nın son penceresine) gönderir."""
    return _pencere_cagir("Tus", "(ss)", (tuslar, uygulama))


_YONTEMLER = set()


def eklenti_yontemi_var(ad):
    """Çalışan eklenti bu yöntemi biliyor mu? (Yeni sürüm ancak oturum yeniden açılınca devreye girer.)"""
    if ad in _YONTEMLER:
        return True
    from gi.repository import GLib
    try:
        xml = _bus().call_sync("org.esselam.Pencere", "/org/esselam/Pencere",
                               "org.freedesktop.DBus.Introspectable", "Introspect", None, None, 0, 2000,
                               None).unpack()[0]
    except GLib.Error as hata:
        raise EklentiYok(str(hata)) from hata
    _YONTEMLER.update(re.findall(r'<method name="(\w+)"', xml))
    return ad in _YONTEMLER


# ---------------------------------------------------------------- kısayol simgeleri

def site_simgesi(adres, zaman_asimi=6):
    """Sitenin kendi simgesini (favicon) indirir, ~/.config/esselam/simgeler/<site>.png olarak saklar.
    Yalnızca kısayol ayarlanırken, o sitenin kendisine bağlanır. Dönüş: dosya yolu ya da None."""
    import html.parser
    import urllib.parse
    import urllib.request

    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    import ayarlar
    parca = urllib.parse.urlparse(adres)
    if parca.scheme not in ("http", "https") or not parca.netloc:
        return None
    kok_adres = f"{parca.scheme}://{parca.netloc}"
    klasor = ayarlar.AYAR_DOSYASI.parent / "simgeler"
    klasor.mkdir(parents=True, exist_ok=True)
    hedef = klasor / (re.sub(r"[^\w.-]", "_", parca.netloc) + ".png")

    def getir(url):
        istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) " + KIMLIK})
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
            return yanit.geturl(), yanit.read(2_000_000)

    class Bagimlar(html.parser.HTMLParser):
        def __init__(self):
            super().__init__()
            self.adaylar = []

        def handle_starttag(self, etiket, nitelik):
            n = dict(nitelik)
            rel = (n.get("rel") or "").lower()
            if etiket == "link" and "icon" in rel and n.get("href"):
                boy = 0
                for b in (n.get("sizes") or "").split():
                    try:
                        boy = max(boy, int(b.lower().split("x")[0]))
                    except ValueError:
                        pass
                if "apple-touch" in rel:
                    boy = max(boy, 180)
                if (n.get("type") or "").endswith("svg") or n["href"].split("?")[0].endswith(".svg"):
                    boy = max(boy, 120)
                self.adaylar.append((boy, n["href"]))

    adaylar = []
    try:
        son_url, govde = getir(adres)
        b = Bagimlar()
        b.feed(govde.decode("utf-8", "ignore"))
        adaylar = [urllib.parse.urljoin(son_url, h) for _, h in sorted(b.adaylar, reverse=True)]
    except Exception:
        pass
    adaylar += [kok_adres + "/apple-touch-icon.png", kok_adres + "/favicon.ico"]
    for url in adaylar:
        try:
            _, veri = getir(url)
            yukleyici = GdkPixbuf.PixbufLoader()
            yukleyici.write(veri)
            yukleyici.close()
            pb = yukleyici.get_pixbuf()
            if not pb or pb.get_width() < 16:
                continue
            pb = pb.scale_simple(64, 64, GdkPixbuf.InterpType.BILINEAR)
            pb.savev(str(hedef), "png", [], [])
            return str(hedef)
        except Exception:
            continue
    return None


# ---------------------------------------------------------------- oyun ve uygulama kapatma

# (söylenecek ad, duyulabilecek adlar, süreç deseni (pgrep -f), flatpak kimliği)
OYUN_SURECLERI = [
    ("PlayStation 3 oyununu", ["rpcs3", "playstation 3", "ps3", "pleystation 3", "play station 3"],
     r"rpcs3\.AppImage|/rpcs3( |$)|rpcs3/AppRun", None),
    ("PlayStation 2 oyununu", ["pcsx2", "playstation 2", "ps2", "pleystation 2", "play station 2"],
     r"pcsx2-qt", "net.pcsx2.PCSX2"),
    ("PlayStation oyununu", ["duckstation", "playstation 1", "ps1", "playstation"], r"duckstation-qt",
     "org.duckstation.DuckStation"),
    ("Nintendo Switch oyununu", ["ryujinx", "switch", "nintendo switch"], r"[Rr]yujinx", "org.ryujinx.Ryujinx"),
    ("Xbox oyununu", ["xenia", "xbox", "iksbox"], r"xenia-edge\.AppImage|bin/xenia_edge", None),
    ("Nintendo 64 oyununu", ["gopher64", "nintendo 64", "n64"], r"bin/gopher64", "io.github.gopher64.gopher64"),
    ("Süper Nintendo oyununu", ["snes9x", "süper nintendo", "snes"], r"snes9x-gtk", "com.snes9x.Snes9x"),
    ("Nintendo oyununu", ["fceux", "nintendo", "nes", "atari"], r"/usr/games/fceux|(^| )fceux( |$)", None),
    ("Dolphin oyununu", ["dolphin", "wii", "gamecube"], r"dolphin-emu", "org.DolphinEmu.dolphin-emu"),
    ("RetroArch'ı", ["retroarch", "retro arch"], r"(^|/)retroarch( |$)", "org.libretro.RetroArch"),
    ("Minecraft'ı", ["minecraft", "maynkraft"], r"net\.minecraft|minecraft/versions|\.minecraft/", None),
    ("TLauncher'ı", ["tlauncher", "launcher"], r"TLauncher\.jar", None),
    ("Rigs of Rods'u", ["rigs of rods", "ror"], r"RunRoR|rigs-of-rods-linux/RoR", None),
]
# Wine ile açılan Windows oyunları (Test Drive gibi): bunlar oyun değil, Wine'ın kendi parçaları
WINE_SISTEM = {"services.exe", "winedevice.exe", "plugplay.exe", "explorer.exe", "rpcss.exe", "svchost.exe",
               "tabtip.exe", "conhost.exe", "start.exe", "wineboot.exe", "winemenubuilder.exe", "rundll32.exe"}
ESDE_DESENI = r"(^|/)es-de( |$)|ES-DE.*\.AppImage|ES-DE/AppRun|esde_agsiz\.sh"


def _pgrep(desen):
    try:
        cikti = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", desen], capture_output=True,
                               text=True).stdout
    except OSError:
        return []
    sonuc = []
    for p in map(int, cikti.split()):
        if p == os.getpid():
            continue
        try:      # komut satırında oyun adı geçen kabuk/betik süreçleri oyunun kendisi değil
            if Path(f"/proc/{p}/comm").read_text().strip() in ("bash", "sh", "dash", "python3", "python",
                                                                 "pgrep", "grep", "timeout", "sleep"):
                continue
        except OSError:
            continue
        sonuc.append(p)
    return sonuc


def _wine_oyunlari():
    """Wine altında çalışan .exe süreçleri (sistem parçaları hariç)."""
    pidler = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            if p.stat().st_uid != os.getuid():
                continue
            arg0 = (p / "cmdline").read_bytes().split(b"\0")[0].decode("utf-8", "ignore")
        except OSError:
            continue
        ad = arg0.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if ad.endswith(".exe") and ad not in WINE_SISTEM:
            pidler.append(int(p.name))
    return pidler


def acik_oyunlar():
    """Şu an çalışan oyunlar/emülatörler: [(söylenecek ad, desen, flatpak, pidler)]."""
    acik = []
    for ad, _, desen, flatpak in OYUN_SURECLERI:
        pidler = _pgrep(desen)
        if pidler:
            acik.append((ad, desen, flatpak, pidler))
    wine = _wine_oyunlari()
    if wine:
        acik.append(("Windows oyununu", None, None, wine))
    return acik


def oyun_bul(soz):
    """'playstation 3 emülatörü' -> OYUN_SURECLERI kaydı (söyleniş benzerliğiyle)."""
    from komutlar import benzer, harfsiz
    s = harfsiz(soz)
    for yazi, rakam in (("altmis ?dord", "64"), ("uc", "3"), ("iki", "2"), ("bir", "1")):
        s = re.sub(rf"\b{yazi}(?:e|ye|te|ten|tan|den|dan|u|unu|un|ncu|nci|yi|nin)?\b", rakam, s)
    bitisik = s.replace(" ", "")
    # önce rakamlı adlar: "playstaton 3" -> PlayStation 3 (rakam aynı, ad benzer)
    for kayit in OYUN_SURECLERI:
        for ad in kayit[1]:
            a = harfsiz(ad)
            m = re.fullmatch(r"(\D+?) ?(\d+)", a)
            if m and len(m.group(1)) >= 5 and re.search(rf"(^|\D){m.group(2)}(\D|$)", s) and \
                    any(benzer(w, m.group(1), 0.72) for w in s.split()):
                return kayit
    for kayit in OYUN_SURECLERI:
        for ad in kayit[1]:
            a = harfsiz(ad)
            if re.search(rf"\b{re.escape(a)}", s) or \
                    ((re.search(r"\d", a) or len(a) >= 7) and a.replace(" ", "") in bitisik) or (" " not in a and len(a) >= 5 and
                                                       any(benzer(w, a, 0.82) for w in s.split())):
                return kayit
    return None


def surecleri_kapat(pidler=(), desen=None, flatpak=None):
    """Önce nazikçe (TERM), 5 saniye sonra hâlâ açıksa zorla kapatır (ES-DE'deki Insert tuşu gibi)."""
    import signal
    import threading

    def hepsi():
        p = set(pidler)
        if desen:
            p |= set(_pgrep(desen))
        return p

    for pid in hepsi():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if flatpak:
        subprocess.run(["flatpak", "kill", flatpak], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def zorla():
        for _ in range(5):
            time.sleep(1)
            kalan = [pid for pid in hepsi() if Path(f"/proc/{pid}").exists()]
            if not kalan:
                return
        for pid in kalan:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    threading.Thread(target=zorla, daemon=True).start()


def oyunlari_kapat(acik):
    for _, desen, flatpak, pidler in acik:
        surecleri_kapat(pidler, desen, flatpak)


def esde_acik():
    return bool(_pgrep(ESDE_DESENI))


def esde_kapat():
    surecleri_kapat(desen=ESDE_DESENI)


def uygulama_deseni(uygulama):
    """Uygulama çalışıyorsa süreçlerini bulan (desen, flatpak) ikilisi; çalışmıyorsa None."""
    kimlik = (uygulama.get_id() or "").removesuffix(".desktop")
    komut = uygulama.get_commandline() or ""
    if "flatpak" in komut:
        m = re.search(r"\s([A-Za-z][\w-]*\.[\w.-]+\.[\w-]+)(?=\s|$)", komut)
        fid = m.group(1) if m else kimlik
        calisan = subprocess.run(["flatpak", "ps", "--columns=application"], capture_output=True,
                                 text=True).stdout.split()
        return (None, fid) if fid in calisan else None
    parcalar = [p.strip('"') for p in komut.split() if not p.startswith("%") and "=" not in p]
    parcalar = [p for p in parcalar if p not in ("env", "java", "-jar", "python3", "python", "-I", "bash", "sh")]
    if not parcalar:
        return None
    yol = parcalar[0]
    if yol.startswith("/usr/bin/") and Path(yol).is_symlink():      # google-chrome -> /opt/google/chrome/...
        yol = str(Path(yol).resolve())
    for desen in (re.escape(yol), re.escape(str(Path(yol).parent)) + "/" if "/opt/" in yol else None,
                  "(^|/)" + re.escape(yol.rsplit("/", 1)[-1]) + "( |$)"):
        if desen and _pgrep(desen):
            return (desen, None)
    return None


def uygulama_kapat(uygulama):
    """Kurulu bir uygulamayı kapatır: önce pencerelerini nazikçe (eklenti varsa), sonra süreçlerini."""
    kimlik = (uygulama.get_id() or "").removesuffix(".desktop")
    try:
        if _pencere_cagir("Kapat", "(s)", (kimlik,)):
            return True
    except EklentiYok:
        pass
    bulunan = uygulama_deseni(uygulama)
    if not bulunan:
        return False
    surecleri_kapat(desen=bulunan[0], flatpak=bulunan[1])
    return True


# ---------------------------------------------------------------- küçük sistem bilgileri ve eğlence

def _gb(bayt):
    gb = bayt / 1024 ** 3
    return f"{gb:.0f}" if gb >= 10 else f"{gb:.1f}".replace(".", ",")


def disk_durumu():
    import shutil
    d = shutil.disk_usage(os.path.expanduser("~"))
    return (f"Diskte {_gb(d.free)} gigabayt boş yer var. "
            f"Toplam {_gb(d.total)} gigabaytın yüzde {round(100 * d.used / d.total)} kadarı dolu.")


def bellek_durumu():
    bilgi = {}
    with open("/proc/meminfo") as f:
        for satir in f:
            ad, deger = satir.split(":", 1)
            bilgi[ad] = int(deger.split()[0]) * 1024
    toplam, bos = bilgi["MemTotal"], bilgi.get("MemAvailable", bilgi["MemFree"])
    return (f"Bilgisayarın {_gb(toplam)} gigabayt belleği var, şu an {_gb(bos)} gigabaytı boşta. "
            f"Yüzde {round(100 * (toplam - bos) / toplam)} kadarı kullanılıyor.")


def acik_kalma_suresi():
    with open("/proc/uptime") as f:
        saniye = int(float(f.read().split()[0]))
    gun, saniye = divmod(saniye, 86400)
    saat, saniye = divmod(saniye, 3600)
    dakika = saniye // 60
    parca = [f"{gun} gün"] * bool(gun) + [f"{saat} saat"] * bool(saat) + [f"{dakika} dakika"] * bool(dakika)
    if not parca:
        return "Bilgisayar az önce açıldı."
    ek = {"gün": "dür", "saat": "tir", "dakika": "dır"}[parca[-1].split()[-1]]
    return "Bilgisayar " + " ".join(parca) + ek + " açık."


def internet_var_mi():
    import socket
    for adres in (("1.1.1.1", 53), ("8.8.8.8", 53)):
        try:
            socket.create_connection(adres, timeout=2).close()
            return True
        except OSError:
            continue
    return False


def cop_kutusu_ac():
    subprocess.Popen(["gio", "open", "trash:///"])


def oturumu_kapat():
    subprocess.Popen(["gnome-session-quit", "--logout", "--no-prompt"])


FIKRALAR = [
    "Nasreddin Hoca bir gün eşeğine ters binmiş. Neden böyle bindin diye sormuşlar. "
    "Ben düz binsem siz arkamda kalırsınız, ayıp olur; siz önden gitseniz ben arkada kalırım, o da olmaz. "
    "En iyisi böyle, yüz yüze gidelim demiş.",
    "Hoca'ya sormuşlar: Hocam, dünyanın ortası neresi? Hoca eşeğinin ayağının bastığı yeri göstermiş: "
    "İşte tam burası. İnanmazsanız ölçün demiş.",
    "Hoca bir düğüne eski elbisesiyle gitmiş, kimse yüzüne bakmamış. Eve dönüp kürkünü giymiş, gelmiş. "
    "Bu sefer baş köşeye oturtmuşlar. Yemek gelince kürkün yenini çorbaya batırmış: "
    "Ye kürküm ye. Madem itibar sana, yemek de senin hakkın demiş.",
    "Hoca göle maya çalıyormuş. Ne yapıyorsun Hoca diye sormuşlar. Göle maya çalıyorum demiş. "
    "Hiç göl maya tutar mı? Ya tutarsa demiş Hoca.",
    "Temel bilgisayar almış. Bir hafta sonra satıcıya gelmiş: Bunun klavyesi bozuk. "
    "Neden? Harfler karışık dizilmiş, alfabeyi bulana kadar akşam oluyor demiş.",
]


# ---------------------------------------------------------------- dikte, seçili yazıyı okuma

def yaz(metin):
    """Söyleneni önümdeki pencereye yazar (eklenti sanal klavyeyle basar)."""
    return _pencere_cagir("Yaz", "(s)", (metin,))


def secili_yazi():
    """Önümdeki pencerede seçili yazı ('' ise seçili bir şey yok)."""
    return _pencere_cagir("Secili")


def pano_yazisi():
    return _pencere_cagir("Pano")


def okunacak(metin, sinir=8000):
    """Uzun yazıyı sesli okunabilir boya indirir (cümle sınırından keser)."""
    metin = re.sub(r"\s+", " ", metin or "").strip()
    if len(metin) <= sinir:
        return metin
    kes = metin[:sinir]
    nokta = max(kes.rfind(". "), kes.rfind("! "), kes.rfind("? "))
    return (kes[:nokta + 1] if nokta > sinir // 2 else kes) + " Devamı uzun, burada bırakıyorum."


# ---------------------------------------------------------------- birim çevirme

# (söyleyiş kökleri, birim türü, temel birime çarpan, okunuşu)
BIRIMLER = [
    (("kilometre", "km"), "uzunluk", 1000, "kilometre"), (("metre",), "uzunluk", 1, "metre"),
    (("santim", "santimetre", "cm"), "uzunluk", 0.01, "santimetre"),
    (("milimetre", "mm"), "uzunluk", 0.001, "milimetre"), (("mil",), "uzunluk", 1609.344, "mil"),
    (("inç", "inch", "inc", "parmak"), "uzunluk", 0.0254, "inç"), (("ayak", "feet", "fit", "fut"), "uzunluk", 0.3048, "ayak"),
    (("yarda", "yard"), "uzunluk", 0.9144, "yarda"), (("deniz mili",), "uzunluk", 1852, "deniz mili"),
    (("ton",), "kütle", 1000, "ton"), (("kilogram", "kilo", "kg"), "kütle", 1, "kilogram"),
    (("gram",), "kütle", 0.001, "gram"), (("pound", "libre", "paund"), "kütle", 0.45359237, "libre"),
    (("ons",), "kütle", 0.028349523, "ons"),
    (("litre",), "hacim", 1, "litre"), (("mililitre", "ml"), "hacim", 0.001, "mililitre"),
    (("galon",), "hacim", 3.785411784, "galon"), (("bardak", "su bardağı"), "hacim", 0.2, "su bardağı"),
    (("metrekare",), "alan", 1, "metrekare"), (("dönüm",), "alan", 1000, "dönüm"),
    (("hektar",), "alan", 10000, "hektar"), (("dekar",), "alan", 1000, "dekar"),
    (("kilometre saat", "km saat"), "hız", 1, "kilometre/saat"), (("mil saat",), "hız", 1.609344, "mil/saat"),
    (("santigrat", "selsiyus", "celsius", "derece"), "sıcaklık", None, "derece"),
    (("fahrenhayt", "fahrenheit", "fahrenayt", "farenhayt"), "sıcaklık", None, "Fahrenhayt"),
    (("kelvin",), "sıcaklık", None, "Kelvin"),
]


def _birim_bul(kelimeler):
    """Kelime dizisinde geçen birimleri sırasıyla bulur: [(konum, kayıt)]."""
    bulunan, i = [], 0
    while i < len(kelimeler):
        for uzunluk in (2, 1):
            parca = " ".join(kelimeler[i:i + uzunluk])
            uyan = [(len(s), b) for b in BIRIMLER for s in b[0] if len(s.split()) == uzunluk and
                    (parca == s or (parca.startswith(s) and len(parca) - len(s) <= 4 and
                                    s not in ("mil", "ton", "ons", "fit")))]
            kayit = max(uyan, key=lambda x: x[0])[1] if uyan else None
            if kayit and not (kayit[0][0] == "mil" and parca not in ("mil", "mile", "mili", "milde", "milin")):
                bulunan.append((i, kayit))
                i += uzunluk
                break
        else:
            i += 1
    return bulunan


def birim_cevir(kelimeler):
    """'5 kilometre kaç mil', '100 fahrenhayt kaç derece' -> cevap metni ya da None."""
    birimler = _birim_bul(kelimeler)
    if len(birimler) < 2:
        return None
    (i1, b1), (_, b2) = birimler[0], birimler[1]
    if b1[1] != b2[1] or b1 is b2:
        return None
    sayilar = [x for x in sayilari_oku(kelimeler[:i1]) if not isinstance(x, str)]
    miktar = sayilar[-1] if sayilar else (0.5 if "yarım" in kelimeler[:i1] else 1)
    if b1[1] == "sıcaklık":
        c = {"derece": lambda x: x, "Fahrenhayt": lambda x: (x - 32) * 5 / 9,
             "Kelvin": lambda x: x - 273.15}[b1[3]](miktar)
        sonuc = {"derece": lambda x: x, "Fahrenhayt": lambda x: x * 9 / 5 + 32,
                 "Kelvin": lambda x: x + 273.15}[b2[3]](c)
    else:
        sonuc = miktar * b1[2] / b2[2]
    basamak = 2 if abs(sonuc) >= 1 else 4
    return f"{_ondalik(miktar)} {b1[3]}, yaklaşık {_ondalik(round(sonuc, basamak), basamak)} {b2[3]}."


# ---------------------------------------------------------------- sözlük ve haberler (internet)

def tdk_anlam(kelime):
    """TDK Güncel Türkçe Sözlük'ten ilk iki anlam. Bulunamazsa None; bağlantı yoksa OSError."""
    adres = "https://sozluk.gov.tr/gts?ara=" + urllib.parse.quote(kelime)
    istek = urllib.request.Request(adres, headers={"User-Agent": "Mozilla/5.0 " + KIMLIK})
    with urllib.request.urlopen(istek, timeout=8) as y:
        veri = json.load(y)
    if not isinstance(veri, list) or not veri:
        return None
    anlamlar = [re.sub(r"^►\s*", "", a["anlam"]).strip() for a in veri[0].get("anlamlarListe", [])][:2]
    if not anlamlar:
        return None
    return f"{veri[0]['madde']}: " + "; ".join(f"{i + 1}. {a.rstrip('.')}" for i, a in enumerate(anlamlar)) + "." \
        if len(anlamlar) > 1 else f"{veri[0]['madde']}: {anlamlar[0].rstrip('.')}."


def haber_basliklari(adet=5):
    """TRT Haber manşetleri. Bağlantı yoksa OSError."""
    import html
    istek = urllib.request.Request("https://www.trthaber.com/manset_articles.rss",
                                   headers={"User-Agent": "Mozilla/5.0 " + KIMLIK})
    with urllib.request.urlopen(istek, timeout=8) as y:
        xml = y.read().decode("utf-8", "replace")
    basliklar = [html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", b)).strip()
                 for b in re.findall(r"<item>.*?<title>(.*?)</title>", xml, re.S)]
    return [b for b in basliklar if b][:adet]


# ---------------------------------------------------------------- alışveriş listesi

def liste_dosyasi():
    return Path(_kullanici_klasoru("DOCUMENTS")) / "Esselam Alışveriş Listesi.txt"


def liste_oku():
    try:
        return [s.strip() for s in liste_dosyasi().read_text(encoding="utf-8").splitlines() if s.strip()]
    except OSError:
        return []


def liste_yaz(ogeler):
    yol = liste_dosyasi()
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("".join(f"{o}\n" for o in ogeler), encoding="utf-8")


def liste_ekle(ogeler):
    eski = liste_oku()
    liste_yaz(eski + [o for o in ogeler if o not in eski])


def liste_cikar(oge):
    liste_yaz([o for o in liste_oku() if o != oge])


# ---------------------------------------------------------------- dosya bulma

def dosya_bul(ad, sinir_sn=2.0):
    """Kullanıcı klasörlerinde adında 'ad' geçen dosyayı arar; en yakın eşleşme, sonra en yeni.
    Dönüş: Path ya da None."""
    def sade(x):          # "Enerji_Görünümü" ile "enerji gorunumu" eşleşsin
        x = x.replace("I", "ı").replace("İ", "i").lower().translate(str.maketrans("çğıöşüâî_-.", "cgiosuai   "))
        return re.sub(r"\s+", " ", x)
    hedef = re.sub(r"[^\w ]", " ", sade(ad)).split()
    if not hedef:
        return None
    kokler = [Path(_kullanici_klasoru(t)) for t in ("DESKTOP", "DOCUMENTS", "DOWNLOAD", "PICTURES", "MUSIC",
                                                       "VIDEOS")]
    baslangic, adaylar = time.time(), []
    for kok in dict.fromkeys(kokler):
        if not kok.is_dir() or kok == Path.home():
            continue
        for klasor, alt, dosyalar in os.walk(kok):
            alt[:] = [a for a in alt if not a.startswith(".")]
            if klasor.count(os.sep) - str(kok).count(os.sep) >= 4:
                alt[:] = []
            for d in dosyalar + alt:
                isim = sade(d)
                if all(h in isim for h in hedef):
                    yol = Path(klasor) / d
                    try:
                        adaylar.append((sade(Path(d).stem).strip() == " ".join(hedef), yol.stat().st_mtime, yol))
                    except OSError:
                        pass
            if time.time() - baslangic > sinir_sn:
                break
    if not adaylar:
        return None
    return max(adaylar)[2]


def dosya_ac(yol):
    from gi.repository import Gio
    Gio.AppInfo.launch_default_for_uri(Path(yol).as_uri(), None)


# ---------------------------------------------------------------- ses düzeyi

def ses_duzeyi_ayarla(yuzde):
    hedef = "@DEFAULT_AUDIO_SINK@"
    subprocess.run(["wpctl", "set-volume", "-l", "1.0", hedef, f"{max(0, min(100, yuzde)) / 100:.2f}"])
    subprocess.run(["wpctl", "set-mute", hedef, "0"])


# ---------------------------------------------------------------- kronometre

KRONOMETRE = {"baslangic": None, "biriken": 0.0}


def kronometre_gecen():
    k = KRONOMETRE
    return k["biriken"] + (time.time() - k["baslangic"] if k["baslangic"] else 0.0)


def kronometre_baslat():
    KRONOMETRE.update(baslangic=time.time(), biriken=0.0)


def kronometre_durdur():
    KRONOMETRE.update(biriken=kronometre_gecen(), baslangic=None)


def sure_metni(saniye):
    saniye = int(round(saniye))
    s, saniye = divmod(saniye, 3600)
    d, saniye = divmod(saniye, 60)
    parca = [f"{s} saat"] * bool(s) + [f"{d} dakika"] * bool(d) + [f"{saniye} saniye"] * bool(saniye or not (s or d))
    return " ".join(parca)


# ---------------------------------------------------------------- kıble ve ay

KABE = (21.4225, 39.8262)
YONLER = ["kuzey", "kuzeydoğu", "doğu", "güneydoğu", "güney", "güneybatı", "batı", "kuzeybatı"]


def kible_acisi(enlem, boylam):
    """Kuzeyden saat yönünde Kâbe'nin açısı (derece)."""
    f1, f2 = math.radians(enlem), math.radians(KABE[0])
    dl = math.radians(KABE[1] - boylam)
    x = math.sin(dl) * math.cos(f2)
    y = math.cos(f1) * math.sin(f2) - math.sin(f1) * math.cos(f2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def kible_soyle(sehir, enlem, boylam):
    aci = kible_acisi(enlem, boylam)
    yon = YONLER[int((aci + 22.5) // 45) % 8]
    return (f"{sehir} için kıble, kuzeyden saat yönünde yaklaşık {round(aci)} derece, yani {yon} yönünde."
            if sehir else f"Kıble, kuzeyden saat yönünde yaklaşık {round(aci)} derece, yani {yon} yönünde.")


def ay_evresi(gun=None):
    """Ayın evresi (yaklaşık, internetsiz): (ad, aydınlık yüzdesi)."""
    gun = gun or dt.datetime.now(dt.timezone.utc)
    yeni_ay = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)
    yas = ((gun - yeni_ay).total_seconds() / 86400) % 29.530588853
    isik = round((1 - math.cos(2 * math.pi * yas / 29.530588853)) / 2 * 100)
    adlar = [(1.0, "yeni ay"), (6.4, "hilal"), (8.4, "ilk dördün"), (13.8, "şişkin ay"), (15.8, "dolunay"),
             (21.1, "küçülen şişkin ay"), (23.1, "son dördün"), (28.5, "küçülen hilal"), (30, "yeni ay")]
    return next(ad for sinir, ad in adlar if yas < sinir), isik


# ---------------------------------------------------------------- müzik, duvar kâğıdı

SES_UZANTI = (".mp3", ".ogg", ".oga", ".flac", ".wav", ".m4a", ".opus", ".wma")
RESIM_UZANTI = (".jpg", ".jpeg", ".png", ".webp")


def _dosyalar(tur, uzantilar, sinir=3000):
    kok = Path(_kullanici_klasoru(tur))
    if kok == Path.home() or not kok.is_dir():
        return []
    bulunan = []
    for klasor, alt, dosyalar in os.walk(kok):
        alt[:] = [a for a in alt if not a.startswith(".")]
        bulunan += [Path(klasor) / d for d in dosyalar if d.lower().endswith(uzantilar)]
        if len(bulunan) > sinir:
            break
    return bulunan


def muzik_listesi(aranan=""):
    dosyalar = _dosyalar("MUSIC", SES_UZANTI)
    if aranan:
        a = aranan.lower()
        dosyalar = [d for d in dosyalar if a in str(d).lower()]
    return dosyalar


def muzik_cal(dosyalar):
    """Karışık bir çalma listesi yapıp varsayılan müzik çalarla açar."""
    liste = list(dosyalar)
    random.shuffle(liste)
    yol = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "esselam" / "calma-listesi.m3u"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("#EXTM3U\n" + "".join(f"{d}\n" for d in liste), encoding="utf-8")
    dosya_ac(yol)


def duvar_kagidi_degistir():
    resimler = _dosyalar("PICTURES", RESIM_UZANTI)
    if not resimler:
        return False
    uri = random.choice(resimler).as_uri()
    for anahtar in ("picture-uri", "picture-uri-dark"):
        subprocess.run(["gsettings", "set", "org.gnome.desktop.background", anahtar, uri])
    return True


# ---------------------------------------------------------------- erişilebilirlik ve rahatsız etme

def _gset(sema, anahtar, deger):
    subprocess.run(["gsettings", "set", sema, anahtar, deger])


def _gget(sema, anahtar):
    return subprocess.run(["gsettings", "get", sema, anahtar], capture_output=True, text=True).stdout.strip()


def yazi_boyutu(yon):
    """Bilgisayarın bütün yazılarını büyütür / küçültür / normale döndürür. Yeni ölçek döner."""
    try:
        simdi = float(_gget("org.gnome.desktop.interface", "text-scaling-factor") or 1)
    except ValueError:
        simdi = 1.0
    yeni = 1.0 if yon == "normal" else max(0.8, min(2.0, round(simdi + (0.25 if yon == "buyut" else -0.25), 2)))
    _gset("org.gnome.desktop.interface", "text-scaling-factor", str(yeni))
    return yeni


def buyutec(acik):
    _gset("org.gnome.desktop.a11y.applications", "screen-magnifier-enabled", "true" if acik else "false")


def ekran_okuyucu(acik):
    _gset("org.gnome.desktop.a11y.applications", "screen-reader-enabled", "true" if acik else "false")


def rahatsiz_etme(acik):
    _gset("org.gnome.desktop.notifications", "show-banners", "false" if acik else "true")


def bilgisayar_sicakligi():
    """En sıcak işlemci ısıl bölgesi (°C) ya da None."""
    en = None
    for bolge in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            tur = (bolge / "type").read_text().strip().lower()
            derece = int((bolge / "temp").read_text().strip()) / 1000
        except (OSError, ValueError):
            continue
        if 5 < derece < 120 and any(x in tur for x in ("pkg", "cpu", "x86", "acpitz", "soc", "core")):
            en = max(en or 0, derece)
    return en


# ---------------------------------------------------------------- bilmece ve yemek

BILMECELER = [
    ("Ağzı var dili yok, karnı var beli yok. Nedir?", "Çuval."),
    ("Kat kat ağaç, ağaçtan uzun, dalı yok ama yaprağı çok. Nedir?", "Kitap."),
    ("Bir küçük fıçıcık, içi dolu turşucuk. Nedir?", "Limon."),
    ("Ben giderim o gider, arkamdan tin tin eder. Nedir?", "Gölge."),
    ("Annesi kızıl, babası yeşil; içi dolu inci. Nedir?", "Nar."),
    ("Uzun uzun ağaçlar, dibinde ayran bardaklar. Nedir?", "Kavak ağacı."),
    ("Dişi var ağzı yok, saçı tarar başı yok. Nedir?", "Tarak."),
    ("Yer altında sakallı baba. Nedir?", "Pırasa."),
    ("Kanadı var kuş değil, boynuzu var koç değil. Nedir?", "Böcek."),
    ("Gündüz dolar, gece boşalır. Nedir?", "Ayakkabı."),
]

YEMEKLER = ["mercimek çorbası ve pilav", "kuru fasulye, pilav ve turşu", "karnıyarık", "zeytinyağlı taze fasulye",
            "tavuk sote ve bulgur pilavı", "ıspanaklı börek ve ayran", "etli nohut", "menemen", "imam bayıldı",
            "tarhana çorbası ve gözleme", "fırında patates ve köfte", "mantı", "yayla çorbası ve sigara böreği",
            "etli kabak dolması", "sebzeli bulgur pilavı ve cacık", "fırında balık ve roka salatası",
            "ezogelin çorbası ve lahmacun", "türlü", "hünkâr beğendi", "zeytinyağlı enginar"]


# ---------------------------------------------------------------- film / video çalarken: sesini kısıp geri verme

_OYNATICI_ARACLAR = ("pw-play", "pw-cat", "paplay", "aplay", "speech-dispatcher", "sd_espeak-ng", "sd_generic")
_KISIK_DOSYASI = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "esselam" / "kisik.json"


def _akislar():
    try:
        cikti = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True,
                               timeout=3).stdout
        return json.loads(cikti or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _yuzde(akis):
    hacim = [v.get("value_percent", "100%") for v in akis.get("volume", {}).values()]
    try:
        return int(str(hacim[0]).rstrip("%")) if hacim else 100
    except ValueError:
        return 100


def _anahtar(ozellik):
    """Ses sunucusunun düzeyi hatırladığı anahtar: ses türü, yoksa uygulama adı (WirePlumber'ın sırası)."""
    for k in ("media.role", "application.id", "application.name", "media.name", "node.name"):
        if ozellik.get(k):
            return f"{k}:{ozellik[k]}"
    return ""


def _kendi_sesim_mi(ozellik):
    """Esselam'ın (ya da bir sistem konuşma/zil aracının) sesi mi? Bunlar asla kısılmaz."""
    from ayarlar import KENDI_AD
    if ozellik.get("application.name") in (KENDI_AD, "pw-play", "paplay", "aplay") or \
            ozellik.get("node.name") in ("pw-play", "paplay") or \
            ozellik.get("application.process.binary", "") in _OYNATICI_ARACLAR or \
            str(ozellik.get("media.role", "")).lower() in ("assistant", "notification", "event", "accessibility") or \
            ozellik.get("state.restore-props") == "false":
        return True
    benim = os.getpid()
    try:
        pid = int(ozellik.get("application.process.id", 0))
    except ValueError:
        pid = 0
    if pid == benim:
        return True
    try:
        ebeveyn = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1]) if pid else 0
    except (OSError, ValueError, IndexError):
        ebeveyn = 0
    return ebeveyn == benim


def oynayan_akislar():
    """Şu an ses çalan (duraklatılmamış, sessize alınmamış) uygulama akışları — Esselam'ın kendi sesi hariç.
    [(numara, uygulama adı, ses yüzdesi)]"""
    sonuc = []
    for a in _akislar():
        ozellik = a.get("properties", {})
        if a.get("corked") or a.get("mute") or _kendi_sesim_mi(ozellik):
            continue
        sonuc.append((a["index"], ozellik.get("application.name", ""), _yuzde(a)))
    return sonuc


def medya_caliyor():
    return bool(oynayan_akislar())


def _kisik_oku():
    try:
        return json.loads(_KISIK_DOSYASI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _kisik_yaz(liste):
    try:
        _KISIK_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        _KISIK_DOSYASI.write_text(json.dumps(liste, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def sesleri_kis(oran=0.25):
    """Çalan film/müzik akışlarının sesini kısar. Geri vermek için {numara: eski yüzde} döner.
    Kısılanlar bir dosyaya da yazılır: Esselam geri veremeden kapanırsa sonra onarılabilsin."""
    eski, kayit = {}, _kisik_oku()
    for a in _akislar():
        ozellik = a.get("properties", {})
        if a.get("corked") or a.get("mute") or _kendi_sesim_mi(ozellik):
            continue
        numara, yuzde = a["index"], _yuzde(a)
        yeni = max(3, int(yuzde * oran))
        if subprocess.run(["pactl", "set-sink-input-volume", str(numara), f"{yeni}%"],
                          capture_output=True, timeout=3).returncode == 0:
            eski[numara] = yuzde
            kayit = [k for k in kayit if k.get("numara") != numara]
            kayit.append({"numara": numara, "anahtar": _anahtar(ozellik), "yuzde": yuzde, "kisik": yeni,
                          "zaman": time.time()})
    if eski:
        _kisik_yaz(kayit)
    return eski


def sesleri_geri_ver(eski):
    """Kısılan akışları eski düzeyine getirir. O arada kapanan akış dosyada kalır; kisik_onar() sonra düzeltir."""
    if not eski:
        return
    kayit = _kisik_oku()
    for numara, yuzde in eski.items():
        tamam = subprocess.run(["pactl", "set-sink-input-volume", str(numara), f"{yuzde}%"],
                               capture_output=True, timeout=3).returncode == 0
        if tamam:
            kayit = [k for k in kayit if k.get("numara") != numara]
    _kisik_yaz(kayit)


def kisik_onar():
    """Esselam'ın kısıp geri veremediği sesleri onarır: o uygulama yeniden ses çaldığında akışı hâlâ
    kısık düzeydeyse eski düzeyine getirir (ses sunucusu kısık düzeyi hatırlamış olabilir)."""
    kayit = _kisik_oku()
    if not kayit:
        return 0
    akislar = _akislar()
    canli = {a["index"] for a in akislar}
    onarilan, kalan = 0, []
    for k in kayit:
        if k.get("numara") in canli:          # akış hâlâ açık: geri verme işi sürüyor olabilir
            kalan.append(k)
            continue
        hedef = next((a for a in akislar if _anahtar(a.get("properties", {})) == k.get("anahtar") and
                      abs(_yuzde(a) - k.get("kisik", -99)) <= 1), None)
        if hedef:
            subprocess.run(["pactl", "set-sink-input-volume", str(hedef["index"]), f"{k['yuzde']}%"],
                           capture_output=True, timeout=3)
            onarilan += 1
        elif time.time() - k.get("zaman", 0) < 30 * 86400:
            kalan.append(k)                   # uygulama yeniden çalınca onarılacak
    _kisik_yaz(kalan)
    return onarilan


# ================================================================ YouTube arama sonuçları

_YT_ONBELLEK = {}


def youtube_sonuclari(sorgu, zaman_asimi=8):
    """YouTube'da 'sorgu' aranınca çıkan videolar: [(video_kimliği, başlık)], en üstteki önce.
    Hesap ya da anahtar gerekmez; YouTube'un herkese açık arama sayfası okunur. Bağlanamazsa []."""
    anahtar = sorgu.strip().lower()
    kayit = _YT_ONBELLEK.get(anahtar)
    if kayit and time.time() - kayit[0] < 600:
        return kayit[1]
    adres = ("https://www.youtube.com/results?search_query=" + urllib.parse.quote(sorgu) +
             "&sp=EgIQAQ%253D%253D&hl=tr&gl=TR")                    # yalnızca videolar
    istek = urllib.request.Request(adres, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "Accept-Language": "tr-TR,tr;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    sayfa = ""
    for _deneme in range(3):     # takılırsa ya da YouTube arada bir başka sayfa düzeni gönderirse yeniden dene
        try:
            with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
                sayfa = yanit.read().decode("utf-8", "replace")
        except Exception:
            continue
        if '"videoRenderer"' in sayfa:
            break
    if not sayfa:
        return []
    sonuc = []
    veri = re.search(r"var ytInitialData = (\{.*?\});</script>", sayfa)
    if veri:
        try:
            yigin = [json.loads(veri.group(1))]
            while yigin and len(sonuc) < 20:
                o = yigin.pop()
                if isinstance(o, dict):
                    v = o.get("videoRenderer")
                    if isinstance(v, dict) and v.get("videoId"):
                        baslik = "".join(r.get("text", "") for r in v.get("title", {}).get("runs", []))
                        sonuc.append((v["videoId"], baslik.strip()))
                        continue
                    yigin.extend(reversed(list(o.values())))
                elif isinstance(o, list):
                    yigin.extend(reversed(o))
        except ValueError:
            sonuc = []
    if not sonuc:                                   # sayfa yapısı değişirse kaba yol
        for r in re.finditer(r'"videoRenderer":\{"videoId":"([\w-]{11})"(.{0,3000}?)"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
                             sayfa):
            if r.group(1) not in [v for v, _ in sonuc]:
                try:
                    baslik = json.loads('"' + r.group(3) + '"')
                except ValueError:
                    baslik = ""
                sonuc.append((r.group(1), baslik))
            if len(sonuc) >= 20:
                break
    if not sonuc:                                   # hiçbiri olmadı: başlıksız da olsa video kimlikleri
        for vid in re.findall(r'"videoId":"([\w-]{11})"', sayfa):
            if vid not in [v for v, _ in sonuc]:
                sonuc.append((vid, ""))
            if len(sonuc) >= 10:
                break
    if sonuc:
        _YT_ONBELLEK[anahtar] = (time.time(), sonuc)
    return sonuc


def baslik_sadelestir(baslik):
    """Video başlığını sesli okunacak hâle getirir: emoji, #etiket, 'Official Video' gibi ekler atılır."""
    t = re.sub(r"#\w+", " ", baslik or "")
    t = re.sub(r"[\(\[]\s*(?:official|resmi|offical|lyric|lyrics|hd|4k|klip|video|audio|music video)[^\)\]]*[\)\]]",
               " ", t, flags=re.I)
    t = "".join(ch if (ch.isalnum() or ch in " .,:;'!?&-–/") else " " for ch in t)
    parcalar = [p.strip(" -–:") for p in re.split(r"\s[|/–]\s|\s-\s(?=[A-ZÇĞİÖŞÜ0-9])|\s{3,}", t) if p.strip(" -–:")]
    t = " - ".join(parcalar[:2]) if parcalar else ""
    t = re.sub(r"\s+", " ", t).strip(" -–:.")
    return t[:90].rsplit(" ", 1)[0] if len(t) > 90 else t
