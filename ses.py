"""Esselam — mikrofon dinleme (Vosk) ve sesli konuşma (Piper). Hepsi internetsiz, bilgisayarın içinde.

Asistan yalnızca "Esselam" sözüyle başlayan cümlelere tepki verir:
  "Esselam, Google'a gir, sonra YouTube'a gir"   -> uyanır ve komutu hemen yapar
  "Esselam"                                       -> "Buyurun" der, sonraki cümleyi bekler
Esselam denmeyen konuşmalar hiçbir yere gönderilmez, ekrana da yazılmaz; yok sayılır.
"""
import json
import os
import unicodedata
import queue
import re
import subprocess
import tempfile
import threading
import time
import wave

import ayarlar

ORNEK_HIZI = 16000


def _gunluk(satir):
    try:
        import esselam
        esselam.gunluk(satir)
    except Exception:
        pass


def _json(yazi):
    """Vosk sonucunu okur. Türkçe sistem ayarında Vosk ondalıkları virgülle yazabilir
    ("conf" : 0,95); bu geçersiz JSON'u da düzeltir."""
    try:
        return json.loads(yazi)
    except ValueError:
        return json.loads(re.sub(r"(\d),(\d)", r"\1.\2", yazi))


UYANMA_EKI = ("aleyküm", "selam", "es", "e", "eser", "pes")


def _uyanma_yeri(kelimeler):
    """'Esselam' sözünden sonraki ilk kelimenin sırası; Esselam yoksa None.
    Küçük model 'Esselam'ı 'es selam', 'selam', 'eser selam', 'selamünaleyküm' gibi duyabilir."""
    for i, k in enumerate(kelimeler):
        if "selam" in k or (k == "aleyküm" and i > 0):
            j = i + 1
            while j < len(kelimeler) and kelimeler[j] in UYANMA_EKI:
                j += 1
            return j
    return None


KATI_ONCE = ("es", "e", "eser", "pes", "is", "eş", "ey", "hey")


def _kati_uyanma_yeri(kelimeler):
    """Film çalarken: yalnızca cümlenin başındaki gerçek 'Esselam' sayılır (filmdeki 'selam'lar değil)."""
    for i, k in enumerate(kelimeler[:3]):
        if "selam" not in k:
            continue
        if k.startswith(("essel", "esel", "issel", "isel", "eşsel")) or (i > 0 and kelimeler[i - 1] in KATI_ONCE):
            j = i + 1
            while j < len(kelimeler) and kelimeler[j] in UYANMA_EKI:
                j += 1
            return j
    return None


KATI_KISMI = re.compile(r"(?:^|\s)(?:(?:es|e|eser|pes|is|eş|ey|hey) selam|[ei]ş?s+el?selam|[ei]s+elam|essel)")


def uyanma_ayir(metin):
    """'... es selam google gir' -> (True, 'google gir')."""
    kelimeler = metin.split()
    j = _uyanma_yeri(kelimeler)
    return (False, metin) if j is None else (True, " ".join(kelimeler[j:]))


def uyanma_ayir_sozcuk(sozcukler, kati=False):
    """Aynısı, zamanlı sözcük listesi için: (uyandı mı, kalan sözcükler)."""
    kelimeler = [s["word"] for s in sozcukler]
    j = _kati_uyanma_yeri(kelimeler) if kati else _uyanma_yeri(kelimeler)
    return (False, sozcukler) if j is None else (True, sozcukler[j:])


def metin(sozcukler):
    return " ".join(s["word"] for s in sozcukler)


_KUME = []


def _kalip_kumesi():
    if not _KUME:
        from komutlar import komut_kaliplari
        _KUME.append(set(komut_kaliplari()))
    return _KUME[0]


