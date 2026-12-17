#!/usr/bin/env bash
# Esselam kurulumu — yönetici (sudo) yetkisi gerektirmez, yalnızca kullanıcının kendi klasörüne kurar.
# Süleyman Şişman tarafından insanlık yararına Pardus için hazırlanmıştır.
set -euo pipefail

KAYNAK="$(cd "$(dirname "$0")" && pwd)"
VERI="${XDG_DATA_HOME:-$HOME/.local/share}/esselam"
UYG="$VERI/app"
LIB="$VERI/lib"

echo "★ Esselam kuruluyor…"

# 1) Program dosyaları
mkdir -p "$UYG"
cp "$KAYNAK"/{esselam.py,yildiz.py,ses.py,komutlar.py,ayarlar.py,ajanda.py,yetenekler.py,ogrenme.py,zamanli.py,sohbet.py,bilge.py,bilge_sunucu.py,simge_tasarim.py} "$UYG/"

cp "$KAYNAK/kaldir.sh" "$VERI/kaldir.sh" 2>/dev/null || true
cp "$KAYNAK/simgeler/esselam-256.png" "$UYG/simge.png"

# 2) Ses kütüphaneleri (Vosk: ses tanıma, Piper: konuşma) — internetten bir kez
if ! PYTHONPATH="$LIB" python3 -c "import vosk, piper" 2>/dev/null; then
    echo "★ Ses kütüphaneleri indiriliyor (yaklaşık 60 MB)…"
    PIP="pip3"
    if ! command -v pip3 >/dev/null 2>&1; then
        if python3 -m pip --version >/dev/null 2>&1; then
            PIP="python3 -m pip"
        else
            # pip yoksa yöneticiye gerek kalmadan kullanıcının klasörüne kur
            echo "★ pip kuruluyor…"
            GECICI="$(mktemp -d)"
            curl -fsSL https://bootstrap.pypa.io/get-pip.py -o "$GECICI/get-pip.py" \
                || wget -qO "$GECICI/get-pip.py" https://bootstrap.pypa.io/get-pip.py
            python3 "$GECICI/get-pip.py" --user --break-system-packages -q
            rm -rf "$GECICI"
            PIP="python3 -m pip"
        fi
    fi
    $PIP install -q --target "$LIB" --break-system-packages vosk piper-tts 2>&1 \
        | grep -v -i -E "warning|deprecat|dependency|requires" || true
fi
# Gelişmiş anlama (Whisper, ~13 MB). Kurulamazsa Esselam onsuz çalışır.
if ! PYTHONPATH="$LIB" python3 -c "import pywhispercpp" 2>/dev/null; then
    echo "★ Gelişmiş anlama kütüphanesi indiriliyor (yaklaşık 13 MB)…"
    PIP2="pip3"; command -v pip3 >/dev/null 2>&1 || PIP2="python3 -m pip"
    $PIP2 install -q --target "$LIB" --break-system-packages pywhispercpp 2>&1 \
        | grep -v -i -E "warning|deprecat|dependency|requires|incompatible" || true
