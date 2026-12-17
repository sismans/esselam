#!/usr/bin/env python3
"""Esselam — Pardus için hafif, internetsiz, Türkçe sesli asistan.

Süleyman Şişman tarafından insanlık yararına Pardus için hazırlanmıştır.

Kullanım:
  esselam.py                   uygulamayı aç
  esselam.py --dene "metin"    mikrofon olmadan bir komutu dene (işi yapmaz, sadece cevabı yazar)
  esselam.py --simge yol.png [boyut]   uygulama simgesini çiz
  esselam.py --alarm "mesaj"   alarm çal (sistem zamanlayıcısı çağırır)
  esselam.py --tekrar <no>     tekrarlayan hatırlatmayı / zamanlı komutu yap (sistem zamanlayıcısı çağırır)
  esselam.py --namaz-planla    bugünün namaz vakti bildirimlerini kur
  esselam.py --namaz <vakit> <once|vakit>   namaz vakti bildirimi
"""
import math
import os
import re
import subprocess
import sys
import threading
import wave
from pathlib import Path

KLASOR = Path(__file__).resolve().parent
sys.path.insert(0, str(KLASOR))
LIB = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "esselam" / "lib"
if LIB.exists():
    sys.path.insert(1, str(LIB))

import ayarlar  # noqa: E402

EVET = ("evet", "tamam", "olur", "kapat", "yap", "aynen", "doğru", "hı hı", "eyvallah")


def cam_sesi_uret(yol):
    """Kısa bir cam şıngırtısı üretir (dosya indirmeye gerek yok)."""
    import random
    hiz = 22050
    n = int(hiz * 0.7)
    ornekler = [0.0] * n
    rng = random.Random(7)
    for _ in range(14):
        f = rng.uniform(2500, 7500)
        bas = int(rng.uniform(0, 0.25) * hiz)
        sonum = rng.uniform(12, 30)
        genlik = rng.uniform(0.04, 0.12)
        for i in range(bas, n):
            t = (i - bas) / hiz
            ornekler[i] += genlik * math.exp(-sonum * t) * math.sin(2 * math.pi * f * t)
    for i in range(int(hiz * 0.04)):            # ilk çatlama
        ornekler[i] += rng.uniform(-0.35, 0.35) * (1 - i / (hiz * 0.04))
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(hiz)
        w.writeframes(b"".join(int(max(-1, min(1, s)) * 32000).to_bytes(2, "little", signed=True)
                               for s in ornekler))


def ad_cikar(metin):
    """'benim adım süleyman' / 'bana süleyman bey de' / 'süleyman' -> 'Süleyman' / 'Süleyman Bey'."""
    import komutlar
    m = komutlar.sadelestir(metin)
    m = re.sub(r"\b(benim|adım|adıma|ismim|ben|bana|bence|diye|de|da|diyebilirsin|diyin|deyin|hitap|et|"
               r"edebilirsin|edin|seslen|sesleniniz|lütfen|olsun|tamam|evet|hayır|merhaba|selam|es)\b", " ", m)
    def buyut(k):  # Türkçe büyük harf: i -> İ, ı -> I
        return ("İ" if k[0] == "i" else "I" if k[0] == "ı" else k[0].upper()) + k[1:]
    return " ".join(buyut(k) for k in m.split()[:3])


GUNLUK = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "esselam" / "esselam.log"