def sec(serbest, kalip):
    """İki tanımayı sözcük sözcük birleştirir.

    serbest: her şeyi yazabilen ama sık yanılan tanıyıcı (video adları, isimler için gerekli)
    kalip  : yalnızca bilinen komut kelimelerini yazabilen, onlarda çok isabetli tanıyıcı
    Aynı anda söylenmiş iki sözcük çelişirse: kalıplı tanıyıcı çok eminse ve serbest
    tanıyıcı emin değilse kalıptakini al; yoksa serbest olanı koru (kalıplı tanıyıcı
    bilmediği kelimenin yerine uydurma bir komut kelimesi koyabilir).
    """
    from komutlar import DOLGU, benzer, sadelestir
    kalip = [k for k in kalip if k["word"] != "[unk]"]
    yazi = metin(serbest)
    if not kalip or "benim ad" in yazi or re.search(r"\bad[ıi]m", yazi):
        return yazi
    # Kalıplı tanıyıcı tam bir komut cümlesi duyduysa ("google'a gir") ve serbest tanıyıcı kısa,
    # emin olmadığı bir şey yazdıysa ("bu odaya gir"), komut cümlesine güven.
    kalip_yazi = metin(kalip)
    if kalip_yazi in _kalip_kumesi() and len(serbest) <= 4 and \
            sum(f["conf"] for f in serbest) / len(serbest) < 0.85 and \
            not any(len(f["word"]) >= 8 and f["conf"] >= 0.8 for f in serbest):
        return kalip_yazi
    sil, ekle = set(), []
    for k in kalip:
        ortak = [i for i, f in enumerate(serbest)
                 if f["start"] < k["end"] - 0.03 and k["start"] < f["end"] - 0.03]
        if any(benzer(sadelestir(serbest[i]["word"]) or serbest[i]["word"], k["word"], 0.7) for i in ortak):
            continue                                    # ikisi aynı şeyi duymuş
        if any(len(serbest[i]["word"]) >= 8 and serbest[i]["conf"] >= 0.5 for i in ortak):
            continue                                    # uzun bir kelime uydurulmaz: serbest doğru
        guven = sum(serbest[i]["conf"] for i in ortak) / len(ortak) if ortak else 0.0
        # serbest tanıyıcı burada yalnızca "bu", "o", "ve" gibi dolgu kelimeleri duyduysa
        dolgu = bool(ortak) and all(serbest[i]["word"] in DOLGU or len(serbest[i]["word"]) <= 2
                                    for i in ortak)
        if (k["conf"] >= 0.95 and guven < 0.85) or (k["conf"] >= 0.9 and guven < 0.8) or \
                (k["conf"] >= 0.7 and guven < 0.5) or (dolgu and len(k["word"]) >= 4 and k["conf"] >= 0.6):
            sil.update(ortak)
            ekle.append(k)
    sonuc = [f for i, f in enumerate(serbest) if i not in sil] + ekle
    return metin(sorted(sonuc, key=lambda s: s["start"]))


def _kayit_baslat():
    """Mikrofonu 16 kHz, tek kanal, 16 bit ham ses olarak açar."""
    denemeler = [
        ["parecord", "--raw", "--format=s16le", f"--rate={ORNEK_HIZI}", "--channels=1",
         "--latency-msec=100"],
        ["pw-record", "--rate", str(ORNEK_HIZI), "--channels", "1", "--format", "s16", "-"],
        ["arecord", "-q", "-f", "S16_LE", "-r", str(ORNEK_HIZI), "-c", "1", "-t", "raw"],
    ]
    for komut in denemeler:
        try:
            return subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            continue
    raise RuntimeError("Mikrofon kayıt aracı bulunamadı (parecord / pw-record / arecord).")


def kaliplar_json(model, kaliplar):
    """Ses modelinin sözlüğünde olmayan kelime içeren kalıpları atar
    (Vosk onları sessizce bozar, yanlış tanımaya yol açar)."""
    temiz = [k for k in kaliplar
             if k == "[unk]" or all(model.vosk_model_find_word(w) >= 0 for w in k.split())]
    return json.dumps(temiz, ensure_ascii=False)


