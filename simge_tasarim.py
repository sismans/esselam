#!/usr/bin/env python3
"""Esselam simge tasarımları. Çalıştırınca simgeler/ klasörüne PNG'leri yazar.

  python3 simge_tasarim.py            hepsini çiz + karşılaştırma sayfası
  python3 simge_tasarim.py A 256 x.png tek bir tasarımı çiz

Ay-yıldız ölçüleri Türk Bayrağı Kanunu oranlarıyla (G = bayrak eni):
  ay dış çemberi merkezi gönderden 0,5G, çapı 0,5G; iç çember merkezi 0,0625G ileride, çapı 0,4G;
  yıldızı çevreleyen çemberin çapı 0,25G, iç çember ile yıldız çemberi arası 1/3 G.
"""
import math
import sys
from pathlib import Path

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

KIRMIZI = (0.890, 0.039, 0.090)          # Türk bayrağı kırmızısı (#E30A17)
KOYU_KIRMIZI = (0.62, 0.02, 0.06)
BEYAZ = (1, 1, 1)
ALTIN = (0.86, 0.70, 0.33)
KOYU_ALTIN = (0.55, 0.40, 0.12)
FIRUZE = (0.16, 0.74, 0.78)
LACIVERT = (0.06, 0.12, 0.25)


# ------------------------------------------------------------ parçalar

def ay_yildiz(cr, cx, cy, g, renk=BEYAZ):
    """Bayraktaki ay-yıldızı, (cx, cy) ortada olacak biçimde G=g ölçeğinde çizer."""
    ox = cx - 0.6354 * g          # ay-yıldızın kapladığı alanın ortası (0,6354G) cx'e gelsin
    oy = cy - 0.5 * g
    cr.push_group()
    cr.set_source_rgb(*renk)
    cr.arc(ox + 0.5 * g, oy + 0.5 * g, 0.25 * g, 0, 2 * math.pi)
    cr.fill()
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.arc(ox + 0.5625 * g, oy + 0.5 * g, 0.2 * g, 0, 2 * math.pi)
    cr.fill()
    cr.set_operator(cairo.OPERATOR_OVER)
    # yıldız: bir ucu aya (sola) bakar
    yx, yy, r = ox + (0.5625 + 1 / 3) * g, oy + 0.5 * g, 0.125 * g
    ic = r * math.sin(math.radians(18)) / math.sin(math.radians(126))
    for i in range(10):
        a = math.pi + i * math.pi / 5
        rr = r if i % 2 == 0 else ic
        (cr.move_to if i == 0 else cr.line_to)(yx + rr * math.cos(a), yy + rr * math.sin(a))
    cr.close_path()
    cr.set_source_rgb(*renk)
    cr.fill()
    cr.pop_group_to_source()
    cr.paint()


def selcuklu_yildizi(cr, cx, cy, r, aci=0.0):
    """Sekiz köşeli yıldız (iç içe iki kare) yolu."""
    for i in range(16):
        a = aci - math.pi / 2 + i * math.pi / 8
        rr = r if i % 2 == 0 else r * math.cos(math.pi / 4) / math.cos(math.pi / 8)
        (cr.move_to if i == 0 else cr.line_to)(cx + rr * math.cos(a), cy + rr * math.sin(a))
    cr.close_path()


def kare_yolu(cr, cx, cy, r, aci):
    for i in range(4):
        a = aci + i * math.pi / 2
        (cr.move_to if i == 0 else cr.line_to)(cx + r * math.cos(a), cy + r * math.sin(a))
    cr.close_path()


def yazi(cr, metin, cx, cy, font, renk, golge=True, en=None):
    katman = PangoCairo.create_layout(cr)
    katman.set_font_description(Pango.FontDescription.from_string(font))
    katman.set_text(metin, -1)
    _, mantik = katman.get_pixel_extents()
    olcek = 1.0
    if en and mantik.width > en:
        olcek = en / mantik.width
    cr.save()
    cr.translate(cx, cy)
    cr.scale(olcek, olcek)
    x, y = -mantik.width / 2 - mantik.x, -mantik.height / 2 - mantik.y
    if golge:
        cr.set_source_rgba(0, 0, 0, 0.35)
        cr.move_to(x + 2, y + 3)
        PangoCairo.show_layout(cr, katman)
    cr.set_source_rgb(*renk)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, katman)
    cr.restore()