def gunluk(satir):
    """Sorun çıkınca bakabilmek için küçük bir günlük (yalnızca bu bilgisayarda, ~200 KB'ı geçmez)."""
    import datetime
    try:
        GUNLUK.parent.mkdir(parents=True, exist_ok=True)
        if GUNLUK.exists() and GUNLUK.stat().st_size > 200_000:
            GUNLUK.replace(GUNLUK.with_suffix(".log.1"))
        with open(GUNLUK, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {satir}\n")
    except OSError:
        pass


def calistir():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    import komutlar
    import yildiz
    from ses import Dinleyici, Konusucu

    class Asistan:
        def __init__(self, uygulama):
            self.uygulama = uygulama
            self.ayar = ayarlar.yukle()
            self.dinleyici = None
            self.konusucu = None
            self.tanisma = None          # None | "ad" | "unvan"
            self.aday_ad = ""
            self.bekleyen_onay = None    # "evet" denirse yapılacak iş
            self.bekleyen_red = None     # "hayır" denirse yapılacak iş (ör. yanlış öneriyi bir daha yapmama)
            self.alistirma = None        # "Sesimi tanı" alıştırmasının durumu
            self._film_var = False       # şu an film / video / müzik çalıyor mu
            self._kisik = None           # dinlerken kısılan akışlar {numara: eski yüzde}
            self._kis_kilit = threading.Lock()
            self.pencere = yildiz.YildizPencere(uygulama, self)
            self.cam_sesi = ayarlar.VERI / "cam.wav"
            if not self.cam_sesi.exists():
                ayarlar.VERI.mkdir(parents=True, exist_ok=True)
                threading.Thread(target=cam_sesi_uret, args=(self.cam_sesi,), daemon=True).start()
            self.pencere.show_all()
            if ayarlar.modeller_hazir(self.ayar["ses"]):
                self.motorlari_baslat()
            else:
                self.pencere.gorunum = "indirme"
                self.pencere.durum_yaz("Ses modelleri internetten bir kez indiriliyor (yaklaşık 290 MB)…")
                threading.Thread(target=self._indir, daemon=True).start()

        # ---------------------------------------------- ilk kurulum
        def _indir(self):
            def ilerleme(oran):
                self.pencere.ilerleme = oran
            try:
                ayarlar.modelleri_indir(self.ayar["ses"], ilerleme)
            except Exception as hata:
                GLib.idle_add(self.pencere.durum_yaz,
                              f"İndirme olmadı: {hata}. İnternet bağlantısını kontrol edip uygulamayı yeniden açın.")
                return
            GLib.idle_add(self.motorlari_baslat)

        @staticmethod
        def _alarmlari_yenile():
            try:
                import ajanda
                ajanda.alarmlari_yenile()
            except Exception as hata:
                print("Alarmlar yenilenemedi:", hata)
            try:
                import zamanli
                zamanli.namaz_planla()
            except Exception as hata:
                print("Namaz vakitleri kurulamadı:", hata)

        def motorlari_baslat(self):
            gunluk(f"Esselam {ayarlar.SURUM} açıldı")
            self.pencere.gorunum = "ana"
            ayarlar.eski_sesleri_sil()
            ayarlar.eski_whisper_sil()
            threading.Thread(target=self._alarmlari_yenile, daemon=True).start()
            self.konusucu = Konusucu(self.ayar["ses"])
            self.dinleyici = Dinleyici(
                uyaniyor=lambda: GLib.idle_add(self._uyaniyor),
                uyandi=lambda: GLib.idle_add(self._uyandi),
                yazi=lambda m, son: GLib.idle_add(self._yazi, m, son),
                komut=lambda m, alt=None: GLib.idle_add(self._komut_geldi, m, alt),
                durum=lambda d: GLib.idle_add(self._durum, d))
            self.dinleyici.gelismis = self.ayar.get("gelismis_anlama", True)
            self.dinleyici.sus_dendi = lambda: GLib.idle_add(self.sustur)
            komutlar.BILGE_BILDIR = lambda: GLib.idle_add(
                lambda: (self.pencere.durum_yaz("Bilge'ye danışıyorum…"), False)[1])
            self.dinleyici.start()
            GLib.timeout_add_seconds(3, self._film_denetle)
            if self.dinleyici.gelismis and not ayarlar.whisper_yolu().exists():
                threading.Thread(target=self._whisper_indir, daemon=True).start()
            self.pencere.durum_yaz("Mikrofon açılıyor…")
            if not self.ayar.get("tanisildi"):
                GLib.idle_add(self.tanisma_baslat)
            return False

        # ---------------------------------------------- ilk tanışma
        def tanisma_baslat(self):
            self.tanisma = "ad"
            self.dinleyici.ham = True
            self.pencere.gorunum = "tanisma"
            soru = "Size nasıl hitap edeyim? Adınızı söyler misiniz?"
            self.pencere.durum_yaz(soru, "")
            self.konus("Esselamünaleyküm! Ben Esselam, Pardus için yapılmış sesli yardımcınızım. "
                       "Önce tanışalım. " + soru, sonra=lambda: self.dinle(10))
            return False

        def _tanisma_cevap(self, metin):
            if self.tanisma == "ad":
                ad = ad_cikar(metin)
                if not ad:
                    self._sor("Adınızı anlayamadım. Tekrar söyler misiniz? İsterseniz cama dokunup yazabilirsiniz.")
                    return
                if ad.endswith((" Bey", " Hanım")):
                    self._tanisma_bitir(ad)
                    return
                self.aday_ad = ad
                self.tanisma = "unvan"
                self._sor(f"Size {ad} Bey mi diyeyim, {ad} Hanım mı, yoksa sadece {ad} mı?")
            elif self.tanisma == "unvan":
                m = komutlar.sadelestir(metin)
                if "hanım" in m:
                    self._tanisma_bitir(f"{self.aday_ad} Hanım")
                elif "bey" in m:
                    self._tanisma_bitir(f"{self.aday_ad} Bey")
                else:
                    self._tanisma_bitir(self.aday_ad)

        def _sor(self, soru):
            self.pencere.durum_yaz(soru)
            self.konus(soru, sonra=lambda: self.dinle(10))

        def _tanisma_bitir(self, ad):
            self.tanisma = None
            self.dinleyici.ham = False
            self.ayar["ad"] = ad
            self.ayar["tanisildi"] = True
            ayarlar.kaydet(self.ayar)
            self.pencere.gorunum = "ana"
            soz = (f"Memnun oldum {ad}. Benimle konuşmak için önce Esselam deyin. "
                   "Mesela: Esselam, YouTube'u aç.")
            self.pencere.durum_yaz(yazi=soz, cevap=True)
            self.pencere.kir()
            self._cam_cal()
            self.konus(soz, sonra=self.uyut)

        def tanisma_yaz(self):
            ad = self._ad_sor("Size nasıl hitap edeyim?")
            if ad:
                self._tanisma_bitir(ad)

        # ---------------------------------------------- dinleyiciden gelenler
        @staticmethod
        def _whisper_indir():
            """Önceki sürümden gelenlerde gelişmiş anlama modeli yoksa arka planda bir kez indir."""
            try:
                ayarlar.whisper_indir()
                ayarlar.eski_whisper_sil()
            except Exception as hata:
                print("Gelişmiş anlama modeli indirilemedi:", hata)

        def _durum(self, durum):
            p = self.pencere
            if durum == "uyku":
                self._geri_ver()
                if self.alistirma and self.alistirma.get("bekliyor"):
                    self.alistirma["bekliyor"] = False
                    GLib.idle_add(self._alistirma_sessiz)
                    return
            p.dinliyor = durum == "dinliyor"
            if durum == "anlıyor":
                p.durum_yaz("Anlıyorum…")
                return
            if p.gorunum == "tanisma":
                p.queue_draw()
            elif durum == "dinliyor":
                p.durum_yaz("Dinliyorum…")
            elif durum == "uyku":
                p.durum_yaz("“Esselam” deyin ya da cama dokunun")

        def _uyaniyor(self):
            self._kis()
            if self.pencere.gorunum != "tanisma":
                self.pencere.dinliyor = True
                self.pencere.durum_yaz("Dinliyorum…", "")

        def _uyandi(self):
            gunluk("uyandı (Esselam dendi, komut bekleniyor)")
            self.pencere.kir()
            self._cam_cal()
            soz = "Buyurun." if self._film_var else f"Aleykümselam{self._hitap()}, buyurun."
            self.konus(soz, sonra=self.dinle)

        def _yazi(self, metin, son):
            self.pencere.durum_yaz(yazi=metin, cevap=False)

        def _komut_geldi(self, metin, alternatif=None):
            self.pencere.dinliyor = False
            if self.tanisma:
                self._tanisma_cevap(metin)
                return
            if self.alistirma:
                self._alistirma_cevap(metin, alternatif)
                return
            if self.bekleyen_onay:
                onay, self.bekleyen_onay = self.bekleyen_onay, None
                red, self.bekleyen_red = self.bekleyen_red, None
                m = komutlar.sadelestir(metin + " " + (alternatif or ""))
                if any(e in m for e in EVET) and "hayır" not in m:
                    sonuc = onay()
                    # "…mi dediniz?" sorusunda onay, yapılacak asıl cevabı döndürür
                    self._cevapla(sonuc if isinstance(sonuc, komutlar.Cevap) else komutlar.Cevap("Tamam."))
                else:
                    if red:
                        try:
                            red()
                        except Exception as hata:
                            print("Red işi yapılamadı:", hata)
                    self._cevapla(komutlar.Cevap("Peki, vazgeçtim."))
                return
            if self.pencere.gorunum == "ana" and not self.pencere.kirilma:
                self.pencere.kir()
            threading.Thread(target=self._komut, args=(metin, alternatif), daemon=True).start()

        def _komut(self, metin, alternatif=None):
            gunluk(f"duyulan: {metin!r}" + (f" | ikinci duyuluş: {alternatif!r}" if alternatif else ""))
            cevap = komutlar.anla_en_iyi([metin, alternatif], self.ayar)
            gunluk(f"anlaşılan: {cevap.metin!r} | cevap: {cevap.soz!r}" +
                   (" | iş: var" if cevap.eylem else "") + (" | soru soruyor" if cevap.onay else ""))
            ayarlar.kaydet(self.ayar)        # ad değişmiş olabilir
            GLib.idle_add(self._cevapla, cevap)

        def _cevapla(self, cevap):
            if getattr(cevap, "alistirma", False):
                self.alistirma_baslat()
                return False
            if self._film_var and not cevap.onay and not komutlar.anlasildi(cevap):
                cevap.soz = "Anlayamadım, bir daha söyler misiniz?"     # film sürerken kısa tut
            if cevap.eylem:
                try:
                    sonuc = cevap.eylem()
                    if isinstance(sonuc, str) and sonuc.strip():
                        cevap.soz = sonuc          # ör. seçili yazıyı okuma: söylenecek şey işin sonucudur
                except Exception as hata:
                    print("Eylem hatası:", hata)
                    gunluk(f"eylem hatası: {hata!r}")
            self._hatirla(cevap)
            if cevap.onay:
                self.bekleyen_onay = cevap.onay
                self.bekleyen_red = getattr(cevap, "red", None)
            if cevap.soz:
                self.pencere.durum_yaz(yazi=cevap.soz, cevap=True)
            elif cevap.metin:
                self.pencere.durum_yaz(yazi=f"✓ {cevap.metin}", cevap=True)
            if cevap.kapan:
                self.konus(cevap.soz, sonra=lambda: GLib.idle_add(self.uygulama.quit))
                return False
            if cevap.gizlen:
                self.pencere.iconify()
            sonra = (lambda: self.dinle(7)) if cevap.devam_dinle else self.uyut
            if cevap.soz:
                self.konus(cevap.soz, sonra=sonra)
            else:
                sonra()
            return False

        def _hatirla(self, cevap):
            """'bir daha', 'ne dedin', bilmecenin cevabı için son konuşmayı sakla."""
            son = komutlar.SON
            bilmece = getattr(cevap, "bilmece", None)
            if bilmece is not None:
                son["bilmece"] = bilmece or None
            if cevap.soz:
                son["soz"] = cevap.soz
            import time as _t
            beklenen = getattr(cevap, "beklenen", None)
            son["beklenen"] = (beklenen, _t.time()) if beklenen else None
            if cevap.metin:
                son["son_ogrenilen"] = getattr(cevap, "ogrenilen", None)
            m = komutlar.sadelestir(cevap.metin or "")
            if m and not cevap.onay and komutlar.anlasildi(cevap) and \
                    m not in komutlar.TEKRAR_YAP and m not in komutlar.NE_DEDIN:
                son["komut"] = cevap.metin

        # ---------------------------------------------- yardımcılar
        def _hitap(self):
            return f" {self.ayar['ad']}" if self.ayar.get("ad") else ""

        def dinle(self, sure=8):
            if self.dinleyici:
                self._kis()
                self.dinleyici.komut_dinle(sure)

        def uyut(self):
            if self.dinleyici:
                self.dinleyici.uyut()

        def konus(self, soz, sonra=None):
            if not soz or not self.konusucu or not self.ayar.get("sesli_cevap", True):
                if sonra:
                    sonra()
                return
            self.pencere.konusuyor = True
            if self.dinleyici:
                self.dinleyici.konusulan = soz
                self.dinleyici.sustur = True

            def bitti():
                if self.dinleyici:
                    self.dinleyici.sustur = False
                self.pencere.konusuyor = False
                if sonra:
                    GLib.idle_add(lambda: (sonra(), False)[1])
            self.konusucu.konus(soz, bitince=bitti)

        def sustur(self):
            """'Sus' dendi ya da konuşurken cama dokunuldu: konuşmayı hemen kes."""
            if self.konusucu and self.pencere.konusuyor:
                self.konusucu.sus()
                self.pencere.durum_yaz(yazi="Sustum.", cevap=True)
            return False

        # ---------------------------------------------- film / video çalarken
        def _film_denetle(self):
            def bak():
                import yetenekler
                if self._kisik is None:          # şu an kısmıyorsak, daha önce geri verilemeyenleri onar
                    try:
                        yetenekler.kisik_onar()
                    except Exception as hata:
                        print("Ses onarılamadı:", hata)
                if not self.ayar.get("film_akilli", True):
                    self._film_var = False
                    if self.dinleyici:
                        self.dinleyici.film = False
                    return
                var = bool(self._kisik) or yetenekler.medya_caliyor()
                self._film_var = var
                if self.dinleyici:
                    self.dinleyici.film = var
            threading.Thread(target=bak, daemon=True).start()
            return True

        def _kis(self):
            """Dinlerken çalan film/müziğin sesini kıs (Esselam'ın kendi sesi hariç)."""
            if not self.ayar.get("film_akilli", True):
                return
            with self._kis_kilit:
                if self._kisik is not None:
                    return
                isaret = self._kisik = {}

            def isle():
                import yetenekler
                try:
                    eski = yetenekler.sesleri_kis()
                except Exception as hata:
                    print("Ses kısılamadı:", hata)
                    eski = {}
                with self._kis_kilit:
                    if self._kisik is isaret:      # bu arada geri verilmediyse sakla
                        self._kisik = eski
                        return
                yetenekler.sesleri_geri_ver(eski)  # çok kısa sürdü: hemen geri ver
            threading.Thread(target=isle, daemon=True).start()

        def _geri_ver(self):
            with self._kis_kilit:
                eski, self._kisik = self._kisik, None
            if eski:
                import yetenekler
                threading.Thread(target=yetenekler.sesleri_geri_ver, args=(eski,), daemon=True).start()

        # ---------------------------------------------- "Sesimi tanı" alıştırması
        def alistirma_baslat(self):
            import ogrenme
            if not self.dinleyici:
                return
            self.pencere.gorunum = "ana"
            self.alistirma = {"liste": ogrenme.alistirma_listesi(), "i": 0, "dogru": 0, "ogrenilen": 0,
                              "karisan": [], "sessiz": 0, "bekliyor": False}
            n = len(self.alistirma["liste"])
            giris = (f"Sesinizi tanımak için {n} kısa komut göstereceğim. Camda yazanı her zamanki gibi okuyun; "
                     "Esselam demenize gerek yok. Bitirmek isterseniz vazgeç deyin.")
            self.pencere.durum_yaz("Sesimi tanı", giris)
            self.konus(giris, sonra=self._alistirma_goster)

        def _alistirma_goster(self):
            a = self.alistirma
            if not a:
                return False
            if a["i"] >= len(a["liste"]):
                self._alistirma_bitir()
                return False
            self.pencere.durum_yaz(f"{a['i'] + 1}/{len(a['liste'])} · Okuyun:", f"“{a['liste'][a['i']]}”")
            a["bekliyor"] = True
            self.dinle(10)
            return False

        def _alistirma_sessiz(self):
            """Bu komut için bir şey duyulmadı: bir kez daha bekle, yine duyulmazsa geç."""
            a = self.alistirma
            if not a:
                return False
            a["sessiz"] += 1
            if a["sessiz"] >= 2:
                a["i"] += 1
                a["sessiz"] = 0
            if a["sessiz"] == 0 and a["i"] >= len(a["liste"]):
                self._alistirma_bitir()
            else:
                GLib.timeout_add(400, self._alistirma_goster)
            return False

        def _alistirma_cevap(self, metin, alternatif):
            import ogrenme
            a = self.alistirma
            a["bekliyor"] = False
            m = komutlar.sadelestir(metin)
            if m in ("vazgeç", "vazgeçtim", "bitir", "yeter", "dur", "iptal", "iptal et", "bırak"):
                self._alistirma_bitir()
                return
            hedef = a["liste"][a["i"]]
            self.pencere.durum_yaz("Değerlendiriyorum…", f"“{metin}”")

            def degerlendir():
                try:
                    sonuc, ogrenilecek, karisan = ogrenme.degerlendir([metin, alternatif], hedef)
                except Exception as hata:
                    print("Alıştırma hatası:", hata)
                    sonuc, ogrenilecek, karisan = "atla", [], None
                for d in ogrenilecek:
                    ogrenme.ogren(d, hedef)

                def sonra():
                    if not self.alistirma:
                        return False
                    if sonuc == "dogru":
                        a["dogru"] += 1
                    elif sonuc == "ogren":
                        a["ogrenilen"] += 1
                    elif sonuc == "karisti":
                        a["karisan"].append(hedef)
                    a["i"] += 1
                    a["sessiz"] = 0
                    GLib.timeout_add(300, self._alistirma_goster)
                    return False
                GLib.idle_add(sonra)
            threading.Thread(target=degerlendir, daemon=True).start()

        def _alistirma_bitir(self):
            a, self.alistirma = self.alistirma, None
            if not a:
                return False
            soz = (f"Alıştırma bitti. {a['dogru']} komutu zaten doğru duyuyordum, "
                   f"{a['ogrenilen']} komutu sizin söyleyişinize göre öğrendim.")
            if a["karisan"]:
                soz += f" {a['karisan'][0]} komutunu başka bir komutla karıştırıyorum; onu biraz daha açık söyleyin."
            self.pencere.durum_yaz(yazi=soz, cevap=True)
            self.konus(soz, sonra=self.uyut)
            return False

        def _cam_cal(self):
            if self.cam_sesi.exists():
                calar = ayarlar.calar_komutu(self.cam_sesi, duzey=0.6)
                if calar:
                    subprocess.Popen(calar, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # ---------------------------------------------- arayüzden gelenler
        def dokunuldu(self):
            if self.konusucu and self.pencere.konusuyor:
                self.sustur()                       # konuşurken cama dokunmak: sus
                return
            self._cam_cal()
            if not self.dinleyici:
                return
            if self.pencere.dinliyor:
                self.uyut()
            else:
                GLib.timeout_add(350, lambda: (self.dinle(), False)[1])

        def dugme(self, tur):
            p = self.pencere
            if tur == "dinle":
                p.kir()
                self.dokunuldu()
            elif tur.startswith("kisayol"):
                self.kisayol_ac(self.ayar["kisayollar"][int(tur[-1]) - 1])
            elif tur == "kapat":
                self.uygulama.quit()
            elif tur == "gizle":
                p.iconify()
            elif tur in ("ayarlar", "hakkinda") and p.gorunum not in ("tanisma", "indirme"):
                p.gorunum = "ana" if p.gorunum == tur else tur
            p.queue_draw()

        def kisayol_ac(self, kisayol):
            adres = kisayol.get("adres", "")
            if adres.startswith("uygulama:"):
                from gi.repository import Gio
                kimlik = adres.split(":", 1)[1]
                bilgi = Gio.DesktopAppInfo.new(kimlik + ".desktop")
                try:
                    if not bilgi or not bilgi.launch([], None):
                        komutlar.uygulama_ac(kisayol.get("ad", kimlik))
                except GLib.Error:
                    komutlar.uygulama_ac(kisayol.get("ad", kimlik))
            elif adres:
                komutlar.tarayici_ac(adres, self.ayar)

        @staticmethod
        def _simge_onizleme(simge, ad="", boyut=28):
            """Kısayol simgesinin küçük resmi (ayar penceresi için): koyu yuvarlak üstünde."""
            import cairo
            from gi.repository import Gdk
            yuzey = cairo.ImageSurface(cairo.FORMAT_ARGB32, boyut, boyut)
            cr = cairo.Context(yuzey)
            cr.arc(boyut / 2, boyut / 2, boyut / 2, 0, 6.2832)
            cr.set_source_rgba(0.12, 0.33, 0.36, 1)
            cr.fill()
            yildiz.ikon(cr, simge or "harf", boyut / 2, boyut / 2, boyut / 30, harf=ad)
            return Gdk.pixbuf_get_from_surface(yuzey, 0, 0, boyut, boyut)

        def _uygulama_sec(self, ust):
            """Kurulu uygulamalardan birini seçtirir. Dönüş: (ad, kimlik) ya da None."""
            from gi.repository import Gio
            d = Gtk.Dialog(title="Uygulama seçin", transient_for=ust, modal=True)
            d.add_buttons("Vazgeç", Gtk.ResponseType.CANCEL, "Seç", Gtk.ResponseType.OK)
            d.set_default_size(380, 460)
            kutu = d.get_content_area()
            kutu.set_spacing(6)
            kutu.set_border_width(10)
            ara = Gtk.SearchEntry(placeholder_text="Ara…")
            kutu.add(ara)
            kaydir = Gtk.ScrolledWindow(vexpand=True)
            liste = Gtk.ListBox()
            kaydir.add(liste)
            kutu.pack_start(kaydir, True, True, 0)
            uygulamalar = sorted((u for u in Gio.AppInfo.get_all() if u.should_show()),
                                 key=lambda u: (u.get_display_name() or "").lower())
            for u in uygulamalar:
                satir = Gtk.ListBoxRow()
                satir.uyg = u
                yatay = Gtk.Box(spacing=8, margin=4)
                resim = Gtk.Image.new_from_gicon(u.get_icon(), Gtk.IconSize.LARGE_TOOLBAR) if u.get_icon() \
                    else Gtk.Image()
                yatay.add(resim)
                yatay.add(Gtk.Label(label=u.get_display_name() or "", xalign=0))
                satir.add(yatay)
                liste.add(satir)
            liste.set_filter_func(lambda r: ara.get_text().lower() in (r.uyg.get_display_name() or "").lower())
            ara.connect("search-changed", lambda *_: liste.invalidate_filter())
            liste.connect("row-activated", lambda *_: d.response(Gtk.ResponseType.OK))
            d.show_all()
            cevap = d.run()
            satir = liste.get_selected_row()
            d.destroy()
            if cevap != Gtk.ResponseType.OK or not satir:
                return None
            return satir.uyg.get_display_name(), (satir.uyg.get_id() or "").removesuffix(".desktop")

        def kisayollari_duzenle(self):
            """Üç kısayol düğmesi: hazır site, kurulu bir uygulama ya da kendi adresiniz; simgesi de seçilebilir."""
            pencere = Gtk.Dialog(title="Kısayol tuşları", transient_for=self.pencere, modal=True)
            pencere.add_buttons("Vazgeç", Gtk.ResponseType.CANCEL, "Varsayılanlar", 1,
                                "Kaydet", Gtk.ResponseType.OK)
            pencere.set_default_response(Gtk.ResponseType.OK)
            kutu = pencere.get_content_area()
            kutu.set_spacing(8)
            kutu.set_border_width(14)
            kutu.add(Gtk.Label(label="Yıldızın sağ köşelerindeki üç düğme. Hazır bir site ya da bilgisayardaki "
                                     "bir uygulamayı seçin, isterseniz kendi adresinizi yazın. Simgeye "
                                     "tıklayıp değiştirebilirsiniz; \u201cOtomatik\u201d sitenin ya da "
                                     "uygulamanın kendi simgesini kullanır.", xalign=0, wrap=True,
                               max_width_chars=70))
            izgara = Gtk.Grid(row_spacing=8, column_spacing=8)
            kutu.add(izgara)
            for i, baslik in enumerate(("", "Hazır seçim", "Simge", "Düğmenin adı", "Adres (site ya da uygulama)")):
                if baslik:
                    izgara.attach(Gtk.Label(label=baslik, xalign=0), i, 0, 1, 1)
            UYG = "Bilgisayardaki bir uygulama…"
            adlar = ["Özel…", UYG] + list(ayarlar.KISAYOL_SECENEKLERI)
            satirlar = []

            def onizle(r):
                r["dugme"].set_image(Gtk.Image.new_from_pixbuf(
                    self._simge_onizleme(r["simge"] if r["simge"] != "otomatik" else self._otomatik_simge(
                        r["adres"].get_text()), r["ad"].get_text())))

            def simge_menusu(dugme, r):
                menu = Gtk.Menu()

                def ekle(etiket, deger, resim=None):
                    oge = Gtk.MenuItem()
                    yatay = Gtk.Box(spacing=8)
                    yatay.add(Gtk.Image.new_from_pixbuf(resim) if resim else Gtk.Image())
                    yatay.add(Gtk.Label(label=etiket, xalign=0))
                    oge.add(yatay)
                    oge.connect("activate", lambda *_: sec(deger))
                    menu.append(oge)

                def sec(deger):
                    if deger == "dosya…":
                        fc = Gtk.FileChooserDialog(title="Simge için bir resim seçin", transient_for=pencere,
                                                   action=Gtk.FileChooserAction.OPEN)
                        fc.add_buttons("Vazgeç", Gtk.ResponseType.CANCEL, "Seç", Gtk.ResponseType.OK)
                        süzgeç = Gtk.FileFilter()
                        süzgeç.set_name("Resimler")
                        süzgeç.add_pixbuf_formats()
                        fc.add_filter(süzgeç)
                        if fc.run() == Gtk.ResponseType.OK and fc.get_filename():
                            r["simge"] = "dosya:" + fc.get_filename()
                        fc.destroy()
                    else:
                        r["simge"] = deger
                    yildiz.resim_unut()
                    onizle(r)

                ekle("Otomatik (sitenin ya da uygulamanın simgesi)", "otomatik",
                     self._simge_onizleme(self._otomatik_simge(r["adres"].get_text()), r["ad"].get_text(), 22))
                menu.append(Gtk.SeparatorMenuItem())
                for tur, etiket in yildiz.SECILEBILIR_SIMGELER:
                    ekle(etiket, tur, self._simge_onizleme(tur, "", 22))
                ekle("Adın baş harfi", "harf", self._simge_onizleme("harf", r["ad"].get_text(), 22))
                menu.append(Gtk.SeparatorMenuItem())
                ekle("Resim dosyası seç…", "dosya…")
                menu.show_all()
                menu.popup_at_widget(dugme, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)

            from gi.repository import Gdk
            for n, k in enumerate(self.ayar["kisayollar"]):
                secim = Gtk.ComboBoxText()
                for ad in adlar:
                    secim.append_text(ad)
                secim.set_active(adlar.index(k["ad"]) if k["ad"] in ayarlar.KISAYOL_SECENEKLERI else 0)
                r = {"secim": secim, "simge": k.get("simge", "harf"),
                     "ad": Gtk.Entry(text=k.get("ad", ""), width_chars=16),
                     "adres": Gtk.Entry(text=k.get("adres", ""), width_chars=30),
                     "dugme": Gtk.Button(relief=Gtk.ReliefStyle.NONE, tooltip_text="Simgeyi değiştir")}
                r["dugme"].connect("clicked", simge_menusu, r)

                def degisti(cb, r=r):
                    secilen = cb.get_active_text()
                    if secilen in ayarlar.KISAYOL_SECENEKLERI:
                        r["ad"].set_text(secilen)
                        r["adres"].set_text(ayarlar.KISAYOL_SECENEKLERI[secilen][0])
                        r["simge"] = ayarlar.KISAYOL_SECENEKLERI[secilen][1]
                    elif secilen == UYG:
                        sonuc = self._uygulama_sec(pencere)
                        if sonuc:
                            r["ad"].set_text(sonuc[0])
                            r["adres"].set_text("uygulama:" + sonuc[1])
                            r["simge"] = "otomatik"
                        cb.set_active(0)
                    onizle(r)

                def adres_degisti(entry, r=r):
                    # elle yeni adres yazılınca hazır çizim yerine sitenin kendi simgesi
                    hazir = {v[0] for v in ayarlar.KISAYOL_SECENEKLERI.values()}
                    if entry.get_text().strip() not in hazir and r["simge"] in dict(yildiz.SECILEBILIR_SIMGELER):
                        r["simge"] = "otomatik"
                    onizle(r)
                secim.connect("changed", degisti)
                r["adres"].connect("changed", adres_degisti)
                r["ad"].connect("changed", lambda *_, r=r: onizle(r))
                izgara.attach(Gtk.Label(label=f"{n + 1}."), 0, n + 1, 1, 1)
                izgara.attach(secim, 1, n + 1, 1, 1)
                izgara.attach(r["dugme"], 2, n + 1, 1, 1)
                izgara.attach(r["ad"], 3, n + 1, 1, 1)
                izgara.attach(r["adres"], 4, n + 1, 1, 1)
                onizle(r)
                satirlar.append(r)
            pencere.show_all()
            while True:
                cevap = pencere.run()
                if cevap == 1:                     # varsayılanlara dön
                    for r, v in zip(satirlar, ayarlar.VARSAYILAN_KISAYOLLAR):
                        r["secim"].set_active(adlar.index(v["ad"]))
                    continue
                break
            if cevap == Gtk.ResponseType.OK:
                yeni, indirilecek = [], []
                for i, r in enumerate(satirlar):
                    ad, adres = r["ad"].get_text().strip(), r["adres"].get_text().strip()
                    if adres and not re.match(r"^(https?://|uygulama:)", adres):
                        adres = "https://" + adres
                    simge = r["simge"]
                    if simge == "otomatik":
                        simge = self._otomatik_simge(adres)
                        if adres.startswith("http"):
                            indirilecek.append((i, adres))
                    yeni.append({"ad": ad or adres, "adres": adres, "simge": simge})
                self.ayar["kisayollar"] = yeni
                ayarlar.kaydet(self.ayar)
                if indirilecek:
                    threading.Thread(target=self._site_simgeleri, args=(indirilecek,), daemon=True).start()
            pencere.destroy()
            yildiz.resim_unut()
            self.pencere.queue_draw()

        def ogrenme_duzenle(self):
            """Kendi komutları, öğrendikleri, sesimi tanı ve film ayarı."""
            import ogrenme
            d = Gtk.Dialog(title="Öğrenme ve kendi komutlarım", transient_for=self.pencere, modal=True)
            d.add_buttons("Vazgeç", Gtk.ResponseType.CANCEL, "Kaydet", Gtk.ResponseType.OK)
            d.set_default_size(620, 460)
            kutu = d.get_content_area()
            kutu.set_spacing(8)
            kutu.set_border_width(12)
            film = Gtk.CheckButton(label="Film ya da video oynarken akıllı davran: dinlerken sesini kıs, yalnızca "
                                         "açıkça söylenen “Esselam” ile uyan, anlamadığında filmi bölme")
            film.set_active(self.ayar.get("film_akilli", True))
            film.get_child().set_line_wrap(True)
            kutu.add(film)
            defter = Gtk.Notebook(vexpand=True)
            kutu.pack_start(defter, True, True, 0)

            # --- kendi komutlarım
            sayfa = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
            sayfa.add(Gtk.Label(label="Bir söz ve o söz söylenince sırayla yapılacak komutlar (virgülle ayırın). "
                                      "Sesle de öğretebilirsiniz: “Esselam, film modu dediğimde sesi yüzde otuz yap "
                                      "ve rahatsız etme modunu aç.”", xalign=0, wrap=True, max_width_chars=80))
            izgara = Gtk.Grid(row_spacing=6, column_spacing=6)
            kaydir = Gtk.ScrolledWindow(vexpand=True)
            kaydir.add(izgara)
            sayfa.pack_start(kaydir, True, True, 0)
            izgara.attach(Gtk.Label(label="Söz", xalign=0), 0, 0, 1, 1)
            izgara.attach(Gtk.Label(label="Yapılacaklar (virgülle)", xalign=0), 1, 0, 1, 1)
            satirlar = []

            def satir_ekle(ad="", adimlar=()):
                n = len(satirlar) + 1
                r = {"ad": Gtk.Entry(text=ad, width_chars=16, placeholder_text="film modu"),
                     "adim": Gtk.Entry(text=", ".join(adimlar), hexpand=True,
                                       placeholder_text="sesi yüzde otuz yap, rahatsız etme modunu aç"),
                     "sil": Gtk.Button(label="Sil")}
                r["sil"].connect("clicked", lambda *_: (r["ad"].set_text(""), r["adim"].set_text("")))
                izgara.attach(r["ad"], 0, n, 1, 1)
                izgara.attach(r["adim"], 1, n, 1, 1)
                izgara.attach(r["sil"], 2, n, 1, 1)
                satirlar.append(r)
                izgara.show_all()
            for ad, adimlar in ogrenme.rutinler().items():
                satir_ekle(ad, adimlar)
            if not satirlar:
                satir_ekle()
            yeni = Gtk.Button(label="Yeni komut ekle")
            yeni.connect("clicked", lambda *_: satir_ekle())
            sayfa.add(yeni)
            defter.append_page(sayfa, Gtk.Label(label="Kendi komutlarım"))

            # --- öğrendiklerim
            sayfa2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
            sayfa2.add(Gtk.Label(label="“Şunu mu dediniz?” sorusuna evet dediğiniz ya da “Sesimi tanı” "
                                       "alıştırmasında öğrendiğim söyleyişleriniz. Yanlış olanı silin.",
                                 xalign=0, wrap=True, max_width_chars=80))
            liste = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            kaydir2 = Gtk.ScrolledWindow(vexpand=True)
            kaydir2.add(liste)
            sayfa2.pack_start(kaydir2, True, True, 0)
            ogrenilen = dict(ogrenme.ogrenilenler())

            def listele():
                for cocuk in liste.get_children():
                    liste.remove(cocuk)
                if not ogrenilen:
                    liste.add(Gtk.Label(label="Henüz bir şey öğrenmedim.", margin=8))
                for duyulan, komut in sorted(ogrenilen.items()):
                    yatay = Gtk.Box(spacing=8, margin=4)
                    yatay.pack_start(Gtk.Label(label=f"“{duyulan}”  →  {komut}", xalign=0), True, True, 0)
                    dugme = Gtk.Button(label="Unut")
                    dugme.connect("clicked", lambda *_, x=duyulan: (ogrenilen.pop(x, None), listele()))
                    yatay.pack_end(dugme, False, False, 0)
                    liste.add(yatay)
                liste.show_all()
            listele()
            hepsi = Gtk.Button(label="Hepsini unut")
            hepsi.connect("clicked", lambda *_: (ogrenilen.clear(), listele()))
            sayfa2.add(hepsi)
            defter.append_page(sayfa2, Gtk.Label(label="Öğrendiklerim"))

            # --- sesimi tanı
            sayfa3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, border_width=14)
            sayfa3.add(Gtk.Label(label="Camda sırayla sık kullanılan komutlar çıkar; siz her zamanki gibi okursunuz. "
                                       "Yanlış duyduklarımı sizin söyleyişinize göre öğrenirim. Yaklaşık iki "
                                       "dakika sürer. Sesle de başlatabilirsiniz: “Esselam, sesimi tanı.”",
                                 xalign=0, wrap=True, max_width_chars=80))
            basla = Gtk.Button(label="Alıştırmayı başlat")
            basla.connect("clicked", lambda *_: d.response(2))
            sayfa3.add(basla)
            defter.append_page(sayfa3, Gtk.Label(label="Sesimi tanı"))

            # --- zamanlanmış: tekrarlayan hatırlatmalar, zamanlı komutlar, namaz vakti bildirimi
            import yetenekler
            import zamanli
            sayfa4 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
            sayfa4.add(Gtk.Label(label="Sesle eklenir: “Esselam, her gün saat dokuzda ilacımı hatırlat”, “hafta içi "
                                       "sabah sekizde haberleri oku”, “her akşam on birde film modunu çalıştır”, "
                                       "“iki saatte bir su içmeyi hatırlat”. Esselam kapalıyken de çalışır.",
                                 xalign=0, wrap=True, max_width_chars=80))
            tliste = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            kaydir4 = Gtk.ScrolledWindow(vexpand=True)
            kaydir4.add(tliste)
            sayfa4.pack_start(kaydir4, True, True, 0)
            silinecek = set()

            def tekrar_listele():
                for cocuk in tliste.get_children():
                    tliste.remove(cocuk)
                kalan = [t for t in zamanli.tekrarlar() if t["id"] not in silinecek]
                if not kalan:
                    tliste.add(Gtk.Label(label="Zamanlanmış bir iş yok.", margin=8))
                for t in kalan:
                    ne = f"{t['mesaj']} hatırlatması" if t["tur"] == "hatirlat" else f"komut: {t['komut']}"
                    yatay = Gtk.Box(spacing=8, margin=4)
                    yatay.pack_start(Gtk.Label(label=f"{t['aciklama']} — {ne}", xalign=0), True, True, 0)
                    dugme = Gtk.Button(label="Sil")
                    dugme.connect("clicked", lambda *_, x=t["id"]: (silinecek.add(x), tekrar_listele()))
                    yatay.pack_end(dugme, False, False, 0)
                    tliste.add(yatay)
                tliste.show_all()
            tekrar_listele()
            nv = zamanli.namaz_ayari(self.ayar)
            cerceve = Gtk.Frame(label=" Namaz vakti bildirimi ")
            nkutu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=8)
            cerceve.add(nkutu)
            yer = yetenekler.konum(self.ayar)
            namaz_ac = Gtk.CheckButton(label="Namaz vakitlerinden önce haber ver" +
                                       (f" ({yer[0]})" if yer else " (önce şehrinizi söyleyin: “Esselam, şehrim …”)"))
            namaz_ac.set_active(nv["acik"])
            namaz_ac.set_sensitive(bool(yer))
            nkutu.add(namaz_ac)
            satir = Gtk.Box(spacing=6)
            dakika = Gtk.SpinButton.new_with_range(0, 60, 5)
            dakika.set_value(nv["dakika"])
            satir.add(dakika)
            satir.add(Gtk.Label(label="dakika önce; vakitler:"))
            vakit_kutulari = {}
            for vakit, ad in zamanli.VAKIT_SOYLE.items():
                cb = Gtk.CheckButton(label=ad)
                cb.set_active(vakit in nv["vakitler"])
                vakit_kutulari[vakit] = cb
                satir.add(cb)
            nkutu.add(satir)
            girince = Gtk.CheckButton(label="Vakit girince de söyle (Müzik klasöründe adında “ezan” geçen bir ses "
                                            "dosyası varsa onu çalar)")
            girince.set_active(nv["vakit_girince"])
            nkutu.add(girince)
            sayfa4.add(cerceve)
            defter.append_page(sayfa4, Gtk.Label(label="Zamanlanmış"))

            d.show_all()
            cevap = d.run()
            if cevap in (Gtk.ResponseType.OK, 2):
                self.ayar["film_akilli"] = film.get_active()
                ayarlar.kaydet(self.ayar)
                rut = {}
                for r in satirlar:
                    ad = r["ad"].get_text().strip()
                    adimlar = [a.strip() for a in r["adim"].get_text().split(",") if a.strip()]
                    if ad and adimlar:
                        rut[ad] = adimlar
                ogrenme.rutinleri_yaz(rut)
                ogrenme.ogrenilenleri_yaz(ogrenilen)
                for kimlik in silinecek:
                    zamanli.tekrar_sil(kimlik)
                secili = [v for v, cb in vakit_kutulari.items() if cb.get_active()]
                if namaz_ac.get_active() and secili and yer:
                    zamanli.namaz_ac(self.ayar, vakitler=secili, dakika=int(dakika.get_value()),
                                     vakit_girince=girince.get_active())
                elif nv["acik"]:
                    zamanli.namaz_kapat(self.ayar)
                anlasilmayan = [a for adimlar in rut.values() for a in adimlar
                                if not komutlar.anlasildi(komutlar.anla(a, self.ayar))]
            d.destroy()
            self.pencere.queue_draw()
            if cevap in (Gtk.ResponseType.OK, 2) and anlasilmayan:
                uyari = Gtk.MessageDialog(transient_for=self.pencere, modal=True,
                                          message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.OK,
                                          text="Bazı adımları anlayamıyorum")
                uyari.format_secondary_text("Kaydettim ama şunları yapamam; başka türlü yazmayı deneyin:\n• " +
                                            "\n• ".join(anlasilmayan[:8]))
                uyari.run()
                uyari.destroy()
            if cevap == 2:
                self.alistirma_baslat()

        def bilge_penceresi(self):
            """Bilge (TÜBİTAK yapay zekâsı): bilmeyen birinin de kurabileceği adım adım pencere."""
            import bilge
            from gi.repository import Gio
            d = Gtk.Dialog(title="Bilge — TÜBİTAK'ın Türkçe yapay zekâsı", transient_for=self.pencere, modal=True)
            d.add_button("Kapat", Gtk.ResponseType.CLOSE)
            d.set_default_size(600, 0)
            kutu = d.get_content_area()
            kutu.set_spacing(10)
            kutu.set_border_width(16)

            def yazi(metin, kalin=False, kucuk=False):
                etiket = Gtk.Label(xalign=0, wrap=True, max_width_chars=78)
                from gi.repository import GLib as _G
                m = _G.markup_escape_text(metin)
                etiket.set_markup(f"<b>{m}</b>" if kalin else f"<small>{m}</small>" if kucuk else m)
                return etiket

            def ac(adres):
                try:
                    Gio.AppInfo.launch_default_for_uri(adres, None)
                except Exception:
                    komutlar.tarayici_ac(adres, self.ayar)

            kutu.add(yazi("Bilge, TÜBİTAK BİLGEM'in Türkçe yapay zekâsıdır. Esselam'ın, kendi bilmediği söyleyişleri "
                          "anlamca en yakın komuta bağlamasını sağlar; emin olmadığında “şunu mu demek istediniz?” "
                          "diye sorar. Bilge konuşmaz, yalnızca anlamaya yardım eder."))
            kutu.add(yazi("Bilgisayar açılınca başlamaz; Esselam açılırken de yüklenmez. Yalnızca Esselam zorlandığında "
                          "devreye girer, 10 dakika kullanılmazsa kapanıp belleği boşaltır.", kucuk=True))

            if bilge.kurulu():
                anahtar = Gtk.Switch(active=bool(self.ayar.get("bilge")), halign=Gtk.Align.START)
                satir = Gtk.Box(spacing=10)
                satir.add(anahtar)
                satir.add(yazi("Bilge ile anla (zorlandığımda Bilge'ye sorayım)"))
                kutu.add(satir)

                def degisti(sw, _p):
                    self.ayar["bilge"] = sw.get_active()
                    ayarlar.kaydet(self.ayar)
                    if sw.get_active():
                        bilge.arka_planda_hazirla(komutlar.bilge_kalip_listesi())
                    else:
                        bilge.GOMUCU.kapat()
                    self.pencere.queue_draw()
                anahtar.connect("notify::active", degisti)
                kaldir = Gtk.Button(label="Bilge'yi bu bilgisayardan kaldır (yaklaşık 4 GB yer açar)", halign=Gtk.Align.START)

                def kaldir_tik(_b):
                    sor = Gtk.MessageDialog(transient_for=d, modal=True, message_type=Gtk.MessageType.QUESTION,
                                            buttons=Gtk.ButtonsType.YES_NO, text="Bilge kaldırılsın mı?")
                    sor.format_secondary_text("İndirilen model ve yazılımlar silinir. İsterseniz sonra yeniden kurabilirsiniz.")
                    if sor.run() == Gtk.ResponseType.YES:
                        bilge.kaldir()
                        self.ayar["bilge"] = False
                        ayarlar.kaydet(self.ayar)
                        d.response(Gtk.ResponseType.CLOSE)
                    sor.destroy()
                kaldir.connect("clicked", kaldir_tik)
                kutu.add(kaldir)
            else:
                gb = bilge.bellek_gb()
                if 0 < gb < 7.5:
                    kutu.add(yazi(f"Uyarı: Bu bilgisayarda {gb:.0f} GB bellek var. Bilge çalışırken yaklaşık 3 GB "
                                  "bellek kullanır; bilgisayar yavaşlayabilir.", kalin=True))
                kutu.add(yazi("Bilge ücretsizdir, ama TÜBİTAK indirmeden önce lisansı kabul etmenizi istiyor. "
                              "Bunun için bir kerelik ücretsiz bir Hugging Face hesabı gerekiyor. Dört adım:"))
                izgara = Gtk.Grid(row_spacing=8, column_spacing=12)
                adimlar = [
                    ("1. Ücretsiz hesap açın (hesabınız varsa giriş yapın).", "Hesap aç", bilge.HESAP_SAYFASI),
                    ("2. Bilge sayfasında formu doldurup lisansı kabul edin.", "Bilge sayfasını aç", bilge.SAYFA),
                    ("3. Bir anahtar oluşturun: ad olarak “esselam” yazıp oluşturun, çıkan anahtarı kopyalayın.",
                     "Anahtar al", bilge.ANAHTAR_SAYFASI),
                ]
                for i, (metin, dugme_adi, adres) in enumerate(adimlar):
                    izgara.attach(yazi(metin), 0, i, 1, 1)
                    dugme = Gtk.Button(label=dugme_adi)
                    dugme.connect("clicked", lambda _b, a=adres: ac(a))
                    izgara.attach(dugme, 1, i, 1, 1)
                kutu.add(izgara)
                kutu.add(yazi("4. Anahtarı buraya yapıştırıp “Kur”a basın. Yaklaşık 3 GB iner; internet hızına göre "
                              "birkaç dakika ile yarım saat sürebilir."))
                satir = Gtk.Box(spacing=8)
                giris = Gtk.Entry(visibility=False, placeholder_text="hf_… ile başlayan anahtar", hexpand=True)
                giris.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
                giris.connect("icon-press", lambda g, *_: g.set_visibility(not g.get_visibility()))
                kur = Gtk.Button(label="Kur")
                satir.add(giris)
                satir.add(kur)
                kutu.add(satir)
                cubuk = Gtk.ProgressBar(show_text=True, no_show_all=True)
                kutu.add(cubuk)
                durum = yazi("")
                kutu.add(durum)
                kutu.add(yazi("Anahtar yalnızca indirirken kullanılır, hiçbir yere kaydedilmez.", kucuk=True))
                acik = {"pencere": True}
                d.connect("destroy", lambda *_: acik.update(pencere=False))

                def kur_tik(_b):
                    anahtar = giris.get_text().strip()
                    if not anahtar.startswith("hf_"):
                        durum.set_markup("<b>Anahtar “hf_” ile başlamalı. 3. adımdaki sayfadan kopyalayıp yapıştırın.</b>")
                        return
                    kur.set_sensitive(False)
                    giris.set_sensitive(False)
                    cubuk.show()

                    def ilerleme(oran, metin):
                        def guncelle():
                            if acik["pencere"]:
                                cubuk.set_fraction(oran)
                                cubuk.set_text(f"%{int(oran * 100)}")
                                durum.set_text(metin)
                            return False
                        GLib.idle_add(guncelle)

                    def isle():
                        try:
                            bilge.kur(anahtar, ilerleme)
                            hata = None
                        except bilge.KurulumHatasi as h:
                            hata = str(h)
                        except Exception as h:
                            hata = f"Beklenmeyen bir sorun: {h}"

                        def bitti():
                            if hata:
                                gunluk(f"Bilge kurulamadı: {hata}")
                                if acik["pencere"]:
                                    durum.set_markup(f"<b>{GLib.markup_escape_text(hata)}</b>")
                                    kur.set_sensitive(True)
                                    giris.set_sensitive(True)
                                return False
                            gunluk("Bilge kuruldu")
                            self.ayar["bilge"] = True
                            ayarlar.kaydet(self.ayar)
                            bilge.arka_planda_hazirla(komutlar.bilge_kalip_listesi())
                            if acik["pencere"]:
                                durum.set_markup("<b>Bilge hazır. Esselam artık zorlandığında Bilge'ye soracak. "
                                                 "İlk birkaç dakika komutlarını Bilge'ye tanıtıyor.</b>")
                            self.konus("Bilge hazır. Artık sizi daha iyi anlayacağım.")
                            self.pencere.queue_draw()
                            return False
                        GLib.idle_add(bitti)
                    threading.Thread(target=isle, daemon=True).start()
                kur.connect("clicked", kur_tik)
                giris.connect("activate", kur_tik)

            # Bilge kullanım koşulları (madde 9) ve lisansı (madde 2-3): kullanıcıya bildirilmesi gerekenler
            kutu.add(yazi("Bilge bir yapay zekâ modelidir, insan değildir. Önerileri yanlış, eksik ya da güncel olmayabilir; "
                          "siyasi ve tarihî konularda kesin bilgi sayılmaz, uzman görüşünün yerini tutmaz. Esselam bağımsız "
                          "bir projedir; TÜBİTAK ya da TÜBİTAK BİLGEM tarafından onaylanmış veya desteklenmiş değildir. "
                          "Kullanım kısıtlamaları lisansta ve kullanım koşullarında yazılıdır."))
            bag = Gtk.LinkButton(uri=bilge.LISANS, label="Built with Bilge — bilge.gov.tr/license", halign=Gtk.Align.START)
            kutu.add(bag)
            kosul = Gtk.LinkButton(uri=bilge.KOSULLAR, label="Kullanım koşulları — bilge.gov.tr/terms-of-use",
                                   halign=Gtk.Align.START)
            kutu.add(kosul)
            d.show_all()
            d.run()
            d.destroy()
            self.pencere.queue_draw()

        @staticmethod
        def _otomatik_simge(adres):
            """Uygulamanın kendi simgesi; site için daha önce indirilmiş simge, yoksa baş harf."""
            if adres.startswith("uygulama:"):
                return adres
            import urllib.parse
            site = urllib.parse.urlparse(adres if "://" in adres else "https://" + adres).netloc
            dosya = ayarlar.AYAR_DOSYASI.parent / "simgeler" / (re.sub(r"[^\w.-]", "_", site) + ".png")
            return f"dosya:{dosya}" if site and dosya.exists() else "harf"

        def _site_simgeleri(self, liste):
            """Seçilen sitelerin kendi simgelerini arka planda indirir (yalnız o sitelere bağlanır)."""
            import yetenekler
            for i, adres in liste:
                try:
                    yol = yetenekler.site_simgesi(adres)
                except Exception:
                    yol = None
                if yol:
                    def uygula(i=i, adres=adres, yol=yol):
                        k = self.ayar["kisayollar"][i]
                        if k.get("adres") == adres:
                            k["simge"] = "dosya:" + yol
                            ayarlar.kaydet(self.ayar)
                            yildiz.resim_unut()
                            self.pencere.queue_draw()
                    GLib.idle_add(uygula)

        def ayar_degistir(self, anahtar):
            if anahtar == "kisayollar":
                self.kisayollari_duzenle()
                return
            if anahtar == "ogrenme":
                self.ogrenme_duzenle()
                return
            if anahtar == "bilge":
                self.bilge_penceresi()
                return
            if anahtar == "ad":
                ad = self._ad_sor("Size nasıl hitap edeyim?")
                if ad:
                    self.ayar["ad"] = ad
                    ayarlar.kaydet(self.ayar)
                return
            if anahtar == "ses":
                self._ses_degistir()
                return
            self.ayar[anahtar] = not self.ayar.get(anahtar, anahtar in ("gelismis_anlama", "film_akilli"))
            ayarlar.kaydet(self.ayar)
            if anahtar == "gelismis_anlama" and getattr(self, "dinleyici", None):
                self.dinleyici.gelismis = self.ayar[anahtar]
                if self.ayar[anahtar] and not ayarlar.whisper_yolu().exists():
                    threading.Thread(target=self._whisper_indir, daemon=True).start()
            self.pencere.queue_draw()

        def _ses_degistir(self):
            kodlar = list(ayarlar.SES_SECENEKLERI)
            yeni = kodlar[(kodlar.index(self.ayar["ses"]) + 1) % len(kodlar)]
            self.ayar["ses"] = yeni
            ayarlar.kaydet(self.ayar)
            self.pencere.queue_draw()
            ornek = f"Merhaba{self._hitap()}. Bu sesi beğendiniz mi?"

            def hazirla():
                if not ayarlar.ses_hazir(yeni):
                    GLib.idle_add(self.pencere.durum_yaz, "Yeni ses indiriliyor (yaklaşık 60 MB)…")
                    try:
                        ayarlar.ses_indir(yeni)
                    except Exception as hata:
                        GLib.idle_add(self.pencere.durum_yaz, f"Ses indirilemedi: {hata}")
                        return
                if self.ayar["ses"] != yeni:      # bu arada başka sese geçildi
                    return
                self.konusucu.ses_degistir(yeni)
                GLib.idle_add(self.konus, ornek)
            threading.Thread(target=hazirla, daemon=True).start()

        def _ad_sor(self, baslik):
            pencere = Gtk.Dialog(title=baslik, transient_for=self.pencere, modal=True)
            pencere.add_buttons("Vazgeç", Gtk.ResponseType.CANCEL, "Kaydet", Gtk.ResponseType.OK)
            giris = Gtk.Entry(text=self.ayar.get("ad", ""), activates_default=True)
            pencere.set_default_response(Gtk.ResponseType.OK)
            kutu = pencere.get_content_area()
            kutu.set_spacing(8)
            kutu.set_border_width(12)
            kutu.add(Gtk.Label(label="Örneğin: Süleyman Bey, Ayşe Hanım ya da sadece adınız"))
            kutu.add(giris)
            pencere.show_all()
            cevap = pencere.run()
            ad = giris.get_text().strip()
            pencere.destroy()
            self.pencere.queue_draw()
            return ad if cevap == Gtk.ResponseType.OK and ad else None

        def kapat(self):
            if self.dinleyici:
                self.dinleyici.durdur()
            try:
                import bilge
                bilge.GOMUCU.kapat()
            except Exception:
                pass
            with self._kis_kilit:
                eski, self._kisik = self._kisik, None
            if eski:
                import yetenekler
                yetenekler.sesleri_geri_ver(eski)

    class Uygulama(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="org.pardus.esselam")
            self.asistan = None

        def do_activate(self):
            if self.asistan:                     # ikinci kez açılırsa öne getir
                self.asistan.pencere.deiconify()
                self.asistan.pencere.present()
                return
            self.asistan = Asistan(self)

        def do_shutdown(self):
            if self.asistan:
                self.asistan.kapat()
            Gtk.Application.do_shutdown(self)

    GLib.set_prgname("esselam")
    return Uygulama().run([sys.argv[0]])