class Cozumleyici:
    """Mikrofondan gelen 0,1 saniyelik parçaları yazıya çevirir.

    İşlemciyi yormamak için:
      * Sessizlikte (kimse konuşmazken) hiçbir çözümleme yapılmaz; sadece ses seviyesine bakılır.
      * Konuşma başlayınca yalnızca serbest tanıyıcı çalışır.
      * Komut kalıplı (isabetli) tanıyıcı, cümle bitince ve yalnızca gerekiyorsa
        o cümlenin kaydı üzerinde bir kez çalıştırılır.
    Döndürdüğü olaylar: ("kismi", metin) ve ("tam", serbest_sozcukler, kalip_fonksiyonu).
    """
    ON_KAYIT = 4          # konuşma başlamadan önceki 0,4 saniyeyi de al (ilk hece kaçmasın)
    SUSMA = 9             # 0,9 saniye sessizlik = cümle bitti
    EN_UZUN = 150         # 15 saniyeden uzun cümleyi kes

    def __init__(self, model, kaliplar_json):
        from vosk import KaldiRecognizer
        self._model, self._kaliplar = model, kaliplar_json
        self.tam = KaldiRecognizer(model, ORNEK_HIZI)
        self.tam.SetWords(True)
        self._kalip = None                        # ilk gerektiğinde kurulur
        self.taban = 150.0                        # ortam gürültüsü seviyesi (kendini ayarlar)
        self.konusuyor = False
        self._once = []
        self._cumle = []
        self._parcalar = []                       # Vosk'un cümle ortasında böldüğü parçalar
        self._sessiz = 0

    def sifirla(self):
        self.tam.Reset()
        self.konusuyor = False
        self._once, self._cumle, self._parcalar, self._sessiz = [], [], [], 0

    def _seviye(self, veri):
        import numpy as np
        x = np.frombuffer(veri, dtype=np.int16).astype(np.float32)
        return float(np.sqrt((x * x).mean())) if len(x) else 0.0

    def kalip_coz(self, ses):
        """Komut kalıplı tanıyıcıyı bir cümlenin kaydı üzerinde çalıştırır."""
        from vosk import KaldiRecognizer
        if self._kalip is None:
            self._kalip = KaldiRecognizer(self._model, ORNEK_HIZI, self._kaliplar)
            self._kalip.SetWords(True)
        self._kalip.Reset()
        sozcukler = []
        for i in range(0, len(ses), 16000):
            if self._kalip.AcceptWaveform(ses[i:i + 16000]):
                sozcukler += _json(self._kalip.Result()).get("result", [])
        return sozcukler + _json(self._kalip.FinalResult()).get("result", [])

    def besle(self, veri):
        seviye = self._seviye(veri)
        esik = max(self.taban * 2.8, 260.0)
        ses_var = seviye > esik
        if not self.konusuyor:
            # gürültü tabanını yavaşça izle (fan, buzdolabı sesi vb.)
            self.taban = 0.95 * self.taban + 0.05 * min(seviye, self.taban * 2 + 50)
            self._once = (self._once + [veri])[-self.ON_KAYIT:]
            if not ses_var:
                return []
            self.konusuyor, self._sessiz = True, 0
            self._cumle = self._once[:-1]
            self.tam.AcceptWaveform(b"".join(self._cumle))
        self._cumle.append(veri)
        self._sessiz = 0 if ses_var else self._sessiz + 1
        if self.tam.AcceptWaveform(veri):
            # Vosk kısa bir duraklamada cümleyi bitmiş sandı; konuşma sürüyorsa parçayı sakla
            self._parcalar += _json(self.tam.Result()).get("result", [])
        if self._sessiz < self.SUSMA and len(self._cumle) < self.EN_UZUN:
            kismi = _json(self.tam.PartialResult()).get("partial", "")
            return [("kismi", " ".join([metin(self._parcalar), kismi]).strip())]
        serbest = self._parcalar + _json(self.tam.FinalResult()).get("result", [])
        ses = b"".join(self._cumle)
        self.sifirla()
        return [("tam", serbest, lambda: self.kalip_coz(ses), ses)]


