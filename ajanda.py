"""Esselam — ajanda (Pardus Takvim), alarm ve hatırlatıcı.

* Toplantı / randevular Pardus'un kendi takvimine (GNOME Takvim, Evolution veri sunucusu)
  yazılır ve oradan okunur. Bilgisayara Google hesabı eklenmişse (Ayarlar → Çevrimiçi Hesaplar)
  o takvime yazılır; böylece telefonla eşitlenir.
* Alarmlar sistemin zamanlayıcısına kurulur; Esselam kapalı olsa da çalar.
* Türkçe zaman ifadelerini anlar: "haftaya salı saat üçte", "yarın sabah yedide",
  "3 saat sonra", "ayın beşinde", "12 aralıkta akşam sekizde"...
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

# ================================================================ zaman ifadeleri

SAYI = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7,
        "sekiz": 8, "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50,
        "altmış": 60}
ONLAR = {"on", "yirmi", "otuz", "kırk", "elli"}
_EKLER = ("", "de", "da", "te", "ta", "e", "a", "ye", "ya", "i", "ı", "u", "ü", "yi", "yı",
          "yu", "yü", "inde", "ında", "unda", "ünde", "sinde", "sında", "nde", "nda", "den",
          "dan", "ten", "tan", "ne", "na", "ine", "ına", "una", "üne", "sine", "sına")
SAYI_EKLI = {}
for _s, _d in SAYI.items():
    for _k in {_s, _s.replace("dört", "dörd")}:
        for _e in _EKLER:
            SAYI_EKLI.setdefault(_k + _e, _d)
SIRA = {"birinci": 1, "ikinci": 2, "üçüncü": 3, "dördüncü": 4, "beşinci": 5, "altıncı": 6,
        "yedinci": 7, "sekizinci": 8, "dokuzuncu": 9, "onuncu": 10}

AYLAR = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()
GUNLER = "pazartesi salı çarşamba perşembe cuma cumartesi pazar".split()
AY_ADI = [a.capitalize() for a in AYLAR]
GUN_ADI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def _sayi(k):
    """'15te' -> 15, 'üçte' -> 3, 'dörde' -> 4; sayı değilse None."""
    r = re.match(r"^(\d{1,4})(?:[a-zçğıöşü]*)$", k)
    if r:
        return int(r.group(1))
    return SAYI_EKLI.get(k)


def sayi_oku(k, i):
    """k[i]'den başlayan sayıyı okur: ('on','dörtte') -> (14, 2). Okuyamazsa (None, 0)."""
    if i >= len(k):
        return None, 0
    ilk = _sayi(k[i])
    if ilk is None:
        return None, 0
    # "on dört", "yirmi beş" gibi iki kelimeli sayılar (ilk kelime eksiz olmalı)
    if k[i] in ONLAR and i + 1 < len(k):
        ikinci = _sayi(k[i + 1])
        if ikinci is not None and 0 < ikinci < 10 and not k[i + 1].isdigit():
            return ilk + ikinci, 2
    return ilk, 1


def _gun_adi(k):
    for g in ("pazartesi", "cumartesi", "çarşamba", "perşembe", "salı", "cuma", "pazar"):
        if k.startswith(g):
            return GUNLER.index(g)
    return None


def _ay_adi(k):
    for i, a in enumerate(AYLAR):
        if k.startswith(a) and len(k) - len(a) <= 4:
            return i + 1
    return None


class Zaman:
    """Bir cümledeki zaman ifadesinin çözümü."""

    def __init__(self):
        self.gun = None          # dt.date
        self.saat = None         # (saat, dakika)
        self.goreli = None       # dt.datetime ("3 saat sonra")
        self.dilim = None        # sabah / öğle / akşam / gece
        self.kullanilan = set()  # zaman bildiren kelimelerin sırası
        self.aralik = None       # sorgular için ("bu hafta" gibi): (başlangıç, bitiş) tarihleri

    def var(self):
        return bool(self.gun or self.saat or self.goreli or self.aralik)

    def ne_zaman(self, simdi=None, aksam_varsay=True):
        """Tam tarih-saat. Saat söylenmemişse (tarih, None) döner (tüm gün)."""
        simdi = simdi or dt.datetime.now()
        if self.goreli:
            return self.goreli, True
        gun = self.gun
        if not self.saat:
            return dt.datetime.combine(gun or simdi.date(), dt.time(9, 0)), False
        s, d = self.saat
        if self.dilim in ("öğle", "akşam") and s < 12:
            s += 12
        elif self.dilim == "gece" and 7 <= s < 12:
            s += 12
        elif self.dilim == "sabah" and s == 12:
            s = 0
        elif self.dilim is None and 1 <= s <= 6 and aksam_varsay:
            s += 12                      # "saat üçte toplantı" -> 15:00
        s %= 24
        if gun is None:
            aday = dt.datetime.combine(simdi.date(), dt.time(s, d))
            if aday <= simdi and self.dilim is None and s < 12 and not aksam_varsay:
                ogleden = aday + dt.timedelta(hours=12)   # alarm: 7'yi geçtiysek 19'u dene
                if ogleden > simdi:
                    return ogleden, True
            if aday <= simdi:
                aday += dt.timedelta(days=1)
            return aday, True
        return dt.datetime.combine(gun, dt.time(s, d)), True


