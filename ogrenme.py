"""Esselam — kullanıcıdan öğrendikleri: düzeltmeler, kendi komutları (rutinler) ve ses tanıma alıştırması.

Hepsi kullanıcının kendi klasöründe, düz JSON dosyalarında durur; hiçbir yere gönderilmez:
  ~/.config/esselam/ogrenilen.json   {"duyulan": "komut", ...} ve reddedilen eşleşmeler
  ~/.config/esselam/rutinler.json    {"film modu": ["sesi yüzde otuz yap", "rahatsız etme modunu aç"], ...}
"""
import json
import os
import threading
from pathlib import Path

import ayarlar

KLASOR = ayarlar.AYAR_DOSYASI.parent
OGRENILEN_DOSYASI = KLASOR / "ogrenilen.json"
RUTIN_DOSYASI = KLASOR / "rutinler.json"
_KILIT = threading.Lock()
_ONBELLEK = {}          # dosya -> (değişme zamanı, içerik)


def _oku(yol, varsayilan):
    try:
        zaman = yol.stat().st_mtime
    except OSError:
        return varsayilan
    eski = _ONBELLEK.get(yol)
    if eski and eski[0] == zaman:
        return eski[1]
    try:
        veri = json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return varsayilan
    _ONBELLEK[yol] = (zaman, veri)
    return veri


def _yaz(yol, veri):
    with _KILIT:
        yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_suffix(".tmp")
        gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(gecici, yol)
        _ONBELLEK.pop(yol, None)


def _sade(metin):
    from komutlar import sadelestir
    return sadelestir(metin or "")


# ---------------------------------------------------------------- düzeltmelerden öğrenme

def _ogrenme_verisi():
    veri = _oku(OGRENILEN_DOSYASI, {})
    return {"eslesme": dict(veri.get("eslesme", {})), "reddedilen": list(veri.get("reddedilen", []))}


def ogrenilenler():
    """{duyulan (sadeleştirilmiş): komut}"""
    return _ogrenme_verisi()["eslesme"]


def reddedilenler():
    """{(duyulan, komut)} — kullanıcının "hayır" dediği öneriler; bir daha önerilmez."""
    return {tuple(x) for x in _ogrenme_verisi()["reddedilen"]}


def ogren(duyulan, komut):
    d, k = _sade(duyulan), _sade(komut)
    if not d or not k or d == k:
        return
    veri = _ogrenme_verisi()
    veri["eslesme"][d] = k
    veri["reddedilen"] = [x for x in veri["reddedilen"] if x != [d, k]]
    _yaz(OGRENILEN_DOSYASI, veri)


def reddet(duyulan, komut):
    d, k = _sade(duyulan), _sade(komut)
    if not d or not k:
        return
    veri = _ogrenme_verisi()
    if [d, k] not in veri["reddedilen"]:
        veri["reddedilen"] = (veri["reddedilen"] + [[d, k]])[-300:]
    _yaz(OGRENILEN_DOSYASI, veri)


def unut(duyulan=None):
    """Bir eşleşmeyi (ya da duyulan verilmezse hepsini) unutur."""
    veri = _ogrenme_verisi()
    if duyulan is None:
        veri = {"eslesme": {}, "reddedilen": []}
    else:
        veri["eslesme"].pop(_sade(duyulan), None)
    _yaz(OGRENILEN_DOSYASI, veri)


def ogrenilenleri_yaz(eslesme):
    veri = _ogrenme_verisi()
    veri["eslesme"] = dict(eslesme)
    _yaz(OGRENILEN_DOSYASI, veri)


# ---------------------------------------------------------------- kendi komutları (rutinler)

def rutinler():
    """{ad (sadeleştirilmiş): [adım, ...]}"""
    veri = _oku(RUTIN_DOSYASI, {})
    return {k: list(v) for k, v in veri.items() if isinstance(v, list)}


