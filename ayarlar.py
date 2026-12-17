"""Esselam — ayarlar, dosya yolları, otomatik başlatma ve model indirme."""
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

UYGULAMA_ADI = "Esselam"
SURUM = "0.11.3"
HAKKINDA = "Süleyman Şişman tarafından insanlık yararına Pardus için hazırlanmıştır."

_veri = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
_ayar = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
VERI = _veri / "esselam"
MODELLER = VERI / "models"
SESLER = MODELLER / "sesler"
AYAR_DOSYASI = _ayar / "esselam" / "ayarlar.json"
OTOBASLAT = _ayar / "autostart" / "esselam.desktop"
UYGULAMA_KLASORU = Path(__file__).resolve().parent

# Ses tanıma modeli (~37 MB). İlk açılışta bir kez indirilir, sonra her şey internetsiz çalışır.
VOSK_ADI = "vosk-model-small-tr-0.3"
VOSK_URL = f"https://alphacephei.com/vosk/models/{VOSK_ADI}.zip"

# Gelişmiş anlama: "Esselam" dendikten sonraki cümleyi Whisper (whisper.cpp, small, ~190 MB) ile de çözer.
# Bekleme sırasında çalışmaz; bilinen bir komut birebir duyulduysa hiç çalışmaz. Serbest cümlede birkaç saniye.
# Ölçüm (40 gürültülü Türkçe cümle, Core Ultra 5): base %43 hata 1 sn · small %33 hata 3,6 sn ·
# large-v3-turbo %19 hata ama 16 sn (işlemcide kullanılamaz). En iyi denge: small.
WHISPER_ADI = "ggml-small-q5_1.bin"
ESKI_WHISPERLAR = ("ggml-base-q5_1.bin", "ggml-large-v3-turbo-q5_0.bin")
WHISPER_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + WHISPER_ADI

# Konuşma sesi: Piper'ın Türkçe erkek sesi "fahrettin" (~63 MB). Veri kümesi CC0; ses 2025 sonunda Piper'ın
# kendi deposundan sahiplerinin isteğiyle kaldırıldı, bu yüzden bir yansısından indirilir (README → Lisans).
# Eski "Eren" sesi kaldırıldı: dağıtıldığı yerde hiçbir lisans yok (kullanım izni verilmemiş).
_HF = "https://huggingface.co"
SES_SECENEKLERI = {
    "fahrettin": {"ad": "Fahrettin", "dosya": "fahrettin"},
}
SES_DOSYALARI = {
    "fahrettin": (f"{_HF}/speaches-ai/piper-tr_TR-fahrettin-medium/resolve/main/model.onnx",
                  f"{_HF}/speaches-ai/piper-tr_TR-fahrettin-medium/resolve/main/config.json"),
}

# Yıldızın üç köşesindeki kısayol düğmeleri: Ayarlar → Kısayol tuşları ile değiştirilebilir.
# adres bir site ya da "uygulama:<masaüstü kimliği>" olabilir.
KISAYOL_SECENEKLERI = {
    "e-Devlet": ("https://www.turkiye.gov.tr", "devlet"),
    "Millet Kütüphanesi": ("https://www.mk.gov.tr", "kitap"),
    "Diyanet": ("https://www.diyanet.gov.tr", "cami"),
    "YouTube": ("https://www.youtube.com", "youtube"),
    "Google": ("https://www.google.com", "internet"),
    "WhatsApp Web": ("https://web.whatsapp.com", "harf"),
    "Gmail": ("https://mail.google.com", "harf"),
    "Haberler": ("https://news.google.com/?hl=tr&gl=TR&ceid=TR:tr", "harf"),
    "Vikipedi": ("https://tr.wikipedia.org", "kitap"),
    "EBA": ("https://www.eba.gov.tr", "kitap"),
    "Hesap Makinesi": ("uygulama:org.gnome.Calculator", "harf"),
    "Dosyalar": ("uygulama:org.gnome.Nautilus", "harf"),
    "Takvim": ("uygulama:org.gnome.Calendar", "harf"),
}
VARSAYILAN_KISAYOLLAR = [
    {"ad": ad, "adres": KISAYOL_SECENEKLERI[ad][0], "simge": KISAYOL_SECENEKLERI[ad][1]}
    for ad in ("e-Devlet", "Millet Kütüphanesi", "Diyanet")
]