def cumle_coz(serbest, kalip, mod, ham=False, kati=False):
    """Bir cümlenin iki tanımasından komutu çıkarır.

    serbest: zamanlı sözcük listesi; kalip: kalıplı tanımayı çalıştıran fonksiyon.
    mod "uyku": Esselam denmediyse None döner (yok sayılır).
    Dönüş: None (yok say) | "" (sadece Esselam dendi) | komut metni
    """
    uyandi, serbest_kalan = uyanma_ayir_sozcuk(serbest, kati=kati and mod == "uyku")
    if mod == "uyku":
        if not uyandi and kati:
            return None                       # film çalarken tahmin yürütme: Esselam açıkça duyulmalı
        if not uyandi:
            # serbest tanıma "Esselam"ı kaçırmış olabilir; kısa cümlelerde kalıplı tanımaya sor
            from komutlar import benzer
            if not serbest or (len(serbest) > 6 and not any(
                    f["word"].startswith("es") or benzer(f["word"], "selam", 0.55)
                    for f in serbest[:3])):
                return None
            uyandi_k, kalip_kalan = uyanma_ayir_sozcuk(kalip())
            if not uyandi_k:
                return None
            # Esselam'ın serbest tanımadaki karşılığını at
            bas = kalip_kalan[0]["start"] if kalip_kalan else 1e9
            serbest_kalan = [f for f in serbest if f["start"] >= bas - 0.05]
            return sec(serbest_kalan, kalip_kalan) if kalip_kalan else ""
    elif ham:
        return metin(serbest_kalan)
    if not serbest_kalan:
        return ""
    bas = serbest_kalan[0]["start"] - 0.15
    return sec(serbest_kalan, [k for k in uyanma_ayir_sozcuk(kalip())[1] if k["start"] >= bas])


UYANMA_DESENI = re.compile(r"^\W*(?:(?:[eiı]s?|eş|ey)?\s*-?\s*sel[aâ]m\w*|selamün\w*|aleyküm\w*)[\s,.!-]*",
                           re.IGNORECASE)


def whisper_temizle(metin, uyandirma=True):
    """Whisper çıktısını komut yorumlayıcısına uygun hale getirir."""
    metin = metin.replace("İ", "i").strip()
    if uyandirma:
        for _ in range(2):
            metin = UYANMA_DESENI.sub("", metin, count=1)
    metin = re.sub(r"(\d+),5\b", r"\1 buçuk", metin)          # "1,5 saat" -> "1 buçuk saat"
    metin = re.sub(r"[\[(][^\])]*[\])]", " ", metin)             # "[Müzik]" gibi notlar
    return re.sub(r"\s+", " ", metin).strip(" .,!?")


def _latin_mi(ch):
    if ch.isascii() or not ch.isalpha():
        return True
    try:
        return unicodedata.name(ch).startswith("LATIN")
    except ValueError:
        return False


def turkce_okunur(metin):
    """Konuşma motoruna yalnızca Latin harfli yazı gider: Japonca, Rusça, Arapça gibi başka alfabelerdeki
    kısımlar atlanır (motor onlarla karşılaşınca çöküp Esselam'ı kapatıyordu). Latin harfli yabancı
    kelimeler Türkçe gibi okunur."""
    metin = "".join(ch if _latin_mi(ch) else " " for ch in metin)
    metin = re.sub(r"\(\s*\)|\[\s*\]|「\s*」", " ", metin)
    metin = re.sub(r"[ \t]+", " ", metin).strip()
    return metin if re.search(r"\w", metin) else ""


def whisper_temiz_mi(metin, model, esik=0.5):
    """Whisper'ın duyduğu kelimelerin en az yarısı gerçek Türkçe kelime mi? (ses modelinin sözlüğüne göre)
    Gürültüde Whisper 'hafaya', 'satsana' gibi uydurma kelimeler üretebilir.
    Eşik ölçüldü (40 gürültülü cümle, Whisper small): yarıdan azı gerçekse Whisper tamamen uydurmuş oluyor;
    yarı ve üstündeyse Whisper hafif modelden daha doğru. 0,85 → %29,9 hata, 0,5 → %25 hata."""
    if model is None:
        return True
    from komutlar import kucult
    kelimeler = [w for w in re.findall(r"[\w']+", kucult(metin)) if not w.isdigit()]
    if not kelimeler:
        return False
    try:
        from komutlar import uygulama_adlari
        from komutlar import uygulama_kelimesi_mi
        uyg = {x for ad in uygulama_adlari() for x in re.findall(r"\w+", ad)}
    except Exception:
        uyg, uygulama_kelimesi_mi = set(), (lambda w: False)
    def gecerli(w):
        govde = re.sub(r"^\d+'?", "", w)
        return (not govde or w.split("'")[0] in uyg or uygulama_kelimesi_mi(w.split("'")[0]) or model.vosk_model_find_word(w) >= 0 or
                model.vosk_model_find_word(w.replace("'", "")) >= 0 or
                model.vosk_model_find_word(w.split("'")[0]) >= 0)
    return sum(1 for w in kelimeler if gecerli(w)) / len(kelimeler) >= esik


