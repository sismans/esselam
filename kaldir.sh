#!/usr/bin/env bash
# Esselam'ı ve indirdiği her şeyi kaldırır.
set -u
VERI="${XDG_DATA_HOME:-$HOME/.local/share}/esselam"
# kurulu alarmları durdur
for u in $(systemctl --user list-units --all --plain --no-legend 'esselam-*' 2>/dev/null | awk '{print $1}'); do
    systemctl --user stop "$u" 2>/dev/null
done
# tekrarlayan hatırlatmalar, zamanlı komutlar ve namaz vakti zamanlayıcıları
BIRIMLER="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
for f in "$BIRIMLER"/esselam-*.timer; do
    [ -e "$f" ] && systemctl --user disable --now "$(basename "$f")" 2>/dev/null
done
rm -f "$BIRIMLER"/esselam-*.timer "$BIRIMLER"/esselam-*.service
systemctl --user daemon-reload 2>/dev/null
MASAUSTU="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Masaüstü")"
rm -f "$MASAUSTU/esselam.desktop"
gnome-extensions disable esselam@esselam 2>/dev/null
rm -rf "$HOME/.local/share/gnome-shell/extensions/esselam@esselam"
rm -rf "$VERI" "${XDG_CONFIG_HOME:-$HOME/.config}/esselam"
rm -f "$HOME/.local/bin/esselam" \
      "$HOME/.local/share/applications/esselam.desktop" \
      "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/esselam.desktop" \
      "$HOME"/.local/share/icons/hicolor/*/apps/esselam.png
echo "Esselam kaldırıldı. Güle güle!"
