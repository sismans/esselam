"""Esselam — Bilge (TÜBİTAK BİLGEM) ile anlama. İsteğe bağlıdır; kurulmadıkça ve açılmadıkça hiçbir şey yapmaz.

Bilge-embedding-1B konuşmaz: bir cümleyi anlamını taşıyan sayılara çevirir. Esselam bir cümleyi kendi
kurallarıyla anlayamadığında, bildiği komutlardan anlamca en yakınını Bilge'ye buldurur ve "şunu mu dediniz?"
diye sorar. Esselam açılırken yüklenmez; yalnızca gerektiğinde açılır, 10 dakika kullanılmazsa kapanır.

Built with Bilge — https://bilge.gov.tr/license

Yerleşim (hepsi kullanıcının kendi klasöründe, yönetici yetkisi gerekmez):
  ~/.local/share/esselam/bilge/venv/                      PyTorch + sentence-transformers (ayrı ortam)
  ~/.local/share/esselam/bilge/modeller/Bilge-embedding-1B/  model (Hugging Face'ten, lisans onayıyla)
  ~/.cache/esselam/bilge-komutlar.npz                      komut cümlelerinin anlam vektörleri (bir kez)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import ayarlar

MODEL = "BILGEM-AI/Bilge-embedding-1B"
SAYFA = "https://huggingface.co/BILGEM-AI/Bilge-embedding-1B"
HESAP_SAYFASI = "https://huggingface.co/join"
ANAHTAR_SAYFASI = "https://huggingface.co/settings/tokens/new?tokenType=read"
LISANS = "https://bilge.gov.tr/license"
KOSULLAR = "https://bilge.gov.tr/terms-of-use/"
MODEL_BOYUTU = 2_560_000_000          # yaklaşık; ilerleme çubuğu için

KLASOR = ayarlar.VERI / "bilge"
VENV = KLASOR / "venv"
PYTHON = VENV / "bin" / "python"
MODEL_KLASORU = KLASOR / "modeller" / "Bilge-embedding-1B"
ONBELLEK = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "esselam" / "bilge-komutlar.npz"
SUNUCU = Path(__file__).resolve().parent / "bilge_sunucu.py"
STS_ONEKI = "Yönerge: Anlamsal olarak benzer metni getirin\nSorgu: "


# ---------------------------------------------------------------- durum

def yazilim_kurulu():
    return PYTHON.exists()


def model_kurulu():
    return (MODEL_KLASORU / "model.safetensors").exists() and (MODEL_KLASORU / "config.json").exists()


def kurulu():
    return yazilim_kurulu() and model_kurulu()


def acik(ayar=None):
    """Kurulu ve kullanıcı ayarlardan açmışsa True."""
    ayar = ayar if ayar is not None else ayarlar.yukle()
    return bool(ayar.get("bilge")) and kurulu()


def bellek_gb():
    try:
        with open("/proc/meminfo") as f:
            for satir in f:
                if satir.startswith("MemTotal:"):
                    return int(satir.split()[1]) / 1024 / 1024
    except OSError:
        pass
    return 0.0


# ---------------------------------------------------------------- kurulum

class KurulumHatasi(Exception):
    pass


def kur(anahtar, ilerleme=None):
    """Yazılımları ve modeli kurar. ilerleme(oran 0..1, yazı) çağrılır. Anahtar saklanmaz; yalnızca indirirken
    kullanılır. Hata olursa KurulumHatasi (kullanıcıya söylenecek açıklamayla)."""
    def bildir(oran, yazi):
        if ilerleme:
            ilerleme(oran, yazi)

    KLASOR.mkdir(parents=True, exist_ok=True)
    # 1) yazılımlar (bir kez): ayrı bir Python ortamı, sisteme dokunmaz
    if not _yazilim_calisiyor():
        bildir(0.02, "Bilge'yi çalıştıracak yazılımlar indiriliyor (yaklaşık 400 MB, bir kez)…")
        if not PYTHON.exists():
            r = subprocess.run([sys.executable, "-m", "venv", str(VENV)], capture_output=True, text=True)
            if r.returncode != 0:
                raise KurulumHatasi("Python ortamı kurulamadı. Pardus'ta 'python3-venv' paketi gerekli.")
        pip = [str(PYTHON), "-m", "pip", "install", "-q", "--disable-pip-version-check"]
        for adim, komut in enumerate((
                pip + ["--index-url", "https://download.pytorch.org/whl/cpu", "torch"],
                pip + ["transformers>=4.51", "sentence-transformers", "huggingface_hub", "safetensors"])):
            bildir(0.05 + 0.15 * adim, "Yazılımlar kuruluyor…" if adim else "PyTorch kuruluyor…")
            r = subprocess.run(komut, capture_output=True, text=True)
            if r.returncode != 0:
                raise KurulumHatasi("Yazılımlar indirilemedi. İnternet bağlantınızı kontrol edip yeniden deneyin.")
    # 2) model (2,5 GB): Hugging Face'ten, kullanıcının kendi anahtarıyla
    if not model_kurulu():
        ortam = {**os.environ, "HF_TOKEN": anahtar.strip(), "HF_HUB_DISABLE_TELEMETRY": "1",
                 "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
        bildir(0.33, "Anahtar denetleniyor…")
        r = subprocess.run([str(PYTHON), "-I", "-c", "from huggingface_hub import whoami; print(whoami()['name'])"],
                           env=ortam, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            if "Invalid" in r.stderr or "401" in r.stderr:
                raise KurulumHatasi("Anahtar kabul edilmedi. 3. adımdaki sayfada yeni bir anahtar oluşturup "
                                    "tamamını kopyalayıp yapıştırın.")
            raise KurulumHatasi("Hugging Face'e bağlanılamadı. İnternet bağlantınızı kontrol edip yeniden deneyin.")
        bildir(0.35, "Bilge indiriliyor (2,5 GB)…")
        MODEL_KLASORU.mkdir(parents=True, exist_ok=True)
        kod = ("import sys; from huggingface_hub import snapshot_download; "
               "snapshot_download(sys.argv[1], local_dir=sys.argv[2])")
        surec = subprocess.Popen([str(PYTHON), "-I", "-c", kod, MODEL, str(MODEL_KLASORU)], env=ortam,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        while surec.poll() is None:
            try:
                boyut = sum(f.stat().st_size for f in MODEL_KLASORU.rglob("*") if f.is_file())
            except OSError:
                boyut = 0
            try:                         # yeni indirme yöntemi dosyayı sonda yazar: ağdan okunanı say
                with open(f"/proc/{surec.pid}/io") as f:
                    okunan = int(next(x for x in f if x.startswith("rchar:")).split()[1])
                boyut = max(boyut, okunan)
            except (OSError, StopIteration, ValueError):
                pass
            bildir(0.35 + 0.6 * min(1.0, boyut / MODEL_BOYUTU), f"Bilge indiriliyor… {boyut / 1e9:.1f} / 2,5 GB")
            time.sleep(1)
        hata = surec.stderr.read()
        if surec.returncode != 0:
            if "GatedRepo" in hata or "403" in hata:
                raise KurulumHatasi("Bilge'nin lisansını henüz kabul etmemişsiniz. 2. adımdaki sayfada "
                                    "lisansı kabul edip yeniden deneyin.")
            if "401" in hata or "Invalid" in hata or "token" in hata.lower():
                raise KurulumHatasi("Anahtar kabul edilmedi. 3. adımda yeni bir anahtar oluşturup yapıştırın.")
            raise KurulumHatasi("Bilge indirilemedi. İnternet bağlantınızı kontrol edip yeniden deneyin.")
    # 3) deneme: model açılıyor mu
    bildir(0.97, "Bilge deneniyor…")
    try:
        v = GOMUCU.vektor(["merhaba"], STS_ONEKI)
    except Exception as hata:
        raise KurulumHatasi(f"Bilge indirildi ama açılamadı: {hata}") from hata
    finally:
        GOMUCU.kapat()
    if not v or len(v[0]) < 100:
        raise KurulumHatasi("Bilge indirildi ama beklenen sonucu vermedi.")
    bildir(1.0, "Bilge hazır.")


def _yazilim_calisiyor():
    if not PYTHON.exists():
        return False
    return subprocess.run([str(PYTHON), "-I", "-c", "import torch, sentence_transformers, huggingface_hub"],
                          capture_output=True).returncode == 0


def kaldir():
    GOMUCU.kapat()
    shutil.rmtree(KLASOR, ignore_errors=True)
    try:
        ONBELLEK.unlink()
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- çalıştırma (ayrı süreç)

class Gomucu:
    """Bilge'yi ayrı bir süreçte çalıştırır (Esselam'ın kendi kütüphanelerine karışmasın diye).
    İlk istekte açılır, BOSTA_KAPAT saniye kullanılmazsa kapanır ve belleği boşaltır."""
    BOSTA_KAPAT = 600

    def __init__(self):
        self._surec = None
        self._kilit = threading.Lock()
        self._son = 0.0
        threading.Thread(target=self._bekci, daemon=True).start()

    def _ac(self):
        if self._surec and self._surec.poll() is None:
            return
        cekirdek = str(max(1, min(6, (os.cpu_count() or 2) - 1)))
        self._surec = subprocess.Popen(
            [str(PYTHON), "-I", str(SUNUCU), str(MODEL_KLASORU), cekirdek],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"})
        ilk = self._satir_oku()
        if not ilk.get("hazir"):
            self.kapat()
            raise RuntimeError(ilk.get("hata") or "Bilge açılamadı")

    def vektor(self, metinler, onek=""):
        """Metinlerin anlam vektörleri (birim uzunlukta, 2048 boyut) — liste listesi."""
        with self._kilit:
            self._ac()
            self._son = time.time()
            self._surec.stdin.write(json.dumps({"metinler": list(metinler), "onek": onek}, ensure_ascii=False) + "\n")
            self._surec.stdin.flush()
            cevap = self._satir_oku()
            self._son = time.time()
        if "hata" in cevap:
            raise RuntimeError(cevap["hata"])
        return cevap.get("vektorler", [])

    def _satir_oku(self):
        """Sunucudan bir JSON cevabı okur (araya karışan başka yazıları atlar)."""
        for _ in range(200):
            satir = self._surec.stdout.readline()
            if not satir:
                return {"hata": "Bilge beklenmedik biçimde kapandı"}
            satir = satir.strip()
            if satir.startswith("{"):
                try:
                    return json.loads(satir)
                except ValueError:
                    continue
        return {"hata": "Bilge'den anlaşılır cevap gelmedi"}

    def kapat(self):
        s, self._surec = self._surec, None
        if s and s.poll() is None:
            try:
                s.stdin.close()
                s.wait(5)
            except Exception:
                s.kill()

    def _bekci(self):
        while True:
            time.sleep(30)
            if self._surec and time.time() - self._son > self.BOSTA_KAPAT and not self._kilit.locked():
                with self._kilit:
                    self.kapat()


GOMUCU = Gomucu()


# ---------------------------------------------------------------- komutları anlamca eşleştirme

def _komut_vektorleri(kaliplar):
    """Bilinen komut cümlelerinin vektörleri (önbellekten; yeni cümleler eklenince yalnız onlar hesaplanır)."""
    import numpy as np
    eski = {}
    if ONBELLEK.exists():
        try:
            veri = np.load(ONBELLEK, allow_pickle=False)
            eski = dict(zip(veri["cumleler"].tolist(), veri["vektorler"]))
        except Exception:
            eski = {}
    eksik = [k for k in kaliplar if k not in eski]
    for i in range(0, len(eksik), 64):
        parca = eksik[i:i + 64]
        for cumle, v in zip(parca, GOMUCU.vektor(parca, STS_ONEKI)):
            eski[cumle] = np.asarray(v, dtype=np.float16)
    if eksik:
        ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
        cumleler = list(eski)
        np.savez(ONBELLEK, cumleler=np.array(cumleler), vektorler=np.stack([eski[c] for c in cumleler]))
    return kaliplar, np.stack([eski[k] for k in kaliplar]).astype(np.float32)


_KOMUT = {"imza": None, "kaliplar": None, "vektorler": None}


def komutlar_hazir_mi(kaliplar):
    """Komut vektörleri hazır mı (hesaplamadan bakar)."""
    imza = hashlib.sha1("\n".join(kaliplar).encode()).hexdigest()
    if _KOMUT["imza"] == imza:
        return True
    if not ONBELLEK.exists():
        return False
    try:
        import numpy as np
        bilinen = set(np.load(ONBELLEK, allow_pickle=False)["cumleler"].tolist())
    except Exception:
        return False
    return all(k in bilinen for k in kaliplar)


_HAZIRLANIYOR = threading.Lock()


def arka_planda_hazirla(kaliplar):
    """Komut vektörlerini arka planda hesaplar (bir kez; ilk seferde birkaç dakika)."""
    def isle():
        if not _HAZIRLANIYOR.acquire(blocking=False):
            return
        try:
            komutlari_hazirla(kaliplar)
        except Exception as hata:
            print("Bilge komutları hazırlanamadı:", hata)
        finally:
            _HAZIRLANIYOR.release()
    threading.Thread(target=isle, daemon=True).start()


def komutlari_hazirla(kaliplar):
    """Komut listesinin vektörlerini belleğe alır (ilk seferde birkaç dakika sürebilir)."""
    imza = hashlib.sha1("\n".join(kaliplar).encode()).hexdigest()
    if _KOMUT["imza"] != imza:
        k, v = _komut_vektorleri(kaliplar)
        _KOMUT.update(imza=imza, kaliplar=k, vektorler=v)
    return _KOMUT["kaliplar"], _KOMUT["vektorler"]


def en_yakin(cumle, kaliplar, adet=3):
    """Cümleye anlamca en yakın bilinen komutlar: [(komut, benzerlik 0..1)]."""
    import numpy as np
    k, v = komutlari_hazirla(kaliplar)
    s = np.asarray(GOMUCU.vektor([cumle], STS_ONEKI)[0], dtype=np.float32)
    benzerlik = v @ s
    sira = np.argsort(-benzerlik)[:adet]
    return [(k[i], float(benzerlik[i])) for i in sira]