def zaman_coz(k, simdi=None):
    """k: sadeleştirilmiş kelime listesi. Zaman ifadesini çözer."""
    simdi = simdi or dt.datetime.now()
    bugun = simdi.date()
    z = Zaman()
    haftaya = False
    gun_no = None                    # söylenen haftanın günü (0 = pazartesi)
    i = 0
    while i < len(k):
        w = k[i]
        sonraki = k[i + 1] if i + 1 < len(k) else ""
        n, adim = sayi_oku(k, i)
        if w == "yarım":
            n, adim = 0.5, 1
        # ---- göreli: "3 saat sonra", "bir buçuk saat sonra", "20 dakika içinde", "2 gün sonra"
        if n is not None:
            j = i + adim
            if j < len(k) and k[j].startswith("buçuk"):
                n, j = n + 0.5, j + 1
            lik = j < len(k) and k[j].startswith(("dakikalık", "saatlik"))   # "beş dakikalık zamanlayıcı"
            if lik or (j + 1 < len(k) and k[j + 1] in ("sonra", "içinde", "sonrasında", "sonraya")):
                birim = k[j]
                fark = None
                if birim.startswith("dakika"):
                    fark = dt.timedelta(minutes=n)
                elif birim.startswith("saat"):
                    fark = dt.timedelta(hours=n)
                elif birim.startswith("gün"):
                    z.gun = bugun + dt.timedelta(days=int(n))
                elif birim.startswith("hafta"):
                    z.gun = bugun + dt.timedelta(weeks=int(n))
                if fark is not None:
                    z.goreli = simdi + fark
                if fark is not None or birim.startswith(("gün", "hafta")):
                    son = j + 1 if lik else j + 2
                    z.kullanilan.update(range(i, son))
                    i = son
                    continue
        # ---- günler
        if w in ("bugün", "bugünkü", "bugüne", "bugünün"):
            z.gun = bugun
        elif w.startswith("yarın") and sonraki == "sonra":
            z.gun = bugun + dt.timedelta(days=2)
            z.kullanilan.add(i + 1)
        elif w.startswith("yarın"):
            z.gun = bugun + dt.timedelta(days=1)
        elif w in ("öbür", "öbürgün", "ertesi"):
            z.gun = bugun + dt.timedelta(days=2)
            if sonraki.startswith("gün"):
                z.kullanilan.add(i + 1)
        elif w in ("haftaya", "haftaki"):
            haftaya = True
        elif w in ("gelecek", "önümüzdeki") and sonraki.startswith("hafta"):
            haftaya = True
            z.kullanilan.add(i + 1)
        elif w == "bu" and sonraki.startswith("hafta"):
            z.aralik = (bugun, bugun + dt.timedelta(days=6 - bugun.weekday()))
            z.kullanilan.add(i + 1)
        elif w == "bu" and sonraki in ("ay", "ayki", "ayın", "ayki"):
            sonraki_ay = (bugun.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
            z.aralik = (bugun, sonraki_ay - dt.timedelta(days=1))
            z.kullanilan.add(i + 1)
        elif _gun_adi(w) is not None:
            gun_no = _gun_adi(w)
            fark = (gun_no - bugun.weekday()) % 7
            z.gun = bugun + dt.timedelta(days=fark or 7)
            if sonraki in ("günü", "gün", "akşamı", "sabahı", "öğleden"):
                z.dilim = {"akşamı": "akşam", "sabahı": "sabah", "öğleden": "öğle"}.get(sonraki, z.dilim)
                z.kullanilan.add(i + 1)
        elif w == "ayın" and sonraki:
            g, adim2 = sayi_oku(k, i + 1)
            if g is None and sonraki in SIRA:
                g, adim2 = SIRA[sonraki], 1
            if g and 1 <= g <= 31:
                try:
                    gun = bugun.replace(day=g)
                    if gun < bugun:
                        gun = (bugun.replace(day=28) + dt.timedelta(days=4)).replace(day=g)
                    z.gun = gun
                except ValueError:
                    pass
                z.kullanilan.update(range(i, i + 1 + adim2))
                i += 1 + adim2
                continue
        elif n is not None and 1 <= n <= 31 and i + adim < len(k) and _ay_adi(k[i + adim]):
            ay = _ay_adi(k[i + adim])
            try:
                gun = dt.date(bugun.year, ay, int(n))
                z.gun = gun if gun >= bugun else dt.date(bugun.year + 1, ay, int(n))
            except ValueError:
                pass
            z.kullanilan.update(range(i, i + adim + 1))
            i += adim + 1
            continue
        # ---- gün dilimi
        elif w.startswith("sabah"):
            z.dilim = "sabah"
        elif w == "öğleden":
            z.dilim = "öğle"
            if sonraki == "sonra":
                z.kullanilan.add(i + 1)
        elif w in ("öğlen", "öğle", "öğleyin"):
            z.dilim = "öğle"
            z.saat = z.saat or (12, 0)
        elif w.startswith("akşam"):
            z.dilim = "akşam"
        elif w.startswith("gece"):
            z.dilim = "gece"
        # ---- saat: "saat üçte", "saat on dört otuzda", "üç buçukta", "sabah yedide"
        elif w.startswith("saat") and sayi_oku(k, i + 1)[0] is not None:
            i = _saat_oku(k, i + 1, z, [i])
            continue
        elif n is not None and n <= 24 and (
                (k[i + adim - 1].endswith(("de", "da", "te", "ta")) and k[i + adim - 1] != "onda"
                 or k[i + adim - 1] == "onda" and (z.dilim or z.gun))
                or (i + adim < len(k) and k[i + adim].startswith(("buçuk", "çeyrek")))
                or (i + adim + 1 < len(k) and k[i + adim + 1] in ("geçe", "kala"))):
            i = _saat_oku(k, i, z, [])
            continue
        else:
            i += 1
            continue
        z.kullanilan.add(i)
        i += 1
    if haftaya:
        for j, w in enumerate(k):
            if w in ("haftaya", "haftaki"):
                z.kullanilan.add(j)
        pzt = bugun + dt.timedelta(days=7 - bugun.weekday())        # gelecek haftanın pazartesisi
        if gun_no is not None:
            z.gun = pzt + dt.timedelta(days=gun_no)
        elif z.gun is None:
            z.gun = bugun + dt.timedelta(days=7)
            z.aralik = (pzt, pzt + dt.timedelta(days=6))
    return z


def _saat_oku(k, i, z, ekle):
    s, adim = sayi_oku(k, i)
    kullan = list(ekle) + list(range(i, i + adim))
    d = 0
    j = i + adim
    if j < len(k) and k[j].startswith("buçuk"):
        d = 30
        kullan.append(j)
        j += 1
    elif j < len(k) and k[j] == "çeyrek" and j + 1 < len(k) and k[j + 1] in ("geçe", "kala"):
        d = 15 if k[j + 1] == "geçe" else -15
        kullan += [j, j + 1]
        j += 2
    else:
        dk, adim2 = sayi_oku(k, j)
        if dk is not None and 0 <= dk < 60 and not (j + adim2 < len(k) and
                                                     k[j + adim2].startswith(("dakika", "saat"))):
            if j + adim2 < len(k) and k[j + adim2] in ("geçe", "kala"):
                d = dk if k[j + adim2] == "geçe" else -dk
                kullan += list(range(j, j + adim2 + 1))
                j += adim2 + 1
            else:
                d = dk
                kullan += list(range(j, j + adim2))
                j += adim2
    if s is not None and 0 <= s <= 24:
        if d < 0:
            s, d = (s - 1) % 24, 60 + d
        z.saat = (s, d)
        z.kullanilan.update(kullan)
    return j


# ================================================================ söyleme biçimleri

def gun_soyle(gun, bugun=None):
    bugun = bugun or dt.date.today()
    fark = (gun - bugun).days
    if fark == 0:
        return "bugün"
    if fark == 1:
        return "yarın"
    return f"{gun.day} {AY_ADI[gun.month - 1]} {GUN_ADI[gun.weekday()]}"


def saat_soyle(an):
    return f"saat {an.hour}" if an.minute == 0 else f"saat {an.hour} {an.minute:02d}"


_SON_EK = {0: "da", 1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da"}
_ONLAR_EK = {1: "da", 2: "de", 3: "da", 4: "ta", 5: "de"}


def _bulunma(n):
    """Sayının okunuşuna göre -de/-da/-te/-ta eki: 9 -> da, 15 -> te, 20 -> de."""
    if n % 10:
        return _SON_EK[n % 10]
    return _ONLAR_EK.get((n // 10) % 10, "da") if n else "da"


def saat_de(an):
    """'saat 9'da', 'saat 15'te', 'saat 23 54'te'"""
    if an.minute == 0:
        return f"saat {an.hour}'{_bulunma(an.hour)}"
    return f"saat {an.hour} {an.minute:02d}'{_bulunma(an.minute)}"


def buyuk(metin):
    return (metin[:1].replace("i", "İ").upper() + metin[1:]) if metin else metin


def sure_soyle(fark):
    dk = round(fark.total_seconds() / 60)
    if dk < 60:
        return f"{dk} dakika"
    s, d = divmod(dk, 60)
    if d == 0:
        return f"{s} saat"
    if d == 30:
        return f"{s} buçuk saat"
    return f"{s} saat {d} dakika"


# ================================================================ takvim (Evolution veri sunucusu)

_FABRIKA = ("org.gnome.evolution.dataserver.Calendar8", "/org/gnome/evolution/dataserver/CalendarFactory",
            "org.gnome.evolution.dataserver.CalendarFactory")
_KAYNAKLAR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "evolution" / "sources"


def _ini(yol):
    bolumler, bolum = {}, "?"
    for satir in yol.read_text(encoding="utf-8", errors="replace").splitlines():
        if satir.startswith("[") and satir.endswith("]"):
            bolum = satir[1:-1]
            bolumler.setdefault(bolum, {})
        elif "=" in satir:
            a, d = satir.split("=", 1)
            bolumler.setdefault(bolum, {})[a.strip()] = d.strip()
    return bolumler


def takvimler():
    """Açık (etkin) takvim kaynakları: [(uid, ad, arka_uç), ...]"""
    sonuc = []
    if not _KAYNAKLAR.exists():
        return sonuc
    for dosya in sorted(_KAYNAKLAR.glob("*.source")):
        b = _ini(dosya)
        if "Calendar" not in b:
            continue
        kaynak = b.get("Data Source", {})
        if kaynak.get("Enabled", "true") == "false" or b["Calendar"].get("Selected", "true") == "false":
            continue
        ad = kaynak.get("DisplayName[tr]") or kaynak.get("DisplayName", dosya.stem)
        sonuc.append((dosya.stem, ad, b["Calendar"].get("BackendName", "")))
    return sonuc


def yazilacak_takvim(ayar=None):
    """Yeni kayıtların yazılacağı takvim: varsa Google hesabının ana takvimi, yoksa 'Kişisel'."""
    if ayar and ayar.get("takvim"):
        return ayar["takvim"]
    for uid, ad, arka in takvimler():
        if arka in ("google", "caldav") and "@" in ad:
            return uid
    return "system-calendar"


class _Takvim:
    def __init__(self, uid):
        from gi.repository import Gio, GLib
        self._GLib = GLib
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        yol, ad = self._cagir(_FABRIKA[0], _FABRIKA[1], _FABRIKA[2], "OpenCalendar",
                              GLib.Variant("(s)", (uid,)))
        self._hedef = (ad, yol)
        self.cagir("Open")

    def _cagir(self, ad, yol, arayuz, yontem, deger=None):
        return self._bus.call_sync(ad, yol, arayuz, yontem, deger, None, 0, 15000, None).unpack()

    def cagir(self, yontem, deger=None):
        return self._cagir(*self._hedef, "org.gnome.evolution.dataserver.Calendar", yontem, deger)

    def olaylar(self, bas, bit):
        f = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        sorgu = f'(occur-in-time-range? (make-time "{f(bas)}") (make-time "{f(bit)}"))'
        return self.cagir("GetObjectList", self._GLib.Variant("(s)", (sorgu,)))[0]

    def ekle(self, ics):
        return self.cagir("CreateObjects", self._GLib.Variant("(asu)", ([ics], 0)))[0]

    def sil(self, uid):
        self.cagir("RemoveObjects", self._GLib.Variant("(a(ss)su)", ([(uid, "")], "this", 0)))


def _ics_coz(ics):
    """VEVENT metninden özet, başlangıç, bitiş, tekrar bilgisini çıkarır."""
    satirlar = re.sub(r"\r?\n[ \t]", "", ics).splitlines()
    olay, icinde = {}, 0
    for s in satirlar:
        if s.startswith("BEGIN:"):
            icinde += 1
            continue
        if s.startswith("END:"):
            icinde -= 1
            continue
        if icinde != 1 or ":" not in s:
            continue
        ad_par, deger = s.split(":", 1)
        parca = ad_par.split(";")
        olay[parca[0].upper()] = (deger, {p.split("=")[0].upper(): p.split("=", 1)[1]
                                          for p in parca[1:] if "=" in p})
    return olay


def _ics_zaman(deger, parametre):
    """ICS zamanını yerel saate çevirir. (zaman, tüm_gün_mü)"""
    if parametre.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", deger):
        return dt.datetime.strptime(deger[:8], "%Y%m%d"), True
    an = dt.datetime.strptime(deger[:15], "%Y%m%dT%H%M%S")
    if deger.endswith("Z"):
        return an.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None), False
    tz = parametre.get("TZID", "").strip('"')
    if tz:
        try:
            from zoneinfo import ZoneInfo
            parcalar = tz.split("/")
            bolge = ZoneInfo("/".join(parcalar[-2:]) if len(parcalar) >= 2 else tz)
            return an.replace(tzinfo=bolge).astimezone().replace(tzinfo=None), False
        except Exception:
            pass
    return an, False


def _tekrar_bul(bas, rrule, aralik_bas):
    """Basit tekrarlayan olaylar (yıllık doğum günü, haftalık ders) için aralıktaki ilk tekrar."""
    kural = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    adim = {"DAILY": dt.timedelta(days=1), "WEEKLY": dt.timedelta(weeks=1)}.get(kural.get("FREQ"))
    aralik = int(kural.get("INTERVAL", 1))
    if kural.get("FREQ") == "YEARLY":
        for yil in (aralik_bas.year, aralik_bas.year + 1):
            try:
                aday = bas.replace(year=yil)
            except ValueError:
                continue
            if aday >= aralik_bas.replace(hour=0, minute=0):
                return aday
        return bas
    if kural.get("FREQ") == "MONTHLY":
        aday = bas
        while aday < aralik_bas.replace(hour=0, minute=0):
            ay = aday.month + aralik
            aday = aday.replace(year=aday.year + (ay - 1) // 12, month=(ay - 1) % 12 + 1)
        return aday
    if adim:
        aday = bas
        if aday < aralik_bas:
            kac = (aralik_bas - aday) // (adim * aralik)
            aday += adim * aralik * kac
            while aday.date() < aralik_bas.date():
                aday += adim * aralik
        return aday
    return bas


def olaylari_getir(bas, bit):
    """[(başlangıç, tüm_gün, özet, yer)] — bütün açık takvimlerden, zamana göre sıralı."""
    liste = []
    for uid, _ad, _arka in takvimler():
        try:
            nesneler = _Takvim(uid).olaylar(bas, bit)
        except Exception:
            continue
        for ics in nesneler:
            o = _ics_coz(ics)
            if "DTSTART" not in o:
                continue
            an, tum = _ics_zaman(*o["DTSTART"])
            if "RRULE" in o:
                an = _tekrar_bul(an, o["RRULE"][0], bas)
            if an > bit or (an < bas and not tum and an.date() < bas.date()):
                continue
            ozet = o.get("SUMMARY", ("(adsız)", {}))[0].replace("\\,", ",").replace("\\n", " ")
            yer = o.get("LOCATION", ("", {}))[0].replace("\\,", ",")
            liste.append((an, tum, ozet, yer))
    liste.sort(key=lambda x: (x[0].date(), not x[1], x[0]))
    return liste


def _ics_metin(s):
    return s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def olay_ekle(baslik, bas, saatli=True, sure_dk=60, ayar=None, hatirlat_dk=15):
    """Takvime olay ekler. (takvim_uid, olay_uid) döner."""
    utc = lambda t: t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    kimlik = f"esselam-{uuid.uuid4()}"
    satirlar = ["BEGIN:VEVENT", f"UID:{kimlik}", f"DTSTAMP:{utc(dt.datetime.now())}",
                f"SUMMARY:{_ics_metin(baslik)}"]
    if saatli:
        satirlar += [f"DTSTART:{utc(bas)}", f"DTEND:{utc(bas + dt.timedelta(minutes=sure_dk))}"]
    else:
        g = bas.date()
        satirlar += [f"DTSTART;VALUE=DATE:{g:%Y%m%d}",
                     f"DTEND;VALUE=DATE:{g + dt.timedelta(days=1):%Y%m%d}"]
    if saatli and hatirlat_dk:
        satirlar += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_metin(baslik)}",
                     f"TRIGGER:-PT{hatirlat_dk}M", "END:VALARM"]
    satirlar.append("END:VEVENT")
    takvim = yazilacak_takvim(ayar)
    try:
        uidler = _Takvim(takvim).ekle("\r\n".join(satirlar))
    except Exception:
        if takvim == "system-calendar":
            raise
        takvim = "system-calendar"          # Google takvimine yazılamadıysa kişisel takvime
        uidler = _Takvim(takvim).ekle("\r\n".join(satirlar))
    return takvim, (uidler[0] if uidler else kimlik)


def olay_sil(takvim, uid):
    _Takvim(takvim).sil(uid)


# ================================================================ alarmlar

_VERI = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "esselam"
ALARM_DOSYASI = _VERI / "alarmlar.json"


def _alarm_oku():
    try:
        liste = json.loads(ALARM_DOSYASI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    simdi = dt.datetime.now().timestamp()
    return [a for a in liste if a["zaman"] > simdi]


def _alarm_yaz(liste):
    _VERI.mkdir(parents=True, exist_ok=True)
    ALARM_DOSYASI.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")


def _calistirici():
    yol = Path.home() / ".local/bin/esselam"
    if yol.exists():
        return [str(yol)]
    import sys
    return [sys.executable, str(Path(__file__).resolve().parent / "esselam.py")]


def _zamanlayiciya_ver(alarm):
    an = dt.datetime.fromtimestamp(alarm["zaman"])
    subprocess.run(["systemd-run", "--user", f"--unit=esselam-alarm-{alarm['id']}",
                    f"--on-calendar={an:%Y-%m-%d %H:%M:%S}", "--timer-property=AccuracySec=1s",
                    *_calistirici(), "--alarm", alarm["mesaj"]],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def alarm_kur(an, mesaj=""):
    alarm = {"id": uuid.uuid4().hex[:10], "zaman": an.timestamp(), "mesaj": mesaj}
    _zamanlayiciya_ver(alarm)
    _alarm_yaz(_alarm_oku() + [alarm])
    return alarm


def alarmlar():
    return sorted(_alarm_oku(), key=lambda a: a["zaman"])


def alarmlari_iptal():
    liste = _alarm_oku()
    for a in liste:
        for tur in ("timer", "service"):
            subprocess.run(["systemctl", "--user", "stop", f"esselam-alarm-{a['id']}.{tur}"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _alarm_yaz([])
    return len(liste)


def alarmlari_yenile():
    """Bilgisayar yeniden başlayınca zamanlayıcılar silinir; Esselam açılınca yeniden kurar."""
    liste = _alarm_oku()
    for a in liste:
        etkin = subprocess.run(["systemctl", "--user", "is-active", "--quiet",
                                f"esselam-alarm-{a['id']}.timer"]).returncode == 0
        if not etkin:
            _zamanlayiciya_ver(a)
    _alarm_yaz(liste)


def alarm_cal(mesaj, ad="", konus=None):
    """Alarm zamanı gelince çalışır: bildirim gösterir, zil çalar, mesajı okur."""
    baslik = "Esselam ⏰ " + (f"Hatırlatma: {mesaj}" if mesaj else "Alarm")
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-u", "critical", "-i", "esselam", baslik,
                          f"{dt.datetime.now():%H:%M}"])
    zil = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"
    calar = next((c for c in ("pw-play", "paplay") if shutil.which(c)), None)
    for _ in range(3):
        if calar and os.path.exists(zil):
            subprocess.run([calar, zil], stderr=subprocess.DEVNULL)
    hitap = f"{ad}, " if ad else ""
    soz = f"{hitap}size {mesaj} hatırlatıyorum." if mesaj else f"{hitap}alarm zamanı geldi."
    if konus:
        konus(soz)
    for _ in range(2):
        if calar and os.path.exists(zil):
            subprocess.run([calar, zil], stderr=subprocess.DEVNULL)