def yuvarlak_kare(cr, x, y, en, boy, r):
    cr.new_sub_path()
    cr.arc(x + en - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + en - r, y + boy - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + boy - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def isik(cr, cx, cy, r, renk1, renk2):
    d = cairo.RadialGradient(cx - r * 0.3, cy - r * 0.35, r * 0.1, cx, cy, r * 1.05)
    d.add_color_stop_rgb(0, *renk1)
    d.add_color_stop_rgb(1, *renk2)
    return d


# ------------------------------------------------------------ tasarımlar (512 x 512 üzerinde)

def tasarim_A(cr):
    """Selçuklu yıldızı içinde Türk bayrağı (madalyon)."""
    c = 256
    selcuklu_yildizi(cr, c, c, 246)
    cr.set_source(isik(cr, c, c, 246, (0.98, 0.86, 0.50), KOYU_ALTIN))
    cr.fill()
    selcuklu_yildizi(cr, c, c, 222)
    cr.set_source(isik(cr, c, c, 222, (1.0, 0.25, 0.25), KOYU_KIRMIZI))
    cr.fill()
    # iç süsleme: iki kare çizgisi
    cr.set_line_width(5)
    cr.set_source_rgba(*ALTIN, 0.85)
    kare_yolu(cr, c, c, 168, -math.pi / 2)
    cr.stroke()
    kare_yolu(cr, c, c, 168, -math.pi / 4)
    cr.stroke()
    cr.arc(c, c, 128, 0, 2 * math.pi)
    cr.set_source(isik(cr, c, c, 128, (1.0, 0.22, 0.22), KIRMIZI))
    cr.fill_preserve()
    cr.set_source_rgb(*ALTIN)
    cr.set_line_width(6)
    cr.stroke()
    ay_yildiz(cr, c + 4, c, 230)


def tasarim_B(cr):
    """Bayrak madalyonu ve altında Latin harfleriyle 'Esselam'."""
    c = 256
    cr.arc(c, c, 246, 0, 2 * math.pi)
    cr.set_source(isik(cr, c, c, 246, (1.0, 0.25, 0.25), KOYU_KIRMIZI))
    cr.fill()
    cr.arc(c, c, 234, 0, 2 * math.pi)
    cr.set_source_rgba(1, 1, 1, 0.9)
    cr.set_line_width(5)
    cr.stroke()
    ay_yildiz(cr, c + 6, 200, 250)
    yazi(cr, "Esselam", c, 392, "DejaVu Serif Bold Italic 62", BEYAZ, en=380)


def tasarim_C(cr):
    """Osmanlıca hat ile 'es-Selâm', altında Latin 'Esselam', köşede ay-yıldız."""
    yuvarlak_kare(cr, 8, 8, 496, 496, 96)
    d = cairo.LinearGradient(0, 0, 0, 512)
    d.add_color_stop_rgb(0, 0.10, 0.20, 0.36)
    d.add_color_stop_rgb(1, 0.03, 0.07, 0.16)
    cr.set_source(d)
    cr.fill()
    yuvarlak_kare(cr, 26, 26, 460, 460, 80)
    cr.set_source_rgba(*ALTIN, 0.8)
    cr.set_line_width(5)
    cr.stroke()
    # bayrak şeridi
    cr.save()
    yuvarlak_kare(cr, 8, 8, 496, 496, 96)
    cr.clip()
    cr.rectangle(0, 0, 512, 120)
    cr.set_source_rgb(*KIRMIZI)
    cr.fill()
    ay_yildiz(cr, 256, 64, 130)
    cr.restore()
    yazi(cr, "السلام", 256, 270, "Noto Naskh Arabic Bold 150", ALTIN, en=400)
    yazi(cr, "Esselam", 256, 420, "DejaVu Serif Bold 54", BEYAZ, en=360)


def tasarim_D(cr):
    """Firuze cam Selçuklu yıldızı (uygulamanın teması) ortasında bayrak madalyonu."""
    c = 256
    selcuklu_yildizi(cr, c, c, 248)
    cr.set_source(isik(cr, c, c, 248, (0.70, 0.95, 0.97), (0.05, 0.40, 0.48)))
    cr.fill()
    selcuklu_yildizi(cr, c, c, 248)
    cr.set_source_rgba(1, 1, 1, 0.9)
    cr.set_line_width(5)
    cr.stroke()
    cr.set_source_rgba(*ALTIN, 0.9)
    cr.set_line_width(4)
    kare_yolu(cr, c, c, 190, -math.pi / 2)
    cr.stroke()
    kare_yolu(cr, c, c, 190, -math.pi / 4)
    cr.stroke()
    # parlama
    cr.save()
    selcuklu_yildizi(cr, c, c, 248)
    cr.clip()
    p = cairo.LinearGradient(0, 0, 0, 260)
    p.add_color_stop_rgba(0, 1, 1, 1, 0.45)
    p.add_color_stop_rgba(1, 1, 1, 1, 0)
    cr.set_source(p)
    cr.rectangle(0, 0, 512, 260)
    cr.fill()
    cr.restore()
    cr.arc(c, c, 136, 0, 2 * math.pi)
    cr.set_source(isik(cr, c, c, 136, (1.0, 0.25, 0.25), KIRMIZI))
    cr.fill_preserve()
    cr.set_source_rgb(1, 1, 1)
    cr.set_line_width(6)
    cr.stroke()
    ay_yildiz(cr, c + 4, c, 240)


def tasarim_E(cr):
    """Kırmızı zemin, ortada hat ile 'es-Selâm', üstte ay-yıldız, altta Latin 'Esselam'."""
    c = 256
    yuvarlak_kare(cr, 8, 8, 496, 496, 110)
    cr.set_source(isik(cr, c, c, 330, (1.0, 0.22, 0.22), KOYU_KIRMIZI))
    cr.fill()
    yuvarlak_kare(cr, 26, 26, 460, 460, 94)
    cr.set_source_rgba(1, 1, 1, 0.85)
    cr.set_line_width(4)
    cr.stroke()
    ay_yildiz(cr, c, 112, 150)
    yazi(cr, "السلام", c, 282, "Noto Naskh Arabic Bold 132", BEYAZ, en=390)
    yazi(cr, "Esselam", c, 425, "DejaVu Serif Bold Italic 50", (1, 0.93, 0.8), en=330)


# ---- A + E + D karışımı: Selçuklu yıldızı, üstte hat, altta Latin yazı, firuze cam tonları

MERCAN = (0.91, 0.30, 0.31)            # modern, yumuşak kırmızı (bayrağın birebir tonu değil)
KOYU_MERCAN = (0.66, 0.13, 0.17)


def _yildiz_zemin(cr, ust, alt, kenar=ALTIN):
    c = 256
    selcuklu_yildizi(cr, c, c, 250)
    cr.set_source(isik(cr, c, c, 250, (0.98, 0.86, 0.52), KOYU_ALTIN))
    cr.fill()
    selcuklu_yildizi(cr, c, c, 234)
    cr.set_source(isik(cr, c, c, 234, ust, alt))
    cr.fill()
    cr.set_source_rgba(*kenar, 0.55)
    cr.set_line_width(3)
    kare_yolu(cr, c, c, 206, -math.pi / 2)
    cr.stroke()
    kare_yolu(cr, c, c, 206, -math.pi / 4)
    cr.stroke()
    cr.save()                                  # camsı parlama
    selcuklu_yildizi(cr, c, c, 234)
    cr.clip()
    p = cairo.LinearGradient(0, 30, 0, 250)
    p.add_color_stop_rgba(0, 1, 1, 1, 0.35)
    p.add_color_stop_rgba(1, 1, 1, 1, 0)
    cr.set_source(p)
    cr.arc(c, -120, 380, 0, 2 * math.pi)
    cr.fill()
    cr.restore()


def _yazilar(cr, hat_renk, latin_renk):
    yazi(cr, "السلام", 256, 148, "Noto Naskh Arabic Bold 70", hat_renk, en=210)
    yazi(cr, "Esselam", 256, 378, "Z003 Medium Italic 74", latin_renk, en=250)


def tasarim_F1(cr):
    """Firuze cam yıldız, beyaz ay-yıldız, üstte altın hat, altta Latin."""
    _yildiz_zemin(cr, (0.55, 0.90, 0.93), (0.04, 0.38, 0.46))
    ay_yildiz(cr, 262, 262, 150)
    _yazilar(cr, (1.0, 0.86, 0.45), BEYAZ)


def tasarim_F2(cr):
    """Firuze cam yıldız, ortada mercan kırmızısı madalyon, üstte hat, altta Latin."""
    _yildiz_zemin(cr, (0.55, 0.90, 0.93), (0.04, 0.38, 0.46))
    cr.arc(256, 262, 66, 0, 2 * math.pi)
    cr.set_source(isik(cr, 256, 262, 66, (1.0, 0.50, 0.48), KOYU_MERCAN))
    cr.fill_preserve()
    cr.set_source_rgb(*ALTIN)
    cr.set_line_width(4)
    cr.stroke()
    ay_yildiz(cr, 259, 262, 112)
    _yazilar(cr, (1.0, 0.86, 0.45), BEYAZ)


def tasarim_F3(cr):
    """Koyu petrol yeşili yıldız, büyük beyaz ay-yıldız, altın hat, krem Latin."""
    _yildiz_zemin(cr, (0.16, 0.52, 0.58), (0.02, 0.17, 0.22))
    ay_yildiz(cr, 262, 262, 205)
    _yazilar(cr, (0.98, 0.84, 0.48), (1.0, 0.96, 0.88))


TASARIMLAR = {
    "A": ("Selçuklu yıldızı + bayrak", tasarim_A),
    "B": ("Bayrak + Esselam", tasarim_B),
    "C": ("Hat + Latin + bayrak şeridi", tasarim_C),
    "D": ("Cam Selçuklu yıldızı + bayrak", tasarim_D),
    "E": ("Kırmızı zemin, hat + Latin", tasarim_E),
    "F1": ("Firuze yıldız, beyaz ay-yıldız", tasarim_F1),
    "F2": ("Firuze yıldız, mercan madalyon", tasarim_F2),
    "F3": ("Petrol yeşili, beyaz ay-yıldız", tasarim_F3),
}


def ciz(harf, boyut, yol):
    yuzey = cairo.ImageSurface(cairo.FORMAT_ARGB32, boyut, boyut)
    cr = cairo.Context(yuzey)
    cr.scale(boyut / 512, boyut / 512)
    TASARIMLAR[harf][1](cr)
    yuzey.write_to_png(str(yol))


def karsilastirma(yol, harfler=None):
    secili = {h: TASARIMLAR[h] for h in (harfler or TASARIMLAR)}
    en, boy = len(secili) * 300 + 40, 560
    yuzey = cairo.ImageSurface(cairo.FORMAT_ARGB32, en, boy)
    cr = cairo.Context(yuzey)
    cr.set_source_rgb(0.93, 0.94, 0.96)
    cr.paint()
    cr.set_source_rgb(0.16, 0.18, 0.22)
    cr.rectangle(0, 400, en, 160)
    cr.fill()
    for i, (harf, (ad, fn)) in enumerate(secili.items()):
        x = 20 + i * 300
        cr.save()
        cr.translate(x + 22, 30)
        cr.scale(256 / 512, 256 / 512)
        fn(cr)
        cr.restore()
        yazi(cr, f"{harf}", x + 150, 318, "DejaVu Sans Bold 26", (0.1, 0.1, 0.1), golge=False)
        yazi(cr, ad, x + 150, 358, "DejaVu Sans 15", (0.2, 0.2, 0.2), golge=False, en=280)
        # koyu zeminde küçük boyutlar (menüde / görev çubuğunda nasıl görünür)
        for s, dx in ((96, 20), (48, 150), (24, 230)):
            cr.save()
            cr.translate(x + dx, 430 + (96 - s) / 2)
            cr.scale(s / 512, s / 512)
            fn(cr)
            cr.restore()
    yuzey.write_to_png(str(yol))


if __name__ == "__main__":
    if len(sys.argv) >= 4:
        ciz(sys.argv[1], int(sys.argv[2]), sys.argv[3])
    else:
        klasor = Path(__file__).resolve().parent / "simgeler"
        klasor.mkdir(exist_ok=True)
        for h in TASARIMLAR:
            ciz(h, 512, klasor / f"simge_{h}.png")
        karsilastirma(klasor / "karsilastirma.png", ["A", "B", "C", "D", "E"])
        karsilastirma(klasor / "karsilastirma_F.png", ["F1", "F2", "F3"])
        print(klasor / "karsilastirma_F.png")
