"""Esselam — Selçuklu yıldızı biçiminde, kristal cam arayüz.

Pencere kare değildir: yalnızca sekiz köşeli yıldızın kendisi görünür ve tıklanır.
Cama dokununca cam (tema olarak) kırılır, parçalar saçılır ve geri birleşir.
"""
import math
import random
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

import ayarlar  # noqa: E402

BOYUT = 480            # pencere
R = 222                # yıldızın dış yarıçapı
R_IC = R * math.cos(math.pi / 4) / math.cos(math.pi / 8)   # iç köşeler (iki karenin kesişimi)
DUGME_R = 24
DUGME_UZAKLIK = R * 0.815

FIRUZE = (0.16, 0.78, 0.78)
ALTIN = (0.96, 0.80, 0.38)
LACIVERT = (0.06, 0.16, 0.26)


# ------------------------------------------------------------------ geometri

def yildiz_noktalari(cx, cy, r_dis=R, r_ic=R_IC, aci0=-math.pi / 2):
    noktalar = []
    for i in range(16):
        r = r_dis if i % 2 == 0 else r_ic
        a = aci0 + i * math.pi / 8
        noktalar.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return noktalar


def kare_noktalari(cx, cy, r, aci0):
    return [(cx + r * math.cos(aci0 + i * math.pi / 2), cy + r * math.sin(aci0 + i * math.pi / 2))
            for i in range(4)]


def yol(cr, noktalar):
    cr.move_to(*noktalar[0])
    for p in noktalar[1:]:
        cr.line_to(*p)
    cr.close_path()


def icinde_mi(x, y, poligon):
    ic = False
    j = len(poligon) - 1
    for i in range(len(poligon)):
        xi, yi = poligon[i]
        xj, yj = poligon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            ic = not ic
        j = i
    return ic


def bolge(poligon, yukseklik, adim=2):
    """Yıldız biçimli tıklama bölgesi: yıldızın dışındaki boşluk masaüstüne geçer."""
    dikdortgenler = []
    for y in range(0, yukseklik, adim):
        yy = y + adim / 2
        kesisim = []
        j = len(poligon) - 1
        for i in range(len(poligon)):
            xi, yi = poligon[i]
            xj, yj = poligon[j]
            if (yi > yy) != (yj > yy):
                kesisim.append(xi + (yy - yi) * (xj - xi) / (yj - yi))
            j = i
        kesisim.sort()
        for a, b in zip(kesisim[0::2], kesisim[1::2]):
            dikdortgenler.append(cairo.RectangleInt(int(a), y, int(math.ceil(b - a)) + 1, adim))
    return cairo.Region(dikdortgenler)


# ------------------------------------------------------------------ çizim parçaları

def metin(cr, yazi, x, y, boyut=12, renk=(1, 1, 1, 0.95), genislik=None, kalin=False,
          font="Cantarell", satir=0, hiza=Pango.Alignment.CENTER):
    duzen = PangoCairo.create_layout(cr)
    ft = Pango.FontDescription(f"{font} {'Bold ' if kalin else ''}{boyut}")
    duzen.set_font_description(ft)
    duzen.set_alignment(hiza)
    if genislik:
        duzen.set_width(int(genislik * Pango.SCALE))
        duzen.set_wrap(Pango.WrapMode.WORD_CHAR)
        if satir:
            duzen.set_height(-satir)
            duzen.set_ellipsize(Pango.EllipsizeMode.END)
    duzen.set_text(yazi, -1)
    g, y_ = duzen.get_pixel_size()
    sol = x - (genislik if genislik else g) / 2
    # okunurluk için hafif gölge
    cr.set_source_rgba(0, 0, 0, 0.35)
    cr.move_to(sol + 1, y + 1)
    PangoCairo.show_layout(cr, duzen)
    cr.set_source_rgba(*renk)
    cr.move_to(sol, y)
    PangoCairo.show_layout(cr, duzen)
    return y_


_SIMGE = []


def _simge_yuzeyi():
    """Uygulama simgesinin PNG'si (kurulu simge ya da proje klasöründeki)."""
    if not _SIMGE:
        from pathlib import Path
        adaylar = [Path(__file__).resolve().parent / "simge.png",
                   Path(__file__).resolve().parent / "simgeler" / "esselam-256.png",
                   Path.home() / ".local/share/icons/hicolor/256x256/apps/esselam.png"]
        yuzey = None
        for yol in adaylar:
            if yol.exists():
                try:
                    yuzey = cairo.ImageSurface.create_from_png(str(yol))
                    break
                except Exception:
                    continue
        _SIMGE.append(yuzey)
    return _SIMGE[0]


