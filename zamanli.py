"""Esselam — tekrarlayan hatırlatmalar, zamanlı komutlar ve namaz vakti bildirimi.

Hepsi kullanıcının kendi systemd zamanlayıcılarıyla çalışır (yönetici yetkisi gerekmez); Esselam kapalı olsa,
bilgisayar yeniden başlasa da sürer:
  ~/.config/esselam/tekrarlar.json                 ne zaman, ne yapılacak
  ~/.config/systemd/user/esselam-tekrar-<no>.timer  zamanlayıcı (+ .service)
  ~/.config/systemd/user/esselam-namaz-plan.timer   her gece ve oturum açılınca o günün vakitlerini kurar
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import ayarlar

TEKRAR_DOSYASI = ayarlar.AYAR_DOSYASI.parent / "tekrarlar.json"
BIRIM_DIZINI = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user"

GUN_KODU = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
GUN_ADI = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
VAKIT_KODU = {"İmsak": "imsak", "Öğle": "ogle", "İkindi": "ikindi", "Akşam": "aksam", "Yatsı": "yatsi"}
VAKIT_SOYLE = {"İmsak": "sabah", "Öğle": "öğle", "İkindi": "ikindi", "Akşam": "akşam", "Yatsı": "yatsı"}
VARSAYILAN_VAKITLER = ["Öğle", "İkindi", "Akşam", "Yatsı"]


# ---------------------------------------------------------------- systemd yardımcıları

def _systemctl(*arg):
    return subprocess.run(["systemctl", "--user", *arg], capture_output=True, text=True)


def _calistirici():
    import ajanda
    return ajanda._calistirici()


def _exec(*arg):
    return " ".join(f'"{x}"' for x in [*_calistirici(), *arg])


def _birim_yaz(ad, aciklama, takvim, calistir, kalici=False, acilista=None):
    """esselam-<ad>.timer ve .service dosyalarını yazar, zamanlayıcıyı açar."""
    BIRIM_DIZINI.mkdir(parents=True, exist_ok=True)
    temiz = aciklama.replace("\n", " ")
    (BIRIM_DIZINI / f"esselam-{ad}.service").write_text(
        f"[Unit]\nDescription=Esselam: {temiz}\n\n[Service]\nType=oneshot\nExecStart={calistir}\n",
        encoding="utf-8")
    zaman = [f"OnCalendar={takvim}"] + ([f"OnStartupSec={acilista}"] if acilista else [])
    (BIRIM_DIZINI / f"esselam-{ad}.timer").write_text(
        f"[Unit]\nDescription=Esselam: {temiz}\n\n[Timer]\n" + "\n".join(zaman) +
        f"\nAccuracySec=1s\nPersistent={'true' if kalici else 'false'}\n\n[Install]\nWantedBy=timers.target\n",
        encoding="utf-8")
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", f"esselam-{ad}.timer")


def _birim_sil(ad):
    _systemctl("disable", "--now", f"esselam-{ad}.timer")
    for uzanti in ("timer", "service"):
        try:
            (BIRIM_DIZINI / f"esselam-{ad}.{uzanti}").unlink()
        except FileNotFoundError:
            pass
    _systemctl("daemon-reload")


def takvim_gecerli_mi(takvim):
    try:
        return subprocess.run(["systemd-analyze", "calendar", takvim], capture_output=True,
                              timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True


def sonraki_zaman(takvim):
    """Zamanlayıcının bir sonraki çalışacağı an (metin) ya da None."""
    try:
        cikti = subprocess.run(["systemd-analyze", "calendar", takvim], capture_output=True, text=True,
                               timeout=5, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    r = re.search(r"Next elapse: \w+ (\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d)", cikti)
    return dt.datetime(*map(int, r.groups())) if r else None


# ---------------------------------------------------------------- tekrarlayan hatırlatma ve komutlar

def tekrarlar():
    try:
        return json.loads(TEKRAR_DOSYASI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _tekrar_yaz(liste):
    TEKRAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    TEKRAR_DOSYASI.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")


def tekrar_ekle(tur, takvim, aciklama, mesaj="", komut=""):
    """tur: 'hatirlat' (mesajı söyler) ya da 'komut' (Esselam komutunu yapar)."""
    kayit = {"id": uuid.uuid4().hex[:8], "tur": tur, "takvim": takvim, "aciklama": aciklama,
             "mesaj": mesaj, "komut": komut}
    _birim_yaz(f"tekrar-{kayit['id']}", f"{aciklama} — {mesaj or komut}", takvim, _exec("--tekrar", kayit["id"]))
    _tekrar_yaz(tekrarlar() + [kayit])
    return kayit


def tekrar_sil(kimlik):
    _birim_sil(f"tekrar-{kimlik}")
    _tekrar_yaz([t for t in tekrarlar() if t["id"] != kimlik])


def tekrar_calistir(kimlik):
    """Zamanı gelen tekrarlayan işi yapar (systemd çağırır: esselam --tekrar <no>)."""
    kayit = next((t for t in tekrarlar() if t["id"] == kimlik), None)
    if not kayit:
        return
    ayar = ayarlar.yukle()
    if kayit["tur"] == "hatirlat":
        import ajanda
        ajanda.alarm_cal(kayit["mesaj"], ayar.get("ad", ""), _konusucu(ayar))
        return
    import komutlar
    komutlar.ESZAMANLI = True            # rutin adımları bitmeden süreç kapanmasın
    cevap = komutlar.anla_en_iyi([kayit["komut"]], ayar)
    soz = cevap.soz
    try:
        if cevap.eylem:
            sonuc = cevap.eylem()
            if isinstance(sonuc, str) and sonuc.strip():
                soz = sonuc
        if cevap.onay:                   # kullanıcının kendi zamanladığı iş: sormadan yap
            sonuc = cevap.onay()
            if isinstance(sonuc, komutlar.Cevap) and sonuc.eylem:
                sonuc.eylem()
    except Exception as hata:
        print("Zamanlı komut yapılamadı:", hata)
    konus = _konusucu(ayar)
    if soz and konus and not cevap.onay:
        konus(soz)


def _konusucu(ayar):
    """Esselam kapalıyken de konuşabilmek için (alarm gibi): metni okuyup bitince dönen işlev."""
    if not ayar.get("sesli_cevap", True) or not ayarlar.ses_hazir(ayar["ses"]):
        return None
    import threading

    from ses import Konusucu
    k = Konusucu(ayar["ses"])

    def konus(soz):
        bitti = threading.Event()
        k.konus(soz, bitti.set)
        bitti.wait(60)
    return konus


# ---------------------------------------------------------------- söylenen tekrarı çözme

SAYI = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
        "on beş": 15, "yirmi": 20, "otuz": 30, "kırk beş": 45, "yarım": 0.5}
VARSAYILAN_SAAT = {"sabah": (9, 0), "öğle": (12, 30), "ikindi": (16, 0), "akşam": (20, 0), "gece": (22, 30)}


def _sayi(metin):
    metin = metin.strip()
    if re.fullmatch(r"\d+", metin):
        return int(metin)
    return SAYI.get(metin)


def tekrar_coz(m):
    """'her gün saat 9da', 'hafta içi sabah 8de', 'her cuma', 'her 2 saatte bir', 'her ayın 1inde'
    -> {"takvim": systemd OnCalendar, "aciklama": okunuşu, "saatli": bool} ya da None."""
    import ajanda
    k = m.split()
    tekrar_var = re.search(r"\bher (?:gün|sabah|akşam|gece|öğle|ikindi|hafta|ayın|saat|\d|bir|iki|üç|dört|beş|altı|"
                           r"on|yirmi|otuz|kırk|yarım|pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar)|"
                           r"\bhergün\b|hafta içi|hafta sonu|\b(pazartesi|salı|çarşamba|perşembe|cuma|"
                           r"cumartesi|pazar)(leri|ları)\b|saat başı|\bgünde bir\b|\bsaatte bir\b|\bdakikada bir\b", m)
    if not tekrar_var:
        return None
    # aralıklı: "her 2 saatte bir", "yarım saatte bir", "her 20 dakikada bir", "her saat başı"
    r = re.search(r"(?:her )?(\d+|on beş|kırk beş|bir|iki|üç|dört|beş|altı|on|yirmi|otuz|yarım)? ?(saat|dakika)"
                  r"(?:te|ta|de|da) bir\b", m)
    if "saat başı" in m or (r and r.group(2) == "saat" and _sayi(r.group(1) or "bir") in (1, None)):
        return {"takvim": "*-*-* 08..22:00:00", "aciklama": "her saat başı (08.00–22.00 arası)", "saatli": False}
    if r:
        n = _sayi(r.group(1) or "bir")
        if r.group(2) == "saat" and n == 0.5:
            r, n = None, 30
            birim = "dakika"
        else:
            birim = r.group(2)
        if birim == "saat" and n and n >= 2:
            return {"takvim": f"*-*-* 08..22/{int(n)}:00:00", "aciklama": f"{int(n)} saatte bir (08.00–22.00 arası)",
                    "saatli": False}
        if birim == "dakika" and n and 5 <= n <= 60:
            return {"takvim": f"*-*-* 08..22:00/{int(n)}:00", "aciklama": f"{int(n)} dakikada bir (08.00–22.00 arası)",
                    "saatli": False}
    # günler
    gunler = []
    if "hafta içi" in m:
        gunler = [0, 1, 2, 3, 4]
    elif "hafta sonu" in m or "hafta sonları" in m:
        gunler = [5, 6]
    else:
        for w in k:
            for i in (5, 0, 1, 2, 3, 6, 4):     # önce "cumartesi", sonra "cuma"; "pazartesi" önce "pazar"
                ad = GUN_ADI[i]
                if w == ad or (w.startswith(ad) and w[len(ad):] in ("leri", "ları", "si", "sı", "ye", "ya",
                                                                     "günü", "günleri", "ı", "i", "ları")):
                    if i == 6 and w.startswith("pazartesi"):
                        continue
                    if i == 4 and w.startswith("cumartesi"):
                        continue
                    if i not in gunler:
                        gunler.append(i)
                    break
    ayin = re.search(r"her ayın ((?:\S+ ?){1,3})", m)
    # saat
    z = ajanda.zaman_coz(k)
    dilim = next((d for d in ("sabah", "öğle", "ikindi", "akşam", "gece") if re.search(rf"\b{d}\w*", m)), None)
    if z.saat:
        s, d = z.saat
        zd = getattr(z, "dilim", None) or dilim
        if zd in ("öğle", "akşam", "ikindi") and s < 12:
            s += 12
        elif zd == "gece" and 7 <= s < 12:
            s += 12
        elif zd is None and 1 <= s <= 6:
            s += 12
        s %= 24
        saat, saatli = (s, d), True
    else:
        saat, saatli = VARSAYILAN_SAAT.get(dilim, (9, 0)), False
    hhmm = f"{saat[0]:02d}:{saat[1]:02d}:00"
    okunus = f"{saat[0]:02d}.{saat[1]:02d}"
    if ayin:
        import yetenekler
        sayilar = [x for x in yetenekler.sayilari_oku(ayin.group(1).split()) if not isinstance(x, str)]
        g = sayilar[0] if sayilar else None
        if not g or not 1 <= g <= 28:
            return None
        return {"takvim": f"*-*-{int(g):02d} {hhmm}", "aciklama": f"her ayın {int(g)}. günü {okunus}", "saatli": saatli}
    if gunler:
        gunler.sort()
        if gunler == [0, 1, 2, 3, 4]:
            ad = "hafta içi her gün"
        elif gunler == [5, 6]:
            ad = "hafta sonları"
        else:
            ad = "her " + " ve ".join(GUN_ADI[g] for g in gunler)
        return {"takvim": f"{','.join(GUN_KODU[g] for g in gunler)} *-*-* {hhmm}", "aciklama": f"{ad} {okunus}",
                "saatli": saatli}
    return {"takvim": f"*-*-* {hhmm}", "aciklama": f"her gün {okunus}", "saatli": saatli}


ZAMAN_SOZ = set("""her hergün gün günü günleri günde sabah sabahları akşam akşamları gece geceleri öğle öğlen
öğleden ikindi hafta içi sonu sonları saat saatte başı dakika dakikada bir yarım ayın buçuk buçukta da de ta te
beni bana lütfen bize inde ında ünde unda nde nda ine ına üne una
iki üç dört beş altı yedi sekiz dokuz on yirmi otuz kırk elli altmış""".split())


def zaman_sozlerini_at(m):
    """Tekrar ve saat sözlerini atıp geriye ne yapılacağını bırakır: 'her gün 9da ilacımı hatırlat' -> 'ilacımı hatırlat'."""
    kalan = []
    for w in m.split():
        if w in ZAMAN_SOZ or re.fullmatch(r"\d+([:.]\d+)?\w{0,4}", w) or w in SAYI or \
                any(w.startswith(g) for g in GUN_ADI) or w.startswith(("ayın", "saat")) or \
                re.fullmatch(r"(bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|on bir|on iki)(de|da|te|ta|inde|ında|"
                             r"ünde|unda|nde|nda|ı|i|u|ü|e|a)", w):
            continue
        kalan.append(w)
    while kalan and kalan[0] in ("ve", "ile", "da", "de", "bir", "i", "ı", "u", "ü"):
        kalan.pop(0)
    return " ".join(kalan)


# ---------------------------------------------------------------- namaz vakti bildirimi

def namaz_ayari(ayar=None):
    ayar = ayar or ayarlar.yukle()
    v = dict(ayar.get("namaz_hatirlat") or {})
    v.setdefault("acik", False)
    v.setdefault("vakitler", list(VARSAYILAN_VAKITLER))
    v.setdefault("dakika", 10)
    v.setdefault("vakit_girince", True)
    return v


def namaz_ac(ayar, vakitler=None, dakika=None, vakit_girince=None):
    """Bildirimi açar (ayarı ayar sözlüğüne yazar; kaydetmek çağırana kalır) ve bugünü planlar."""
    v = namaz_ayari(ayar)
    v["acik"] = True
    if vakitler is not None:
        v["vakitler"] = [x for x in VAKIT_KODU if x in vakitler]
    if dakika is not None:
        v["dakika"] = max(0, min(60, int(dakika)))
    if vakit_girince is not None:
        v["vakit_girince"] = bool(vakit_girince)
    ayar["namaz_hatirlat"] = v
    ayarlar.kaydet(ayar)
    _birim_yaz("namaz-plan", "namaz vakitlerini her gün yeniden kurar", "*-*-* 00:01:00",
               _exec("--namaz-planla"), kalici=True, acilista="20s")
    namaz_planla(ayar)


def namaz_kapat(ayar):
    v = namaz_ayari(ayar)
    v["acik"] = False
    ayar["namaz_hatirlat"] = v
    ayarlar.kaydet(ayar)
    _birim_sil("namaz-plan")
    _namaz_zamanlayicilarini_durdur()


def _namaz_zamanlayicilarini_durdur():
    cikti = _systemctl("list-units", "--all", "--plain", "--no-legend", "esselam-namaz-2*").stdout
    for satir in cikti.splitlines():
        birim = satir.split()[0] if satir.split() else ""
        if birim:
            _systemctl("stop", birim)


def namaz_planla(ayar=None):
    """Bugünün (kalan) vakitleri için tek seferlik zamanlayıcılar kurar. Kurulanların listesini döner."""
    import ajanda
    import yetenekler
    ayar = ayar or ayarlar.yukle()
    v = namaz_ayari(ayar)
    yer = yetenekler.konum(ayar)
    if not v["acik"] or not yer:
        return []
    _namaz_zamanlayicilarini_durdur()          # şehir ya da ayar değiştiyse eskileri at
    simdi = dt.datetime.now()
    vakitler = yetenekler.namaz_vakitleri(yer[1], yer[2])
    kurulan = []
    for ad in v["vakitler"]:
        an = vakitler.get(ad)
        if not an:
            continue
        isler = []
        if v["dakika"]:
            isler.append(("once", an - dt.timedelta(minutes=v["dakika"])))
        if v["vakit_girince"]:
            isler.append(("vakit", an))
        for tur, zaman in isler:
            if zaman <= simdi:
                continue
            birim = f"esselam-namaz-{zaman:%Y%m%d}-{VAKIT_KODU[ad]}-{tur}"
            subprocess.run(["systemd-run", "--user", f"--unit={birim}", f"--on-calendar={zaman:%Y-%m-%d %H:%M:%S}",
                            "--timer-property=AccuracySec=1s", *ajanda._calistirici(), "--namaz", ad, tur],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            kurulan.append((birim, zaman))
    return kurulan


def namaz_bildir(vakit, tur):
    """Vakitten önce ya da vakit girince: bildirim, kısa ses ve sesli haber."""
    import ajanda
    ayar = ayarlar.yukle()
    v = namaz_ayari(ayar)
    if not v["acik"]:
        return
    ad = VAKIT_SOYLE.get(vakit, vakit.lower())
    hitap = f"{ayar['ad']}, " if ayar.get("ad") else ""
    if tur == "once":
        soz = f"{hitap}{ad} ezanına {v['dakika']} dakika kaldı."
    else:
        soz = f"{hitap}{ad} vakti girdi."
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-i", "esselam", "Esselam 🕌 " + soz[len(hitap):].capitalize(),
                          f"{dt.datetime.now():%H:%M}"])
    calar = next((c for c in ("pw-play", "paplay") if shutil.which(c)), None)
    ezan = ezan_dosyasi() if tur == "vakit" else None
    if ezan and calar:
        konus = _konusucu(ayar)
        if konus:
            konus(soz)
        subprocess.run([calar, str(ezan)], stderr=subprocess.DEVNULL)
        return
    zil = "/usr/share/sounds/freedesktop/stereo/bell.oga"
    if calar and os.path.exists(zil):
        subprocess.run([calar, zil], stderr=subprocess.DEVNULL)
    konus = _konusucu(ayar)
    if konus:
        konus(soz)


def ezan_dosyasi():
    """Müzik klasöründe adında 'ezan' geçen bir ses dosyası varsa, vakit girince o çalınır."""
    import yetenekler
    for yol in yetenekler._dosyalar("MUSIC", yetenekler.SES_UZANTI, sinir=500):
        if "ezan" in yol.name.lower():
            return yol
    return None