def simge_kaydet(yol, boyut=256):
    import cairo
    import yildiz
    yuzey = cairo.ImageSurface(cairo.FORMAT_ARGB32, boyut, boyut)
    yildiz.simge_ciz(cairo.Context(yuzey), boyut)
    yuzey.write_to_png(yol)


def dene(metin):
    import komutlar
    ayar = ayarlar.yukle()
    cevap = komutlar.anla_coklu(metin, ayar)
    print(f"Söylenen: {metin}\nCevap   : {cevap.soz}\nEylem   : {'var' if cevap.eylem else 'yok'}"
          f"{' (onay ister)' if cevap.onay else ''}{' (kapan)' if cevap.kapan else ''}"
          f"{' (gizlen)' if cevap.gizlen else ''}")
    return cevap


def alarm(mesaj):
    """Zamanı gelen alarmı çalar ve mesajı seçili sesle okur (Esselam kapalı olsa da)."""
    import ajanda
    from ses import Konusucu
    ayar = ayarlar.yukle()
    konusucu = None
    if ayar.get("sesli_cevap", True) and ayarlar.ses_hazir(ayar["ses"]):
        konusucu = Konusucu(ayar["ses"])

    def konus(soz):
        if konusucu:
            bitti = threading.Event()
            konusucu.konus(soz, bitti.set)
            bitti.wait(30)
    ajanda.alarm_cal(mesaj, ayar.get("ad", ""), konus)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--alarm":
        alarm(" ".join(sys.argv[2:]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "--tekrar":
        import zamanli
        zamanli.tekrar_calistir(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "--namaz-planla":
        import zamanli
        zamanli.namaz_planla()
    elif len(sys.argv) >= 4 and sys.argv[1] == "--namaz":
        import zamanli
        zamanli.namaz_bildir(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 3 and sys.argv[1] == "--simge":
        simge_kaydet(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 256)
    elif len(sys.argv) >= 3 and sys.argv[1] == "--dene":
        dene(" ".join(sys.argv[2:]))
    else:
        sys.exit(calistir())