VARSAYILAN = {
    "ad": "",                 # ilk tanışmada sorulur
    "tanisildi": False,
    "otomatik_baslat": False,
    "sesli_cevap": True,
    "ses": "fahrettin",
    "tarayici": "google-chrome",
    "simge": "F3",            # simge_tasarim.py: A–E, F1–F3
    "sehir": "",              # hava durumu ve namaz vakitleri için
    "kisayollar": VARSAYILAN_KISAYOLLAR,
    "gelismis_anlama": True,  # Whisper ile ikinci dinleme
    "film_akilli": True,      # film/video çalarken: dinlerken sesini kıs, seçici uyan, filmi bölme
    "bilge": False,           # Bilge (TÜBİTAK) ile anlama: kurulu olsa da kullanıcı açmadıkça kullanılmaz
}


def yukle():
    ayar = dict(VARSAYILAN)
    try:
        ayar.update(json.loads(AYAR_DOSYASI.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    kisayollar = ayar.get("kisayollar")
    if not isinstance(kisayollar, list) or len(kisayollar) != 3:
        ayar["kisayollar"] = [dict(k) for k in VARSAYILAN_KISAYOLLAR]
    if ayar.get("ses") not in SES_SECENEKLERI:
        ayar["ses"] = VARSAYILAN["ses"]
    ayar["otomatik_baslat"] = OTOBASLAT.exists()
    return ayar


def kaydet(ayar):
    AYAR_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    AYAR_DOSYASI.write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")
    otomatik_baslat(ayar.get("otomatik_baslat", False))


def baslatma_komutu():
    calistirici = Path.home() / ".local/bin/esselam"
    if calistirici.exists():
        return str(calistirici)
    return f"{sys.executable} {UYGULAMA_KLASORU / 'esselam.py'}"


def otomatik_baslat(acik):
    if acik:
        OTOBASLAT.parent.mkdir(parents=True, exist_ok=True)
        OTOBASLAT.write_text(
            "[Desktop Entry]\nType=Application\nName=Esselam\n"
            f"Exec={baslatma_komutu()}\nIcon=esselam\n"
            "X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=5\n",
            encoding="utf-8")
    elif OTOBASLAT.exists():
        OTOBASLAT.unlink()


def vosk_yolu():
    return MODELLER / VOSK_ADI


def ses_yolu(ses_kodu):
    return SESLER / f"{SES_SECENEKLERI[ses_kodu]['dosya']}.onnx"


def ses_hazir(ses_kodu):
    yol = ses_yolu(ses_kodu)
    return yol.exists() and Path(str(yol) + ".json").exists()


def whisper_yolu():
    return MODELLER / WHISPER_ADI


def whisper_indir(ilerleme=lambda oran: None, bas=0.0, pay=1.0):
    MODELLER.mkdir(parents=True, exist_ok=True)
    if not whisper_yolu().exists():
        _indir(WHISPER_URL, whisper_yolu(), ilerleme, bas, pay)


def modeller_hazir(ses_kodu):
    return (vosk_yolu() / "final.mdl").exists() and ses_hazir(ses_kodu)


def _indir(url, hedef, ilerleme, bas, pay):
    gecici = hedef.with_name(hedef.name + ".part")
    istek = urllib.request.Request(url, headers={"User-Agent": "Esselam/" + SURUM})
    with urllib.request.urlopen(istek, timeout=60) as yanit, open(gecici, "wb") as f:
        toplam = int(yanit.headers.get("Content-Length") or 0)
        alinan = 0
        while True:
            parca = yanit.read(256 * 1024)
            if not parca:
                break
            f.write(parca)
            alinan += len(parca)
            if toplam and pay:
                ilerleme(bas + pay * alinan / toplam)
    gecici.rename(hedef)


def ses_indir(ses_kodu, ilerleme=lambda oran: None, bas=0.0, pay=1.0):
    SESLER.mkdir(parents=True, exist_ok=True)
    yol = ses_yolu(ses_kodu)
    model_url, ayar_url = SES_DOSYALARI[SES_SECENEKLERI[ses_kodu]["dosya"]]
    if not Path(str(yol) + ".json").exists():
        _indir(ayar_url, Path(str(yol) + ".json"), ilerleme, bas, 0)
    if not yol.exists():
        _indir(model_url, yol, ilerleme, bas, pay)


def modelleri_indir(ses_kodu, ilerleme=lambda oran: None):
    """İnternetten modelleri indirir. ilerleme(0..1) ile durum bildirir."""
    MODELLER.mkdir(parents=True, exist_ok=True)
    if not (vosk_yolu() / "final.mdl").exists():
        zip_yolu = MODELLER / f"{VOSK_ADI}.zip"
        _indir(VOSK_URL, zip_yolu, ilerleme, 0.0, 0.25)
        with zipfile.ZipFile(zip_yolu) as z:
            z.extractall(MODELLER)
        zip_yolu.unlink()
    ilerleme(0.25)
    ses_indir(ses_kodu, ilerleme, 0.25, 0.45)
    try:                                   # gelişmiş anlama modeli; inmezse Esselam yine çalışır
        whisper_indir(ilerleme, 0.70, 0.30)
    except Exception as hata:
        print("Gelişmiş anlama modeli indirilemedi:", hata)
    ilerleme(1.0)


def model_sil():
    shutil.rmtree(MODELLER, ignore_errors=True)


def eski_whisper_sil():
    """Yeni model indikten sonra eski Whisper modellerini siler (yer kaplamasın)."""
    if whisper_yolu().exists():
        for ad in ESKI_WHISPERLAR:
            (MODELLER / ad).unlink(missing_ok=True)


def eski_sesleri_sil():
    """Artık seçeneklerde olmayan ses dosyalarını siler (eski sürümlerden kalanlar)."""
    gecerli = {s["dosya"] for s in SES_SECENEKLERI.values()}
    if SESLER.exists():
        for dosya in SESLER.iterdir():
            if dosya.name.split(".")[0] not in gecerli:
                dosya.unlink(missing_ok=True)


# ---------------------------------------------------------------- Esselam'ın kendi sesleri
# Esselam konuşmasını, cam sesini ve zilleri kendi adıyla çalar ve ses sunucusundan bu akışın düzeyini
# "hatırlamamasını" ister (state.restore-props=false). Böylece bir başka ayar (ya da Esselam'ın film
# sırasında sesi kısması) onun sesini kalıcı olarak kısamaz; her zaman tam sesle çalar.
KENDI_AD = "Esselam"


def calar_komutu(dosya, duzey=None):
    """Bir ses dosyasını Esselam adına çalacak komut (pw-play > paplay > aplay) ya da None."""
    import shutil
    if shutil.which("pw-play"):
        komut = ["pw-play", "-P", f'{{ application.name = "{KENDI_AD}" media.role = "Assistant" '
                                  'state.restore-props = false }']
        if duzey is not None:
            komut += ["--volume", f"{duzey:.2f}"]
        return komut + [str(dosya)]
    if shutil.which("paplay"):
        komut = ["paplay", f"--property=application.name={KENDI_AD}", "--property=media.role=Assistant",
                 "--property=state.restore-props=false"]
        if duzey is not None:
            komut += [f"--volume={int(65536 * duzey)}"]
        return komut + [str(dosya)]
    if shutil.which("aplay"):
        return ["aplay", "-q", str(dosya)]
    return None