class Anlayici:
    """Whisper (whisper.cpp) ile cümle çözümü. Yalnızca komut cümlesinde çalışır;
    5 dakika kullanılmazsa bellekten atılır."""
    BOSTA_BOSALT = 300
    IPUCU = ("Esselam, YouTube'a gir, Google'a gir, Chrome, Instagram, WhatsApp, e-Devlet, Diyanet, "
             "Millet Kütüphanesi, Bilge, Abdülhamid, masaüstünü getir, öne getir, alarm kur, hatırlat, toplantı, "
             "pencereleri değiştir, sekmeyi kapat, sayfayı yenile, şunu yaz, seçili yazıyı oku, alışveriş listesi, "
             "kıble, kronometre, ne demek, haberleri oku, film modu, dediğimde, sesimi tanı, yanlış anladın.")

    def __init__(self):
        self._model = None
        self._son = 0.0
        self._kilit = threading.Lock()
        threading.Thread(target=self._bosalt, daemon=True).start()

    @staticmethod
    def kullanilabilir():
        if not ayarlar.whisper_yolu().exists():
            return False
        try:
            import pywhispercpp  # noqa: F401
            return True
        except ImportError:
            return False

    def coz(self, ses_bytes):
        import os

        import numpy as np
        with self._kilit:
            if self._model is None:
                from pywhispercpp.model import Model
                self._model = Model(str(ayarlar.whisper_yolu()),
                                    n_threads=max(1, min(4, (os.cpu_count() or 2) - 1)), language="tr",
                                    print_progress=False, print_realtime=False,
                                    redirect_whispercpp_logs_to=None)
            self._son = time.time()
            x = np.frombuffer(ses_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            parcalar = self._model.transcribe(x, initial_prompt=self._ipucu())
            return " ".join(p.text for p in parcalar).strip()

    def _ipucu(self):
        """Sabit ipucu + bu bilgisayardaki kişisel uygulamaların adları (bir kez hesaplanır)."""
        if getattr(self, "_ipucu_metni", None) is None:
            try:
                from komutlar import ozel_uygulama_adlari
                adlar = ", ".join(ozel_uygulama_adlari())
            except Exception:
                adlar = ""
            self._ipucu_metni = self.IPUCU + (f" Uygulamalar: {adlar}." if adlar else "")
        return self._ipucu_metni

    def _bosalt(self):
        while True:
            time.sleep(60)
            with self._kilit:
                if self._model is not None and time.time() - self._son > self.BOSTA_BOSALT:
                    self._model = None


class Dinleyici(threading.Thread):
    """Arka planda mikrofonu dinler.

    uyku  : yalnızca "Esselam" ile başlayan cümleleri dikkate alır
    komut : "Esselam" demeye gerek kalmadan bir sonraki cümleyi alır
            (cama dokununca, "Esselam" deyip durunca ya da asistan bir soru sorunca)
    """

    def __init__(self, uyaniyor, uyandi, yazi, komut, durum):
        super().__init__(daemon=True)
        self.uyaniyor, self.uyandi, self.yazi, self.komut, self.durum = uyaniyor, uyandi, yazi, komut, durum
        self.mod = "uyku"
        self.sustur = False          # asistan konuşurken kendini duymasın
        self.ham = False             # True: kalıp eşleştirmesi yapma (isim sorarken)
        self._komut_bitis = 0.0
        self._buyurun = False        # "Esselam" dendi, devamı geliyor mu diye kısa bekleme
        self.gelismis = True         # Whisper ile ikinci dinleme (ayarlardan kapatılabilir)
        self.film = False            # film/video çalıyor: daha seçici uyan
        self.sus_dendi = None        # asistan konuşurken "sus" denirse çağrılır
        self.konusulan = ""          # asistanın o an okuduğu metin (kendi sesini "sus" sanmasın)
        self._sus_tanima = None
        self._sus_say = 0
        self._anlayici = None
        self._model = None
        self._calis = True
        self._istek = queue.Queue()
        self.hazir = threading.Event()

    # Arayüzden çağrılır
    def komut_dinle(self, sure=8.0):
        self._istek.put(("komut", sure))

    def uyut(self):
        self._istek.put(("uyku", 0))

    def durdur(self):
        self._calis = False

    def _iki_dinleme(self, metin, ses_kaydi, mod):
        """Hafif modelin duyduğu (metin) + Whisper'ın duyduğu. Dönüş: (birincil, alternatif)."""
        if not self.gelismis:
            return metin, None
        if not self.ham:
            # Hafif model cümleyi bilinen bir komut olarak birebir duyduysa ("saat kaç", "youtube aç")
            # Whisper'ı hiç bekletme: cevap anında gelsin. Whisper yalnızca serbest cümlelerde çalışır.
            from komutlar import sadelestir
            if sadelestir(metin) in _kalip_kumesi() and len(metin.split()) <= 6:
                return metin, None
        if self._anlayici is None:
            self._anlayici = Anlayici() if Anlayici.kullanilabilir() else False
        if not self._anlayici:
            return metin, None
        try:
            self.durum("anlıyor")
            duyulan = whisper_temizle(self._anlayici.coz(ses_kaydi), uyandirma=(mod == "uyku"))
        except Exception as hata:
            print("Gelişmiş anlama hatası:", hata)
            _gunluk(f"gelişmiş anlama hatası: {hata!r}")
            return metin, None
        if not duyulan:
            return metin, None
        if self.ham:                       # isim sorarken Whisper isimleri çok daha iyi duyar
            return duyulan, metin
        if whisper_temiz_mi(duyulan, self._model):
            self.yazi(duyulan, True)
            return duyulan, metin
        return metin, duyulan              # Whisper uydurma kelimeler duymuş: önce hafif modele güven

    SUS_SOZ = ("sus", "yeter", "susun", "sussana")

    def sus_mu(self, yazi):
        """Serbest tanımanın duyduğu yazıda kullanıcı 'sus' / 'yeter' / 'tamam tamam' dedi mi?
        Esselam'ın o an okuduğu metinde geçen sözcükler sayılmaz (kendi sesini duymasın)."""
        from komutlar import kucult
        okunan = " ".join(re.findall(r"\w+", kucult(self.konusulan or "")))
        yasak = set(okunan.split())
        son = yazi.split()[-4:]
        if any(w in self.SUS_SOZ and w not in yasak for w in son):
            return True
        son_yazi = " ".join(son)
        return any(x in son_yazi and x not in okunan for x in ("tamam tamam", "sesini kes", "kes sesini"))

    def _sus_dinle(self, model, veri):
        """Asistan konuşurken 'sus' denip denmediğine bakar (konuşmayı kesmek için).
        Küçük bir sözcük listesiyle dinlemek Esselam'ın kendi sesini 'sus' sandırıyor; bu yüzden serbest
        tanıma kullanılır ve söz kısa bir an üst üste duyulunca kesilir."""
        from vosk import KaldiRecognizer
        if self._sus_tanima is None:
            self._sus_tanima = KaldiRecognizer(model, ORNEK_HIZI)
        if self._sus_tanima.AcceptWaveform(veri):
            yazi = _json(self._sus_tanima.Result()).get("text", "")
            sayac_artir = 2                                 # tam sonuç: hemen karar ver
        else:
            yazi = _json(self._sus_tanima.PartialResult()).get("partial", "")
            sayac_artir = 1
        if yazi and self.sus_mu(yazi):
            self._sus_say += sayac_artir
            if self._sus_say >= 2:
                self._sus_say = 0
                self._sus_tanima.Reset()
                self.sus_dendi()
        else:
            self._sus_say = 0

    def run(self):
        import locale
        locale.setlocale(locale.LC_NUMERIC, "C")    # Vosk ondalıkları noktayla yazsın
        from vosk import Model, SetLogLevel

        from komutlar import komut_kaliplari
        SetLogLevel(-1)
        model = Model(str(ayarlar.vosk_yolu()))
        self._model = model
        coz = Cozumleyici(model, kaliplar_json(model, komut_kaliplari()))
        kayit = _kayit_baslat()
        self.hazir.set()
        self.durum("uyku")
        sessiz = False
        uyaniyor = False
        try:
            while self._calis:
                while not self._istek.empty():
                    istek, sure = self._istek.get()
                    coz.sifirla()
                    self._buyurun = False
                    if istek == "komut":
                        self.mod = "komut"
                        self._komut_bitis = time.time() + sure
                        self.durum("dinliyor")
                    else:
                        self.mod = "uyku"
                        self.durum("uyku")

                veri = kayit.stdout.read(3200)  # 0,1 saniye
                if not veri:
                    break
                if self.sustur or self.mod == "bekle":
                    if self.sustur and self.sus_dendi:
                        if not sessiz and self._sus_tanima:
                            self._sus_tanima.Reset()
                            self._sus_say = 0
                        self._sus_dinle(model, veri)
                    sessiz = True
                    continue
                if sessiz:            # konuşma bitti, eski sesleri unut
                    sessiz = False
                    coz.sifirla()

                for olay in coz.besle(veri):
                    if olay[0] == "kismi":
                        kismi = olay[1]
                        if self.mod == "komut":
                            if kismi:
                                self._komut_bitis = max(self._komut_bitis, time.time() + 2.5)
                                if not self._buyurun:
                                    self.yazi(uyanma_ayir(kismi)[1], False)
                        elif not uyaniyor and "selam" in kismi and (not self.film or KATI_KISMI.search(kismi)):
                            uyaniyor = True
                            self.uyaniyor()           # yıldız parlasın, devamını dinliyoruz
                        continue
                    parliyor, uyaniyor = uyaniyor, False
                    _, serbest, kalip, ses_kaydi = olay
                    mod = self.mod
                    metin = cumle_coz(serbest, kalip, mod, self.ham, kati=self.film)
                    if metin is None:                 # Esselam denmedi: yok say
                        if parliyor:
                            self.durum("uyku")
                        continue
                    if mod == "uyku" and not metin.strip():
                        # Yalnız "Esselam" dendi. İnsanlar çoğu zaman burada bir an durur;
                        # komut hemen gelirse onu al, gelmezse "Buyurun" de.
                        self.mod, self._buyurun = "komut", True
                        self._komut_bitis = time.time() + 1.3
                        self.uyaniyor()
                    elif metin.strip():
                        self.mod, self._buyurun = "bekle", False
                        self.yazi(metin, True)
                        self.komut(*self._iki_dinleme(metin, ses_kaydi, mod))

                if self.mod == "komut" and not coz.konusuyor and time.time() > self._komut_bitis:
                    coz.sifirla()
                    if self._buyurun:
                        self.mod, self._buyurun = "bekle", False
                        self.uyandi()                 # "Buyurun" deyip dinleyecek
                    else:
                        self.mod = "uyku"
                        self.durum("uyku")
        finally:
            kayit.terminate()


def _piper_yukle(yol):
    """Piper sesini az işlemci kullanacak şekilde yükler: en fazla 4 çekirdek ve
    iş bitince boşta dönmeyen (spinning yapmayan) iş parçacıkları."""
    import os

    import onnxruntime
    from piper import PiperVoice
    asil = onnxruntime.SessionOptions

    def hafif():
        ayar = asil()
        ayar.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) - 1))
        ayar.inter_op_num_threads = 1
        ayar.add_session_config_entry("session.intra_op.allow_spinning", "0")
        ayar.add_session_config_entry("session.inter_op.allow_spinning", "0")
        return ayar
    onnxruntime.SessionOptions = hafif
    try:
        return PiperVoice.load(str(yol))
    finally:
        onnxruntime.SessionOptions = asil