def rutin_kaydet(ad, adimlar):
    veri = rutinler()
    veri[_sade(ad)] = [a.strip() for a in adimlar if a.strip()]
    _yaz(RUTIN_DOSYASI, veri)


def rutin_sil(ad):
    veri = rutinler()
    veri.pop(_sade(ad), None)
    _yaz(RUTIN_DOSYASI, veri)


def rutinleri_yaz(veri):
    _yaz(RUTIN_DOSYASI, {_sade(k): [a for a in v if a.strip()] for k, v in veri.items() if _sade(k)})


# ---------------------------------------------------------------- sesimi tanı (alıştırma)

ALISTIRMA = [
    "youtube aç", "chrome aç", "saat kaç", "hava nasıl", "sesi aç", "sesi kıs", "müziği durdur", "devam et",
    "pencereleri değiştir", "pencereyi kapat", "sekmeyi değiştir", "sekmeyi kapat", "sayfayı yenile",
    "masaüstünü göster", "öğle ezanı ne zaman", "namaz vakitleri", "yarın ne işim var", "haberleri oku",
    "dolar kaç lira", "seçili yazıyı oku", "oyunları kapat", "bunu kapat", "bir daha", "ekran görüntüsü al",
]


def alistirma_listesi():
    """Ortak komutlar + bu bilgisayardaki kişisel uygulamalardan ikisi + kullanıcının kendi komutları."""
    liste = list(ALISTIRMA)
    try:
        from komutlar import kucult, ozel_uygulama_adlari
        liste += [f"{kucult(ad)} aç" for ad in ozel_uygulama_adlari(2)]
    except Exception:
        pass
    liste += list(rutinler())[:4]
    return list(dict.fromkeys(liste))


def _is_imzasi(cevap):
    """İki cevabın aynı işi yapıp yapmadığını anlamak için: söz varsa söz, yoksa eylemin kodu ve değerleri."""
    if cevap.soz:
        return ("soz", cevap.soz)
    e = cevap.eylem
    if e is None:
        return ("bos",)
    hucreler = tuple(repr(h.cell_contents) for h in (getattr(e, "__closure__", None) or ()))
    return ("eylem", getattr(e, "__code__", e), hucreler)


def degerlendir(duyulanlar, hedef):
    """Alıştırmada bir cümlenin değerlendirmesi (yalnızca okur, iş yapmaz).

    Dönüş: ("dogru" | "ogren" | "karisti", öğrenilecek duyuluşlar, karıştığı komut)
      dogru  : zaten doğru anlaşılıyor
      ogren  : anlaşılmıyor ya da emin olunmuyor -> bu duyuluşlar hedefe bağlanmalı
      karisti: başka bir komut sanılıyor; öğrenmek o komutu bozacağı için öğrenilmez
    """
    import komutlar
    h = _sade(hedef)
    duyulanlar = [d for d in dict.fromkeys(_sade(d) for d in duyulanlar if d) if d]
    if not duyulanlar:
        return "ogren", [], None
    if h in duyulanlar:
        return "dogru", [], None
    ayar = ayarlar.yukle()
    beklenen = _is_imzasi(komutlar.anla_en_iyi([hedef], ayar))
    ogrenilecek, karisan = [], None
    for d in duyulanlar:
        cevap = komutlar.anla_en_iyi([d], ayar)
        anlasilan = _sade(cevap.metin or "")
        soru = bool(cevap.onay) and " mi de" in (cevap.soz or "") and \
            (cevap.soz or "").endswith("Evet ya da hayır deyin.")
        if not soru and (anlasilan == h or (komutlar.anlasildi(cevap) and _is_imzasi(cevap) == beklenen)):
            return "dogru", [], None
        if not komutlar.anlasildi(cevap) or soru:
            ogrenilecek.append(d)
        elif anlasilan and anlasilan != h:
            karisan = karisan or anlasilan
    if ogrenilecek:
        return "ogren", ogrenilecek, None
    return "karisti", [], karisan