fi
# (her kurulumda: önceki sürümden kalan fazlalıkları da temizler)
if [ -d "$LIB" ]; then
    # Pardus'ta zaten kurulu olan paketlerin ikinci kopyasını sil (yer kazanmak için)
    for p in numpy requests urllib3 certifi charset_normalizer idna cffi pycparser tqdm packaging platformdirs; do
        if (cd / && python3 -I -c "import $p" 2>/dev/null); then
            rm -rf "$LIB/$p" "$LIB"/${p}-*.dist-info "$LIB/$p.libs"
            [ "$p" = cffi ] && rm -f "$LIB"/_cffi_backend*.so
        fi
    done
    # gereksiz parçaları at: başka dillerin sözlükleri, İbranice/Arapça ek modeller,
    # onnxruntime'ın geliştirici araçları ve Esselam'ın kullanmadığı yan paketler
    # tr_dict ve en_dict kalır: Türkçe sözlük İngilizce kelimelerde en_dict'e geçer; o yoksa motor hata verir
    for f in "$LIB"/piper/espeak-ng-data/*_dict; do
        case "$(basename "$f")" in tr_dict|en_dict) ;; *) rm -f "$f" ;; esac
    done
    rm -rf "$LIB/piper/hebrew" "$LIB/piper/tashkeel"/*.onnx "$LIB/piper/train" \
           "$LIB/onnxruntime/tools" "$LIB/onnxruntime/transformers" "$LIB/onnxruntime/quantization" \
           "$LIB"/onnxruntime/capi/libonnxruntime.so.* \
           "$LIB"/websockets* "$LIB"/pathvalidate* "$LIB"/srt_tools "$LIB/google" "$LIB"/protobuf* \
           "$LIB"/flatbuffers* "$LIB/bin"
    find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
fi

# Önceki sürümler İngilizce sözlüğü de siliyordu; eksikse yalnızca o dosyayı geri getir (~170 KB)
SOZLUK="$LIB/piper/espeak-ng-data"
if [ -d "$SOZLUK" ] && [ ! -f "$SOZLUK/en_dict" ]; then
    SURUMP="$(PYTHONPATH="$LIB" python3 -c 'import importlib.metadata as m; print(m.version("piper-tts"))' 2>/dev/null || true)"
    if [ -n "$SURUMP" ]; then
        GECICI2="$(mktemp -d)"
        if python3 -m pip download -q --no-deps "piper-tts==$SURUMP" -d "$GECICI2" >/dev/null 2>&1; then
            python3 -I -c 'import sys,zipfile,glob
z=zipfile.ZipFile(glob.glob(sys.argv[1]+"/*.whl")[0])
open(sys.argv[2],"wb").write(z.read("piper/espeak-ng-data/en_dict"))' "$GECICI2" "$SOZLUK/en_dict" 2>/dev/null || true
        fi
        rm -rf "$GECICI2"
    fi
fi

# 3) Başlatıcı
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/esselam" <<EOF
#!/bin/sh
exec python3 "$UYG/esselam.py" "\$@"
EOF
chmod +x "$HOME/.local/bin/esselam"

# 4) Simge (hazır çizilmiş PNG'ler; yazı tipleri her bilgisayarda olmayabilir) ve menü kaydı
for b in 48 128 256 512; do
    d="$HOME/.local/share/icons/hicolor/${b}x${b}/apps"
    mkdir -p "$d"
    cp "$KAYNAK/simgeler/esselam-$b.png" "$d/esselam.png"
done
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/esselam.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Esselam
GenericName=Sesli Asistan
Comment=Pardus için internetsiz Türkçe sesli asistan
Exec=$HOME/.local/bin/esselam
Icon=esselam
Terminal=false
Categories=Utility;Accessibility;
Keywords=asistan;ses;konuşma;selam;
StartupWMClass=esselam
EOF
# 5) Pencereleri öne getirmek için küçük GNOME eklentisi (Wayland'de bunu yalnızca GNOME yapabilir)
EKLENTI="esselam@esselam"
if [ -d "$KAYNAK/gnome-eklentisi/$EKLENTI" ] && command -v gnome-shell >/dev/null 2>&1; then
    HEDEF="$HOME/.local/share/gnome-shell/extensions/$EKLENTI"
    mkdir -p "$HEDEF"
    cp "$KAYNAK/gnome-eklentisi/$EKLENTI"/* "$HEDEF/"
    if ! gnome-extensions enable "$EKLENTI" 2>/dev/null; then
        # GNOME eklentiyi ancak bir sonraki oturumda görür: açılınca etkin olsun diye listeye ekle
        python3 - "$EKLENTI" <<'PY' || true
import ast, subprocess, sys
uuid = sys.argv[1]
eski = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                      capture_output=True, text=True).stdout.strip().removeprefix("@as ")
liste = ast.literal_eval(eski) if eski else []
if uuid not in liste:
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(liste + [uuid])])
PY
        echo "  Not: Pencereleri öne getirme özelliği bir kez oturumu kapatıp açınca çalışır."
    fi
fi

# 6) Masaüstü kısayolu
MASAUSTU="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Masaüstü")"
if [ -d "$MASAUSTU" ] && [ "$MASAUSTU" != "$HOME" ]; then
    cp "$HOME/.local/share/applications/esselam.desktop" "$MASAUSTU/esselam.desktop"
    chmod +x "$MASAUSTU/esselam.desktop"
    gio set "$MASAUSTU/esselam.desktop" metadata::trusted true 2>/dev/null || true
fi
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$HOME/.local/share/applications" 2>/dev/null || true

echo "★ Kurulum tamam. Uygulamalar menüsünden 'Esselam'ı açabilirsiniz."
echo "  İlk açılışta Türkçe ses modelleri (yaklaşık 290 MB) bir kez indirilir; sonra internetsiz çalışır."