def logo(cr, cx, cy, olcek=1.0):
    """Ortadaki amblem: uygulamanın simgesi (yoksa küçük ay-yıldız madalyonu)."""
    yuzey = _simge_yuzeyi()
    boyut = 96 * olcek
    if yuzey:
        cr.save()
        cr.translate(cx - boyut / 2, cy - boyut / 2)
        cr.scale(boyut / yuzey.get_width(), boyut / yuzey.get_height())
        cr.set_source_surface(yuzey, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
        cr.restore()
        return
    import simge_tasarim
    r = 40 * olcek
    cr.save()
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.set_source_rgb(0.04, 0.30, 0.36)
    cr.fill()
    simge_tasarim.ay_yildiz(cr, cx + r * 0.03, cy, r * 1.76)
    cr.restore()


def cam_govde(cr, cx, cy, parlama=0.0, parlama_renk=FIRUZE, olcek=1.0):
    """Kristal cam yıldız: buzlu gövde, geçmeli kareler, iç rozet, parlak kenar."""
    rd, ri = R * olcek, R_IC * olcek
    yildiz = yildiz_noktalari(cx, cy, rd, ri)

    # dış ışıma (dinlerken / konuşurken nabız gibi atar)
    if parlama > 0:
        for i in range(6, 0, -1):
            cr.save()
            yol(cr, yildiz_noktalari(cx, cy, rd + i * 3.5 * olcek, ri + i * 3.5 * olcek))
            cr.set_source_rgba(*parlama_renk, 0.05 * parlama)
            cr.fill()
            cr.restore()

    # gövde
    yol(cr, yildiz)
    cr.set_source_rgba(*LACIVERT, 0.58)
    cr.fill_preserve()
    grad = cairo.LinearGradient(cx - rd, cy - rd, cx + rd, cy + rd)
    grad.add_color_stop_rgba(0.0, 1, 1, 1, 0.34)
    grad.add_color_stop_rgba(0.45, 0.70, 0.88, 1.0, 0.10)
    grad.add_color_stop_rgba(1.0, 0.85, 0.95, 1.0, 0.24)
    cr.set_source(grad)
    cr.fill()

    cr.save()
    yol(cr, yildiz)
    cr.clip()

    # geçmeli iki kare (Selçuklu yıldızının kendisi) — bant gibi
    for aci in (-math.pi / 2, -math.pi / 4):
        for genislik, renk in ((7 * olcek, (1, 1, 1, 0.10)), (1.6 * olcek, (*ALTIN, 0.55))):
            yol(cr, kare_noktalari(cx, cy, rd * 0.93, aci + math.pi / 4))
            cr.set_line_width(genislik)
            cr.set_source_rgba(*renk)
            cr.stroke()

    # iç sekizgen çerçeve ve küçük rozet
    ic8 = yildiz_noktalari(cx, cy, ri * 0.92, ri * 0.92 * math.cos(math.pi / 8), -math.pi / 2)
    yol(cr, ic8[::2])
    cr.set_line_width(1.2 * olcek)
    cr.set_source_rgba(*FIRUZE, 0.45)
    cr.stroke()
    for aci in (-math.pi / 2, -math.pi / 4):
        yol(cr, kare_noktalari(cx, cy, ri * 0.86, aci + math.pi / 4))
        cr.set_line_width(0.8 * olcek)
        cr.set_source_rgba(1, 1, 1, 0.13)
        cr.stroke()

    # yansıyan ışık (sol üstten)
    vurgu = cairo.RadialGradient(cx - rd * 0.45, cy - rd * 0.55, 0, cx - rd * 0.45, cy - rd * 0.55, rd * 0.95)
    vurgu.add_color_stop_rgba(0, 1, 1, 1, 0.30)
    vurgu.add_color_stop_rgba(1, 1, 1, 1, 0.0)
    cr.set_source(vurgu)
    cr.paint()
    # cam kesiti parıltısı
    cr.move_to(cx - rd, cy - rd * 0.15)
    cr.line_to(cx + rd * 0.2, cy - rd)
    cr.line_to(cx + rd * 0.38, cy - rd)
    cr.line_to(cx - rd, cy + rd * 0.05)
    cr.close_path()
    cr.set_source_rgba(1, 1, 1, 0.07)
    cr.fill()
    cr.restore()

    # kenar: dışta beyaz parlak, içte ince firuze
    yol(cr, yildiz)
    cr.set_line_join(cairo.LINE_JOIN_MITER)
    cr.set_line_width(2.2 * olcek)
    cr.set_source_rgba(1, 1, 1, 0.85)
    cr.stroke()
    yol(cr, yildiz_noktalari(cx, cy, rd - 6 * olcek, ri - 5 * olcek))
    cr.set_line_width(1 * olcek)
    cr.set_source_rgba(*FIRUZE, 0.55)
    cr.stroke()


def simge_ciz(cr, boyut, tasarim=None):
    """Uygulama simgesi (tasarımlar simge_tasarim.py içinde; Ayarlar'dan seçilir)."""
    import simge_tasarim
    tasarim = tasarim or ayarlar.yukle().get("simge", "F3")
    cr.save()
    cr.scale(boyut / 512, boyut / 512)
    simge_tasarim.TASARIMLAR.get(tasarim, simge_tasarim.TASARIMLAR["D"])[1](cr)
    cr.restore()


# ------------------------------------------------------------------ simgeler (düğmeler)

_RESIMLER = {}


def resim_pixbuf(tur, boyut=22):
    """'dosya:/yol.png' ya da 'uygulama:org.gnome.Calculator' simgesini pixbuf olarak (önbellekli)."""
    anahtar = (tur, boyut)
    if anahtar not in _RESIMLER:
        pb = None
        try:
            from gi.repository import GdkPixbuf
            if tur.startswith("dosya:"):
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(tur[6:], boyut, boyut, True)
            elif tur.startswith("uygulama:"):
                from gi.repository import Gio
                bilgi = Gio.DesktopAppInfo.new(tur[9:] + ".desktop")
                gicon = bilgi.get_icon() if bilgi else None
                if gicon:
                    tema = Gtk.IconTheme.get_default()
                    bilgi_ = tema.lookup_by_gicon(gicon, boyut, Gtk.IconLookupFlags.FORCE_SIZE)
                    pb = bilgi_.load_icon() if bilgi_ else None
        except Exception:
            pb = None
        _RESIMLER[anahtar] = pb
    return _RESIMLER[anahtar]


def resim_unut():
    _RESIMLER.clear()


SECILEBILIR_SIMGELER = [  # ayarlarda kısayol düğmesine verilebilecek çizimler
    ("devlet", "Devlet binası"), ("kitap", "Kitap"), ("cami", "Cami"), ("internet", "Dünya (internet)"),
    ("youtube", "Oynat (video)"), ("oyun", "Oyun kolu"), ("muzik", "Müzik"), ("posta", "Mektup"),
    ("ev", "Ev"), ("haber", "Gazete"), ("kalp", "Kalp"), ("yildiz", "Yıldız"), ("cicek", "Çiçek"),
]


def ikon(cr, tur, x, y, s=1.0, harf=""):
    if tur.startswith(("dosya:", "uygulama:")):  # kullanıcının resmi ya da uygulamanın kendi simgesi
        boyut = int(22 * s)
        pb = resim_pixbuf(tur, boyut)
        if pb:
            cr.save()
            cr.arc(x, y, boyut / 2 + 1, 0, 2 * math.pi)
            cr.clip()
            Gdk.cairo_set_source_pixbuf(cr, pb, x - pb.get_width() / 2, y - pb.get_height() / 2)
            cr.paint()
            cr.restore()
            return
        tur = "harf"
    if tur == "harf":                  # özel kısayol: adın ilk harfi
        metin(cr, (harf or "?")[:1].replace("i", "İ").upper(), x, y - 10, 13, kalin=True)
        return
    cr.save()
    cr.translate(x, y)
    cr.scale(s, s)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_source_rgba(1, 1, 1, 0.95)
    cr.set_line_width(2)
    if tur == "dinle":                 # mikrofon
        cr.new_path()
        cr.arc(0, -3, 4.5, math.pi, 0)
        cr.line_to(4.5, 1)
        cr.arc(0, 1, 4.5, 0, math.pi)
        cr.close_path()
        cr.fill()
        cr.arc(0, 0, 8, 0.15 * math.pi, 0.85 * math.pi)
        cr.stroke()
        cr.move_to(0, 8)
        cr.line_to(0, 12)
        cr.stroke()
    elif tur == "youtube":             # oynat
        cr.move_to(-5, -7)
        cr.line_to(8, 0)
        cr.line_to(-5, 7)
        cr.close_path()
        cr.set_source_rgba(1, 0.35, 0.35, 0.95)
        cr.fill()
    elif tur == "cicek":               # yıldız çiçeği
        for i in range(8):
            a = i * math.pi / 4
            cr.move_to(2.5 * math.cos(a), 2.5 * math.sin(a))
            cr.line_to((9 if i % 2 == 0 else 6) * math.cos(a), (9 if i % 2 == 0 else 6) * math.sin(a))
        cr.set_source_rgba(*ALTIN, 1)
        cr.set_line_width(2.4)
        cr.stroke()
    elif tur == "internet":            # küre
        cr.arc(0, 0, 9, 0, 2 * math.pi)
        cr.stroke()
        cr.save()
        cr.scale(0.45, 1)
        cr.arc(0, 0, 9, 0, 2 * math.pi)
        cr.restore()
        cr.stroke()
        cr.move_to(-9, 0)
        cr.line_to(9, 0)
        cr.stroke()
    elif tur == "devlet":              # sütunlu devlet binası
        cr.move_to(-10, -4)
        cr.line_to(0, -10)
        cr.line_to(10, -4)
        cr.close_path()
        cr.fill()
        for x in (-7, -2.3, 2.3, 7):
            cr.move_to(x, -2)
            cr.line_to(x, 6)
        cr.set_line_width(2.2)
        cr.stroke()
        cr.rectangle(-10.5, 7, 21, 2.6)
        cr.fill()
    elif tur == "kitap":               # açık kitap
        for yon in (-1, 1):
            cr.move_to(0, -5)
            cr.curve_to(yon * 3, -8, yon * 7, -8, yon * 10, -6)
            cr.line_to(yon * 10, 7)
            cr.curve_to(yon * 7, 5, yon * 3, 5, 0, 8)
            cr.close_path()
        cr.set_line_width(1.8)
        cr.stroke()
        cr.move_to(0, -5)
        cr.line_to(0, 8)
        cr.stroke()
    elif tur == "cami":                # kubbe, minare ve hilal
        cr.arc(-1, 3, 7, math.pi, 0)
        cr.close_path()
        cr.fill()
        cr.rectangle(-9, 3, 16, 6)
        cr.fill()
        cr.rectangle(8.5, -7, 2.6, 16)
        cr.fill()
        cr.move_to(8.5, -7)
        cr.line_to(9.8, -11)
        cr.line_to(11.1, -7)
        cr.close_path()
        cr.fill()
        cr.set_line_width(1.4)
        cr.arc(-1, -7.5, 2.6, 0.6 * math.pi, 1.6 * math.pi)
        cr.stroke()
    elif tur == "oyun":                # oyun kolu
        cr.move_to(-8, -5)
        cr.line_to(8, -5)
        cr.curve_to(12, -5, 13, 7, 9, 7)
        cr.curve_to(6, 7, 5, 3, 0, 3)
        cr.curve_to(-5, 3, -6, 7, -9, 7)
        cr.curve_to(-13, 7, -12, -5, -8, -5)
        cr.close_path()
        cr.set_line_width(1.8)
        cr.stroke()
        cr.move_to(-8, -1)
        cr.line_to(-4, -1)
        cr.move_to(-6, -3)
        cr.line_to(-6, 1)
        cr.stroke()
        for px, py in ((5, -2), (8, 0)):
            cr.arc(px, py, 1.2, 0, 2 * math.pi)
            cr.fill()
    elif tur == "muzik":               # çift nota
        cr.move_to(-4, 6)
        cr.line_to(-4, -7)
        cr.line_to(7, -9)
        cr.line_to(7, 4)
        cr.set_line_width(2)
        cr.stroke()
        for px, py in ((-6.5, 6), (4.5, 4)):
            cr.save()
            cr.translate(px, py)
            cr.scale(1.3, 1)
            cr.arc(0, 0, 2.5, 0, 2 * math.pi)
            cr.restore()
            cr.fill()
    elif tur == "posta":               # zarf
        cr.rectangle(-10, -7, 20, 14)
        cr.move_to(-10, -7)
        cr.line_to(0, 1)
        cr.line_to(10, -7)
        cr.set_line_width(1.8)
        cr.stroke()
    elif tur == "ev":
        cr.move_to(-10, -1)
        cr.line_to(0, -10)
        cr.line_to(10, -1)
        cr.move_to(-7, -3)
        cr.line_to(-7, 9)
        cr.line_to(7, 9)
        cr.line_to(7, -3)
        cr.set_line_width(2)
        cr.stroke()
        cr.rectangle(-2, 3, 4, 6)
        cr.fill()
    elif tur == "haber":               # gazete
        cr.rectangle(-9, -8, 18, 16)
        cr.set_line_width(1.8)
        cr.stroke()
        cr.rectangle(-6, -5, 6, 5)
        cr.fill()
        for py in (-4, -1, 3, 6):
            cr.move_to(2 if py < 1 else -6, py)
            cr.line_to(6, py)
        cr.set_line_width(1.3)
        cr.stroke()
    elif tur == "kalp":
        cr.move_to(0, 8)
        cr.curve_to(-14, -1, -6, -12, 0, -4)
        cr.curve_to(6, -12, 14, -1, 0, 8)
        cr.set_source_rgba(1, 0.45, 0.5, 0.95)
        cr.fill()
    elif tur == "yildiz":              # beş köşeli yıldız
        for i in range(10):
            r = 10 if i % 2 == 0 else 4.2
            a = -math.pi / 2 + i * math.pi / 5
            (cr.move_to if i == 0 else cr.line_to)(r * math.cos(a), r * math.sin(a))
        cr.close_path()
        cr.set_source_rgba(*ALTIN, 1)
        cr.fill()
    elif tur == "kapat":
        for a, b in (((-6, -6), (6, 6)), ((6, -6), (-6, 6))):
            cr.move_to(*a)
            cr.line_to(*b)
        cr.set_line_width(2.4)
        cr.stroke()
    elif tur == "gizle":
        cr.move_to(-7, 3)
        cr.line_to(7, 3)
        cr.set_line_width(2.4)
        cr.stroke()
    elif tur == "ayarlar":             # dişli
        for i in range(8):
            a = i * math.pi / 4
            cr.move_to(6 * math.cos(a), 6 * math.sin(a))
            cr.line_to(10 * math.cos(a), 10 * math.sin(a))
        cr.set_line_width(3)
        cr.stroke()
        cr.arc(0, 0, 6.5, 0, 2 * math.pi)
        cr.set_line_width(2.4)
        cr.stroke()
        cr.arc(0, 0, 2.2, 0, 2 * math.pi)
        cr.fill()
    elif tur == "hakkinda":
        cr.arc(0, -7, 1.8, 0, 2 * math.pi)
        cr.fill()
        cr.move_to(0, -2)
        cr.line_to(0, 8)
        cr.set_line_width(2.6)
        cr.stroke()
    cr.restore()


DUGMELER = [  # saat yönünde, en üstten başlayarak — her biri yıldızın bir köşesinde
    ("dinle", "Dinle"),
    ("kisayol1", "1. kısayol"),
    ("kisayol2", "2. kısayol"),
    ("kisayol3", "3. kısayol"),
    ("kapat", "Kapat"),
    ("gizle", "Simge durumuna küçült"),
    ("ayarlar", "Ayarlar"),
    ("hakkinda", "Hakkında"),
]


# ------------------------------------------------------------------ cam kırılması

class Kirilma:
    """Dokunulan noktadan çatlayıp saçılan, sonra geri birleşen cam parçaları."""
    CATLAK, SACIL, BEKLE, BIRLES = 0.14, 0.62, 0.18, 0.55

    def __init__(self, kare, px, py, poligon):
        self.kare, self.px, self.py = kare, px, py
        self.basla = time.monotonic()
        self.parcalar = []
        sinir = []
        for i in range(len(poligon)):
            a, b = poligon[i], poligon[(i + 1) % len(poligon)]
            for t in (0, 1 / 3, 2 / 3):
                sinir.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        self.catlaklar = sinir
        for i in range(len(sinir)):
            b1, b2 = sinir[i], sinir[(i + 1) % len(sinir)]
            t1, t2 = random.uniform(0.25, 0.6), random.uniform(0.25, 0.6)
            q1 = (px + (b1[0] - px) * t1, py + (b1[1] - py) * t1)
            q2 = (px + (b2[0] - px) * t2, py + (b2[1] - py) * t2)
            self._ekle([(px, py), q1, q2])
            self._ekle([q1, b1, b2, q2])

    def _ekle(self, nokta):
        mx = sum(p[0] for p in nokta) / len(nokta)
        my = sum(p[1] for p in nokta) / len(nokta)
        dx, dy = mx - self.px, my - self.py
        d = math.hypot(dx, dy) or 1
        hiz = random.uniform(160, 420) * (1.25 - min(d, 220) / 400)
        self.parcalar.append({
            "n": nokta, "m": (mx, my),
            "v": (dx / d * hiz + random.uniform(-40, 40), dy / d * hiz + random.uniform(-90, 20)),
            "w": random.uniform(-4, 4),
        })

    @property
    def sure(self):
        return self.CATLAK + self.SACIL + self.BEKLE + self.BIRLES

    def bitti(self):
        return time.monotonic() - self.basla >= self.sure

    def ciz(self, cr):
        t = time.monotonic() - self.basla
        if t < self.CATLAK:
            cr.set_source_surface(self.kare, 0, 0)
            cr.paint()
            u = t / self.CATLAK
            cr.set_line_width(1.1)
            for i, (bx, by) in enumerate(self.catlaklar):
                if i % 2:
                    continue
                cr.move_to(self.px, self.py)
                cr.line_to(self.px + (bx - self.px) * u, self.py + (by - self.py) * u)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.stroke()
            return
        if t < self.CATLAK + self.SACIL + self.BEKLE:
            s = min(t - self.CATLAK, self.SACIL)
            alfa = max(0.0, 1 - s / self.SACIL) ** 1.3
        else:
            u = min(1.0, (t - self.CATLAK - self.SACIL - self.BEKLE) / self.BIRLES)
            u = 1 - (1 - u) ** 3                  # yumuşak yerine oturma
            s = self.SACIL * (1 - u)
            alfa = u
        for p in self.parcalar:
            mx, my = p["m"]
            ox = p["v"][0] * s
            oy = p["v"][1] * s + 520 * s * s
            cr.save()
            cr.translate(mx + ox, my + oy)
            cr.rotate(p["w"] * s)
            cr.translate(-mx, -my)
            yol(cr, p["n"])
            cr.clip_preserve()
            cr.set_source_surface(self.kare, 0, 0)
            cr.paint_with_alpha(alfa)
            cr.set_source_rgba(1, 1, 1, 0.55 * alfa)
            cr.set_line_width(0.8)
            cr.stroke()
            cr.restore()


# ------------------------------------------------------------------ pencere

class YildizPencere(Gtk.Window):
    def __init__(self, uygulama, asistan):
        super().__init__(application=uygulama, title=ayarlar.UYGULAMA_ADI)
        self.asistan = asistan
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_default_size(BOYUT, BOYUT)
        self.set_icon_name("esselam")
        self.set_keep_above(True)
        gorsel = self.get_screen().get_rgba_visual()
        if gorsel:
            self.set_visual(gorsel)

        self.cx = self.cy = BOYUT / 2
        self.poligon = yildiz_noktalari(self.cx, self.cy)
        self.dugmeler = []
        for i, (tur, ad) in enumerate(DUGMELER):
            a = -math.pi / 2 + i * math.pi / 4
            self.dugmeler.append((tur, ad, self.cx + DUGME_UZAKLIK * math.cos(a),
                                  self.cy + DUGME_UZAKLIK * math.sin(a)))

        self.gorunum = "ana"          # ana | ayarlar | hakkinda | indirme
        self.durum = "Hazırlanıyor…"
        self.yazi = ""                # duyulan söz veya cevap
        self.yazi_cevap = False
        self.ipucu = ""
        self.ilerleme = 0.0
        self.dinliyor = False
        self.konusuyor = False
        self.uzerinde = None
        self.kirilma = None
        self._basili = None
        self._ayar_alanlari = []

        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self._ciz)
        self.connect("button-press-event", self._bas)
        self.connect("button-release-event", self._birak)
        self.connect("motion-notify-event", self._hareket)
        self.connect("leave-notify-event", self._ayril)
        self.connect("realize", self._hazir)
        GLib.timeout_add(33, self._tik)

    def _hazir(self, *_):
        self.input_shape_combine_region(bolge(self.poligon, BOYUT))

    def _tik(self):
        if self.kirilma or self.dinliyor or self.konusuyor or self.gorunum == "indirme":
            self.queue_draw()
            if self.kirilma and self.kirilma.bitti():
                self.kirilma = None
        return True

    # -------------------------------------------------- dışarıdan çağrılanlar
    def durum_yaz(self, durum=None, yazi=None, cevap=False):
        if durum is not None:
            self.durum = durum
        if yazi is not None:
            self.yazi, self.yazi_cevap = yazi, cevap
        self.queue_draw()

    def kir(self, x=None, y=None):
        if self.kirilma:
            return
        x = self.cx + random.uniform(-30, 30) if x is None else x
        y = self.cy + random.uniform(-30, 30) if y is None else y
        kare = cairo.ImageSurface(cairo.FORMAT_ARGB32, BOYUT, BOYUT)
        cr = cairo.Context(kare)
        self._ciz_hepsi(cr, parlama=False)
        self.kirilma = Kirilma(kare, x, y, self.poligon)
        self.queue_draw()

    # -------------------------------------------------- çizim
    def _ciz(self, _w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self.kirilma:
            self.kirilma.ciz(cr)
        else:
            self._ciz_hepsi(cr)
        return False

    def _ciz_hepsi(self, cr, parlama=True):
        nabiz = 0.0
        renk = FIRUZE
        if parlama and (self.dinliyor or self.konusuyor):
            nabiz = 0.55 + 0.45 * math.sin(time.monotonic() * (5 if self.dinliyor else 8))
            renk = FIRUZE if self.dinliyor else ALTIN
        cam_govde(cr, self.cx, self.cy, nabiz, renk)
        self._ciz_dugmeler(cr)
        {"ana": self._ciz_ana, "ayarlar": self._ciz_ayarlar,
         "hakkinda": self._ciz_hakkinda, "indirme": self._ciz_indirme,
         "tanisma": self._ciz_tanisma}[self.gorunum](cr)

    def _ciz_dugmeler(self, cr):
        for tur, _ad, x, y in self.dugmeler:
            etkin = (tur == "dinle" and self.dinliyor) or self.uzerinde == tur
            cr.arc(x, y, DUGME_R, 0, 2 * math.pi)
            g = cairo.RadialGradient(x - 8, y - 10, 2, x, y, DUGME_R)
            g.add_color_stop_rgba(0, 1, 1, 1, 0.50 if etkin else 0.30)
            g.add_color_stop_rgba(1, *(FIRUZE if etkin else (0.6, 0.8, 1.0)), 0.30 if etkin else 0.10)
            cr.set_source(g)
            cr.fill_preserve()
            cr.set_line_width(1.4)
            cr.set_source_rgba(1, 1, 1, 0.75 if etkin else 0.5)
            cr.stroke()
            if tur.startswith("kisayol"):
                k = self._kisayol(tur)
                ikon(cr, k.get("simge", "harf"), x, y, 0.95, harf=k.get("ad", ""))
            else:
                ikon(cr, tur, x, y, 0.95)

    def _ciz_ana(self, cr):
        cx, cy = self.cx, self.cy
        logo(cr, cx, cy - 62)
        metin(cr, "ESSELAM", cx, cy - 18, 10, (1, 1, 1, 0.8), kalin=True)
        metin(cr, self.ipucu or self.durum, cx, cy + 6, 10.5, (*FIRUZE, 1) if self.dinliyor else (1, 1, 1, 0.85),
              genislik=250, satir=2)
        if self.yazi:
            renk = (*ALTIN, 1) if self.yazi_cevap else (1, 1, 1, 0.95)
            onek = "" if self.yazi_cevap else "“"
            sonek = "" if self.yazi_cevap else "”"
            metin(cr, onek + self.yazi + sonek, cx, cy + 46, 11.5, renk, genislik=240, satir=4)

    def _ciz_hakkinda(self, cr):
        cx, cy = self.cx, self.cy
        logo(cr, cx, cy - 78, 0.8)
        metin(cr, f"{ayarlar.UYGULAMA_ADI}  {ayarlar.SURUM}", cx, cy - 40, 13, kalin=True)
        metin(cr, ayarlar.HAKKINDA, cx, cy - 12, 11, (*ALTIN, 1), genislik=250)
        metin(cr, "Ücretsiz • İnternetsiz çalışır • Pardus için",
              cx, cy + 42, 9.5, (1, 1, 1, 0.75), genislik=250)
        # Bilge lisansı (bilge-community-1.0, madde 2): Bilge'yi kullanabilen ürün bu notu "hakkında" sayfasında
        # göstermeli. Bilge kurulu olmasa da Esselam onu kullanabildiği için her zaman gösterilir.
        metin(cr, "Built with Bilge — bilge.gov.tr/license", cx, cy + 60, 8.5, (1, 1, 1, 0.6), genislik=250)
        # veri kaynaklarının istediği atıflar (Open-Meteo: CC BY 4.0; ExchangeRate-API: atıf şartı)
        metin(cr, "Hava: Open-Meteo.com • Kur: ExchangeRate-API", cx, cy + 75, 7.5, (1, 1, 1, 0.55),
              genislik=260)
        metin(cr, "Geri dönmek için dokunun", cx, cy + 98, 9, (1, 1, 1, 0.55))

    def _ciz_ayarlar(self, cr):
        cx, cy = self.cx, self.cy
        a = self.asistan.ayar
        metin(cr, "Ayarlar", cx, cy - 140, 14, kalin=True)
        satirlar = [
            ("otomatik_baslat", "Bilgisayar açılınca başla", a.get("otomatik_baslat")),
            ("sesli_cevap", "Sesli cevap ver", a.get("sesli_cevap")),
            ("ses", f"Ses: {ayarlar.SES_SECENEKLERI[a['ses']]['ad']}", None),
            ("ad", f"Hitap: {a.get('ad') or '—'}", None),
            ("gelismis_anlama", "Gelişmiş anlama", a.get("gelismis_anlama", True)),
            ("kisayollar", "Kısayol tuşları", None),
            ("ogrenme", "Öğrenme ve komutlarım", None),
            ("bilge", "Bilge yapay zekâsı" + ("  ✓" if a.get("bilge") else ""), None),
        ]
        self._ayar_alanlari = []
        y = cy - 116
        for anahtar, yazi, deger in satirlar:
            x0, g, h = cx - 128, 256, 27
            cr.new_path()
            cr.arc(x0 + h / 2, y + h / 2, h / 2, math.pi / 2, 3 * math.pi / 2)
            cr.arc(x0 + g - h / 2, y + h / 2, h / 2, -math.pi / 2, math.pi / 2)
            cr.close_path()
            cr.set_source_rgba(1, 1, 1, 0.16 if self.uzerinde == anahtar else 0.09)
            cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, 0.35)
            cr.set_line_width(1)
            cr.stroke()
            metin(cr, yazi, x0 + 14 + 90, y + 4, 10, genislik=180, hiza=Pango.Alignment.LEFT)
            if deger is not None:                  # açık/kapalı anahtar
                sx, sy = x0 + g - 42, y + 5
                cr.new_path()
                cr.arc(sx + 8, sy + 8, 8, math.pi / 2, 3 * math.pi / 2)
                cr.arc(sx + 24, sy + 8, 8, -math.pi / 2, math.pi / 2)
                cr.close_path()
                cr.set_source_rgba(*(FIRUZE if deger else (0.5, 0.5, 0.6)), 0.85)
                cr.fill()
                cr.arc(sx + (24 if deger else 8), sy + 8, 6.5, 0, 2 * math.pi)
                cr.set_source_rgba(1, 1, 1, 0.95)
                cr.fill()
            else:
                ok = anahtar in ("ses", "kisayollar", "ogrenme", "bilge")
                metin(cr, "›" if ok else "✎", x0 + g - 26, y + 2 if ok else y + 3, 13 if ok else 11, kalin=ok)
            self._ayar_alanlari.append((anahtar, x0, y, g, h))
            y += 30
        metin(cr, "Geri dönmek için boş yere dokunun", cx, cy + 130, 9, (1, 1, 1, 0.55))

    def _ciz_tanisma(self, cr):
        cx, cy = self.cx, self.cy
        logo(cr, cx, cy - 78, 0.8)
        metin(cr, "Tanışalım", cx, cy - 40, 14, kalin=True)
        metin(cr, self.durum, cx, cy - 12, 11, (*ALTIN, 1), genislik=250, satir=3)
        if self.yazi:
            metin(cr, "“" + self.yazi + "”", cx, cy + 40, 11.5, genislik=240, satir=2)
        metin(cr, "Sesle cevap verin ya da yazmak için cama dokunun", cx, cy + 86, 9,
              (1, 1, 1, 0.6), genislik=230)

    def _ciz_indirme(self, cr):
        cx, cy = self.cx, self.cy
        logo(cr, cx, cy - 50, 0.9)
        r = 62
        cr.set_line_width(4)
        cr.arc(cx, cy - 50, r, 0, 2 * math.pi)
        cr.set_source_rgba(1, 1, 1, 0.15)
        cr.stroke()
        cr.arc(cx, cy - 50, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * self.ilerleme)
        cr.set_source_rgba(*FIRUZE, 0.95)
        cr.stroke()
        metin(cr, "İlk kurulum", cx, cy + 22, 12, kalin=True)
        metin(cr, self.durum, cx, cy + 44, 10, (1, 1, 1, 0.85), genislik=240, satir=3)

    def _kisayol(self, tur):
        try:
            return self.asistan.ayar["kisayollar"][int(tur[-1]) - 1]
        except (AttributeError, KeyError, IndexError, ValueError, TypeError):
            return {}

    # -------------------------------------------------- dokunma / fare
    def _dugme_bul(self, x, y):
        for tur, ad, bx, by in self.dugmeler:
            if math.hypot(x - bx, y - by) <= DUGME_R + 4:
                if tur.startswith("kisayol"):
                    ad = self._kisayol(tur).get("ad", ad)
                return tur, ad
        return None, None

    def _ayar_bul(self, x, y):
        if self.gorunum != "ayarlar":
            return None
        for anahtar, x0, y0, g, h in self._ayar_alanlari:
            if x0 <= x <= x0 + g and y0 <= y <= y0 + h:
                return anahtar
        return None

    def _bas(self, _w, olay):
        if olay.button != 1:
            return False
        self._basili = (olay.x, olay.y, olay.x_root, olay.y_root, olay.time)
        return True

    def _hareket(self, _w, olay):
        if self._basili and (olay.state & Gdk.ModifierType.BUTTON1_MASK):
            x, y, xr, yr, zaman = self._basili
            if math.hypot(olay.x - x, olay.y - y) > 8:
                self._basili = None
                self.begin_move_drag(1, int(xr), int(yr), zaman)   # yıldızı sürükle
            return True
        tur, ad = self._dugme_bul(olay.x, olay.y)
        anahtar = tur or self._ayar_bul(olay.x, olay.y)
        if anahtar != self.uzerinde:
            self.uzerinde = anahtar
            self.ipucu = ad if (tur and self.gorunum == "ana") else ""
            self.queue_draw()
        return True

    def _ayril(self, *_):
        self.uzerinde, self.ipucu = None, ""
        self.queue_draw()

    def _birak(self, _w, olay):
        if not self._basili or olay.button != 1:
            return False
        self._basili = None
        x, y = olay.x, olay.y
        tur, _ = self._dugme_bul(x, y)
        if tur:
            self.ipucu = ""
            self.asistan.dugme(tur)
            return True
        if self.gorunum == "indirme":
            return True
        if self.gorunum == "tanisma":
            if icinde_mi(x, y, self.poligon):
                self.kir(x, y)
                self.asistan.tanisma_yaz()     # adı yazarak söylemek için
            return True
        if self.gorunum == "ayarlar":
            anahtar = self._ayar_bul(x, y)
            if anahtar:
                self.asistan.ayar_degistir(anahtar)
            else:
                self.gorunum = "ana"
            self.queue_draw()
            return True
        if self.gorunum == "hakkinda":
            self.gorunum = "ana"
            self.queue_draw()
            return True
        if icinde_mi(x, y, self.poligon):
            self.kir(x, y)                    # cama dokunuldu: kırıl ve dinle
            self.asistan.dokunuldu()
        return True