class Konusucu:
    """Metni Türkçe sese çevirip hoparlörden çalar (Piper, internetsiz).

    Ses modeli ilk konuşmada belleğe yüklenir; uzun süre konuşulmazsa
    bellekten atılır (eski bilgisayarlarda yer açılsın diye).
    """
    BOSTA_BOSALT = 300            # saniye

    def __init__(self, ses_kodu):
        self._ses = None
        self._kod = ses_kodu
        self._kuyruk = queue.Queue()
        self._kilit = threading.Lock()
        self.konusuyor = threading.Event()
        self._calar = None
        self._sus = threading.Event()
        threading.Thread(target=self._calis, daemon=True).start()

    def ses_degistir(self, ses_kodu):
        """Başka bir sese geçer (ses dosyası indirilmiş olmalı). Yeni ses ilk konuşmada yüklenir."""
        with self._kilit:
            if ses_kodu != self._kod:
                self._kod, self._ses = ses_kodu, None

    def konus(self, metin, bitince=None):
        self._kuyruk.put((metin, bitince))

    def sus(self):
        """Konuşmayı hemen keser; sırada bekleyenleri de atar (bitince işleri yine çağrılır)."""
        self._sus.set()
        bekleyen = []
        while True:
            try:
                bekleyen.append(self._kuyruk.get_nowait())
            except queue.Empty:
                break
        calar = self._calar
        if calar and calar.poll() is None:
            calar.terminate()
        for _, bitince in bekleyen:
            if bitince:
                bitince()

    def _calis(self):
        while True:
            try:
                metin, bitince = self._kuyruk.get(timeout=self.BOSTA_BOSALT)
            except queue.Empty:
                with self._kilit:
                    self._ses = None if self._ses else self._ses   # belleği boşalt
                continue
            self.konusuyor.set()
            self._sus.clear()
            try:
                self._seslendir(metin)
            except Exception as hata:
                print("Konuşma hatası:", hata)
                _gunluk(f"konuşma hatası: {hata!r}")
            if self._kuyruk.empty():
                self.konusuyor.clear()
            if bitince:
                bitince()

    def _hazirla(self):
        with self._kilit:
            if self._ses is None:
                try:
                    self._ses = _piper_yukle(ayarlar.ses_yolu(self._kod))
                except Exception as hata:  # Piper yoksa sistemin konuşma aracına düş
                    print("Ses yüklenemedi:", hata)
                    self._ses = False
            return self._ses

    @staticmethod
    def _parcala(metin, en_az=70, en_cok=260):
        """Uzun metni cümle gruplarına böler: ilk cümle çabuk başlar, aralardaki kısa sessizlikte
        kullanıcının "sus" demesi duyulabilir. Satır sonları da cümle sonu sayılır; noktasız çok uzun
        cümleler virgülden bölünür."""
        cumleler = []
        for c in re.split(r"(?<=[.!?…:;])\s+|\n+", metin.strip()):
            c = c.strip()
            while len(c) > en_cok:
                kes = max(c.rfind(", ", 0, en_cok), c.rfind(" ", 0, en_cok))
                kes = kes if kes > en_cok // 3 else en_cok
                cumleler.append(c[:kes + 1].strip())
                c = c[kes + 1:].strip()
            if c:
                cumleler.append(c)
        parcalar, birikim = [], ""
        for c in cumleler:
            birikim = f"{birikim} {c}".strip()
            if len(birikim) >= en_az:
                parcalar.append(birikim)
                birikim = ""
        if birikim:
            if parcalar and len(birikim) < 25:
                parcalar[-1] += " " + birikim
            else:
                parcalar.append(birikim)
        return parcalar or [metin]

    def _seslendir(self, metin):
        ses = self._hazirla()
        if ses:
            from piper import SynthesisConfig
            ayar = SynthesisConfig(noise_scale=0.55, noise_w_scale=0.7)
            parcalar = [p for p in (turkce_okunur(x) for x in self._parcala(metin)) if p]
            # bir parça çalınırken sonraki hazırlanır: cümle aralarında bekleme olmaz
            hazir = queue.Queue(maxsize=2)

            def hazirla():
                for parca in parcalar:
                    if self._sus.is_set():
                        break
                    dosya = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                    dosya.close()
                    try:
                        with wave.open(dosya.name, "wb") as wav:
                            ses.synthesize_wav(parca, wav, syn_config=ayar)
                    except Exception as hata:
                        _gunluk(f"seslendirilemedi: {hata!r}")
                        os.unlink(dosya.name)
                        continue
                    hazir.put(dosya.name)
                hazir.put(None)
            threading.Thread(target=hazirla, daemon=True).start()
            while True:
                yol = hazir.get()
                if yol is None:
                    break
                try:
                    if self._sus.is_set():                 # "sus" dendi: kalanları atla
                        continue
                    calar = ayarlar.calar_komutu(yol)
                    if calar:
                        try:
                            self._calar = subprocess.Popen(calar, stderr=subprocess.DEVNULL)
                            self._calar.wait()
                        except OSError as hata:
                            print("Ses çalınamadı:", hata)
                            _gunluk(f"ses çalınamadı: {hata!r}")
                        self._calar = None
                finally:
                    os.unlink(yol)
            return
        subprocess.run(["spd-say", "-l", "tr", "-w", metin], stderr=subprocess.DEVNULL)
