#!/usr/bin/env bash
# Tek dosyalık kurulum paketi hazırlar: dist/esselam-kurulum.sh
# Kullanıcı yalnızca bu dosyayı indirip "bash esselam-kurulum.sh" der.
set -euo pipefail
KOK="$(cd "$(dirname "$0")" && pwd)"
SURUM="$(python3 -c "import sys; sys.path.insert(0, '$KOK'); import ayarlar; print(ayarlar.SURUM)")"
GECICI="$(mktemp -d)"
trap 'rm -rf "$GECICI"' EXIT
mkdir -p "$GECICI/esselam/simgeler" "$KOK/dist"
cp "$KOK"/{esselam,yildiz,ses,komutlar,ayarlar,ajanda,yetenekler,ogrenme,zamanli,sohbet,bilge,bilge_sunucu,simge_tasarim}.py \
   "$KOK"/{kur.sh,kaldir.sh,README.md} "$GECICI/esselam/"
cp "$KOK"/simgeler/esselam-*.png "$GECICI/esselam/simgeler/"
cp -r "$KOK/gnome-eklentisi" "$GECICI/esselam/"
[ -f "$KOK/LICENSE" ] && cp "$KOK/LICENSE" "$GECICI/esselam/"
CIKTI="$KOK/dist/esselam-kurulum.sh"
cat > "$CIKTI" <<UST
#!/usr/bin/env bash
# Esselam $SURUM — Pardus için internetsiz Türkçe sesli asistan. Tek dosyalık kurulum.
# Süleyman Şişman tarafından insanlık yararına Pardus için hazırlanmıştır.
# Kullanım:  bash esselam-kurulum.sh        (yönetici şifresi gerekmez)
#            bash esselam-kurulum.sh --kaldir
set -euo pipefail
if [ "\${1:-}" = "--kaldir" ]; then
    bash "\${XDG_DATA_HOME:-\$HOME/.local/share}/esselam/kaldir.sh"
    exit 0
fi
echo "★ Esselam $SURUM"
GECICI="\$(mktemp -d)"
trap 'rm -rf "\$GECICI"' EXIT
SATIR=\$(awk '/^__ESSELAM_PAKET__\$/ {print NR + 1; exit 0}' "\$0")
tail -n +"\$SATIR" "\$0" | base64 -d | tar -xz -C "\$GECICI"
bash "\$GECICI/esselam/kur.sh"
if [ -n "\${WAYLAND_DISPLAY:-}\${DISPLAY:-}" ] && [ "\${ESSELAM_ACMA:-}" != "1" ]; then
    echo "★ Esselam açılıyor…"
    nohup "\$HOME/.local/bin/esselam" >/dev/null 2>&1 &
fi
exit 0
__ESSELAM_PAKET__
UST
tar -czf - -C "$GECICI" esselam | base64 >> "$CIKTI"
chmod +x "$CIKTI"
echo "Hazır: $CIKTI ($(du -h "$CIKTI" | cut -f1))"
