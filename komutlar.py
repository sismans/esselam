"""Esselam — söyleneni anlayıp işi yapan beyin.

Kural tabanlı ve internetsizdir. Ses tanıma bazen "Chrome" yerine "krom" yazar;
bu yüzden takma adlar ve benzerlik ölçüsü kullanılır.
Bilgisayarda Ollama kuruluysa, anlaşılamayan sorular yerel yapay zekâya sorulur
(isteğe bağlı "akıllı mod").
"""
import datetime
import difflib
import json
import os
import random
import re
import time
import shutil
import sqlite3
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------- yardımcılar

def kucult(metin):
    return metin.replace("I", "ı").replace("İ", "i").lower()


DUZELTME = {            # küçük Türkçe ses modelinin sık yaptığı yanlışlar
    "ağaç": "aç", "fire fox": "firefox",
    "ne işin var": "ne işim var", "işin var mı": "işim var mı",
    "alan kur": "alarm kur", "alanı kur": "alarm kur", "alanları iptal": "alarmları iptal",
    "adamları iptal": "alarmları iptal", "es de": "esde", "es-de": "esde", "alanı iptal": "alarmı iptal", "hat sapı": "whatsapp",
}


def sadelestir(metin):
    metin = kucult(metin).replace("i̇", "i")
    metin = re.sub(r"[’'`´]", "", metin)
    metin = re.sub(r"[^\wçğıöşü ]+", " ", metin)
    metin = re.sub(r"\s+", " ", metin).strip()
    for yanlis, dogru in DUZELTME.items():
        metin = re.sub(rf"\b{yanlis}\b", dogru, metin)
    # cümle sonundaki "aç" sık sık "ağaç / taç / araç" diye duyuluyor
    metin = re.sub(r"\b(ağacı|taç|haç|araç|açık|acı)$", "aç", metin)
    if "saat" not in metin:
        metin = re.sub(r"\bkaç$", "aç", metin)
    metin = re.sub(r"\bkapa$", "kapat", metin)
    # "saat 3 te" -> "saat 3te": sayıdan kopan eki geri yapıştır
    metin = re.sub(r"\b(\d+) (te|ta|de|da|e|a|ye|ya|ten|tan|den|dan|e kadar|a kadar)\b", r"\1\2", metin)
    # kekeleme / yankı: "internet ti internet penceresi" -> "internet penceresi"
    metin = re.sub(r"\b(\w{4,})(?: \w{1,3})? \1\b", r"\1", metin)
    # "youtube ya gir" -> "youtubeya gir": marka adından kopan eki geri yapıştır
    metin = re.sub(r"\b(youtube|google|instagram|facebook|twitter|whatsapp) (ya|ye|yı|yi|yu|da|de|ta)\b",
                   r"\1\2", metin)
    # "youtube'a" -> "youtube a" gibi kopan tek harfli ekleri at
    return " ".join(k for k in metin.split() if k not in ("a", "aa", "e", "ee", "ı", "u", "ü", "yı", "yu"))


EKLER = sorted("""
nın nin nun nün ın in un ün dan den tan ten ndan nden da de ta te nda nde
ya ye yı yi yu yü na ne nı ni nu nü a e ı i u ü la le yla yle
""".split(), key=len, reverse=True)


def kok(kelime):
    """Basit ek atma: 'abdülhamitte' -> 'abdülhamit', 'kromu' -> 'krom'."""
    for ek in EKLER:
        if kelime.endswith(ek) and len(kelime) - len(ek) >= 3:
            return kelime[: -len(ek)]
    return kelime


def benzer(a, b, esik=0.78):
    if not a or not b:
        return False
    if a == b or kok(a) == kok(b):
        return True
    return difflib.SequenceMatcher(None, kok(a), kok(b)).ratio() >= esik


def icinde(kelimeler, adaylar, esik=0.78):
    """Cümledeki kelimelerden biri adaylardan birine benziyor mu?"""
    for k in kelimeler:
        for a in adaylar:
            if " " in a:
                continue
            if benzer(k, a, esik):
                return True
    metin = " ".join(kelimeler)
    return any(" " in a and a in metin for a in adaylar)


# ---------------------------------------------------------------- sözlük

TAKMA_AD = {
    "chrome": ["chrome", "krom", "kroma", "gugıl krom", "google chrome", "roma"],
    "youtube": ["youtube", "yutub", "yutup", "yutube", "yu tüp", "yu tub", "yutuba", "youtubea",
                "yotub", "yuttup", "you tube"],
    "firefox": ["firefox", "fayırfoks", "fayrfoks", "firefoks", "ateş tilki", "fire", "fayır"],
    "google": ["google", "gugıl", "gugul", "gogıl"],
}

# Sık girilen siteler: (duyulabilecek adlar, adres, söylenecek ad)
SITELER = {
    "instagram": (["instagram", "instegram", "insta", "instagrama"], "https://www.instagram.com", "Instagram"),
    "whatsapp": (["whatsapp", "vatsap", "watsap", "vatsapp", "whatsap", "wasap"], "https://web.whatsapp.com",
                 "WhatsApp Web"),
    "facebook": (["facebook", "feysbuk", "fesbuk", "feysbuk"], "https://www.facebook.com", "Facebook"),
    "twitter": (["twitter", "tvitır", "tivitır", "twiter"], "https://x.com", "X, yani Twitter"),
    "gmail": (["gmail", "cimeyil", "e-posta", "eposta", "postalarım", "maillerim", "mailimi", "maili",
               "mail", "e-postalarım"], "https://mail.google.com", "e-postalarınızı"),
    "edevlet": (["e-devlet", "edevlet", "devlet"], "https://www.turkiye.gov.tr", "e-Devlet"),
    "haberler": (["haberler", "haberleri", "haber"], "https://news.google.com/?hl=tr&gl=TR&ceid=TR:tr", "haberleri"),
    "hava": (["hava durumu", "havadurumu"], "https://www.google.com/search?q=hava+durumu", "hava durumunu"),
    "harita": (["harita", "haritalar", "haritayı", "haritaları"], "https://www.google.com/maps", "haritayı"),
    "vikipedi": (["vikipedi", "wikipedia", "vikipediyi"], "https://tr.wikipedia.org", "Vikipedi'yi"),
    "tiktok": (["tiktok", "tik tok"], "https://www.tiktok.com", "TikTok"),
    "spotify": (["spotify", "spotifay", "spotifayı"], "https://open.spotify.com", "Spotify"),
    "netflix": (["netflix", "netfliks", "netfliksi"], "https://www.netflix.com", "Netflix"),
    "telegram": (["telegram", "telgram"], "https://web.telegram.org", "Telegram"),
    "linkedin": (["linkedin", "linkedine", "lingedin"], "https://www.linkedin.com", "LinkedIn"),
    "ceviri": (["çeviri", "tercüme", "google çeviri"], "https://translate.google.com/?sl=auto&tl=tr", "Google Çeviri'yi"),
    "eba": (["eba"], "https://www.eba.gov.tr", "EBA'yı"),
    "millet": (["millet kütüphanesi", "millet kütüphanesini", "kütüphane", "kütüphaneyi", "kütüphaneye"],
               "https://www.mk.gov.tr", "Millet Kütüphanesi'ni"),
    "diyanet": (["diyanet", "diyaneti", "diyanete", "diyanetin"], "https://www.diyanet.gov.tr", "Diyanet'i"),
}

BILINEN_UYGULAMA = {
    "chrome": ["google-chrome", "com.google.Chrome"],
    "firefox": ["firefox-esr", "firefox"],
    "dosyalar": ["org.gnome.Nautilus", "nautilus"],
    "terminal": ["org.gnome.Console", "org.gnome.Terminal", "gnome-terminal"],
    "hesap makinesi": ["org.gnome.Calculator", "gnome-calculator"],
    "ayarlar": ["org.gnome.Settings", "gnome-control-center"],
    "metin düzenleyici": ["org.gnome.TextEditor", "org.gnome.gedit"],
    "yazı": ["libreoffice-writer"],
    "word": ["libreoffice-writer"],
    "excel": ["libreoffice-calc"],
    "tablo": ["libreoffice-calc"],
    "sunum": ["libreoffice-impress"],
    "takvim": ["org.gnome.Calendar"],
    "müzik": ["org.gnome.Rhythmbox3", "rhythmbox"],
}

ACMA = ["aç", "açar", "açın", "açsana", "başlat", "çalıştır", "gir", "git", "girer", "getir"]
DEVAM = ["devam", "kaldığımız", "kaldığım", "kaldık", "kaldım", "kaldığın"]
ARAMA = ["ara", "arat", "bul", "araştır"]
IZLE = ["izle", "izlet", "oynat", "çal", "dinle", "koy"]

DOLGU = set("""
bir şey şu bu o bana beni bize da de ta te ki mi mı mu mü ile ve sonra hemen lütfen
dün bugün az önce yer yerden yere yeri kaldığımız kaldığım kaldık kaldığın devam et ettir
eder edelim bak bakalım aç açar açın gir git izle oynat ara bul arat koy çal dinle
şimdi bakar mısın misin musun yap yapar yapabilir yapabilir misin selam hey abi
""".split())


def komut_kaliplari():
    """Ses tanımanın 'dilbilgisi modu' için bilinen komut cümleleri.

    Bu listedeki bir cümle söylenince tanıma çok daha isabetli olur.
    Listede olmayan cümleler (ör. video adları) serbest tanımaya düşer.
    """
    # Hepsi ses modelinin sözlüğünde olan kelimeler (sözlükte olmayanlar sessizce yok sayılır).
    hedefler = ["krom", "roma", "google", "youtube",
                "fire fox", "internet", "interneti", "dosyalar", "dosyaları",
                "hesap makinesi", "hesap makinesini", "terminal", "terminali", "ayarlar", "ayarları",
                "takvim", "takvimi", "müzik"]
    fiiller = ["aç", "açar mısın", "başlat", "çalıştır", "gir"]
    kalip = [f"{h} {f}" for h in hedefler for f in fiiller]
    kalip += [f"krom aç youtube {f}" for f in ("gir", "aç")]
    # ekli biçimler (ses modelinin sözlüğünde var): "google'a gir", "youtube'a gir"...
    siteler = ["google'a", "youtube'a", "instagram'a", "instagram'ı", "instagram", "whatsapp", "whatsapp'ı",
               "whatsapp web", "whatsapp web'i", "facebook", "facebook'a", "facebook'u", "twitter", "twitter'a",
               "gmail", "e-posta", "e-devlet", "edevlet", "haberler", "haberleri", "hava durumu", "harita",
               "vikipedi", "tiktok", "google'da", "youtube'da", "millet kütüphanesi", "millet kütüphanesini",
               "diyanet", "diyanet'i", "diyanet'in sitesini", "kütüphaneyi"]
    kalip += [f"{h} {f}" for h in siteler for f in ("gir", "aç", "açar mısın")]
    kalip += """bugün ne işim var|yarın ne işim var|bu hafta ne işim var|haftaya ne işim var
    |bugün toplantı var mı|yarın toplantı var mı|bu hafta toplantı var mı|takvimde ne var|ajandada ne var
    |bugün programım ne|takvimi aç|ajandayı aç|alarm kur|alarmı iptal et|alarmları iptal et|alarm var mı
    |alarmları sil|geri al|son kaydı sil|beni uyandır|hatırlat|toplantı|randevu|kaydet|ekle
    |hava nasıl|yarın hava nasıl|bugün hava nasıl|yağmur yağacak mı|kaç derece|namaz vakitleri
    |öğle ezanı ne zaman|ikindi ezanı ne zaman|akşam ezanı ne zaman|yatsı ezanı ne zaman|iftar ne zaman
    |sahur ne zaman|imsak ne zaman|akşam ezanına ne kadar var|dolar kaç lira|euro kaç lira|altın ne kadar|gram altın ne kadar|çeyrek altın kaç lira
    |altın fiyatları|yarım altın ne kadar|tam altın ne kadar|gümüş ne kadar
    |şarj kaç|pil kaç|ekran görüntüsü al|durdur|müziği durdur|videoyu durdur|devam et|sonraki şarkı
    |önceki şarkı|karanlık mod|karanlık modu kapat|gece ışığını aç|gece ışığını kapat|parlaklığı artır
    |parlaklığı azalt|wifi aç|wifi kapat|bluetooth aç|bluetooth kapat|indirilenler klasörünü aç
    |belgeleri aç|masaüstünü aç|resimleri aç|not al|notlarımı oku|bir atasözü söyle|günaydın
    |bilgisayarı uyut|şehrim|zamanlayıcı kur|pencereyi büyüt|pencereyi küçült|tam ekran yap
    |krom penceresini öne getir|krom penceresini aktif pencere yap|kromu öne getir|krom öne getir
    |google chrome penceresini öne getir|firefox penceresini öne getir|youtube penceresini öne getir
    |terminal penceresini öne getir|dosyalar penceresini öne getir|öne getir|aktif pencere yap|aktif yap
    |masaüstünü göster|masaüstünü getir|masaüstünü aktifleştir|masaüstüne dön|youtube geçmişime bak
    |geçmişime bak|son bölümü aç|sonraki bölümü aç|en son izlediğim videoyu aç|son izlediğim videoyu aç|artı|eksi|çarpı|bölü|yüzde|kimdir|nedir""".replace(
        "\n", "").split("|")
    kalip += """merhaba|günaydın|iyi akşamlar|nasılsın|naber|teşekkür ederim|teşekkürler
    |sağ ol|eyvallah|saat kaç|bugün günlerden ne|bugün ayın kaçı|tarih ne|sesi aç|sesi kıs|sesi yükselt
    |sesi azalt|sesi kapat|sessize al|kendini kapat|kapan|güle güle|kendini küçük
    |kaybol|saklan|ne yapabilirsin|neler yapabilirsin|adın ne|sen kimsin|devam et|kaldığımız yerden devam et
    |youtube da kaldığımız yerden devam et|dün kaldığımız yerden devam et|evet|hayır|tamam|vazgeç|iptal
    |bilgisayarı kapat|bilgisayarı yeniden başlat|kapatmayı iptal et|iptal et""".replace("\n", "").split("|")
    sureler = ["bir", "iki", "üç", "beş", "on", "on beş", "yirmi", "otuz", "kırk", "kırk beş", "elli",
               "altmış", "yarım"]
    for s in sureler:
        for birim in ("dakika", "saat"):
            for ek in ("içinde", "sonra"):
                kalip.append(f"bilgisayarı {s} {birim} {ek} kapat")
                kalip.append(f"bu bilgisayarı {s} {birim} {ek} kapat")
                kalip.append(f"{s} {birim} {ek} bilgisayarı kapat")
    # bağlaçlar: "google gir sonra youtube gir" gibi art arda komutlar için
    kalip += ["sonra", "ondan sonra", "ve"]
    # uyanma sözü: Esselam (küçük model sözlüğünde "es selam" olarak var)
    kalip += ["es selam", "selam", "selamünaleyküm"]
    try:                                   # bu bilgisayardaki uygulamalar: "oyunlara gir", "minecraft aç"
        for ad in uygulama_adlari():
            ad = kucult(ad)
            for f in ("aç", "başlat", "çalıştır"):
                kalip += [f"{ad} {f}", f"{ekle(ad, 'ı')} {f}"]
            kalip += [f"{ekle(ad, 'a')} gir", f"{ad} uygulamasını aç", f"{ad} kapat", f"{ekle(ad, 'ı')} kapat"]
    except Exception:
        pass
    for oyun in ("oyunu", "açık oyunu", "oyunları", "açık olan oyunu", "emülatörü", "bu oyunu"):
        kalip += [f"{oyun} kapat", f"{oyun} kapatır mısın"]
    kalip += ["oyundan çık", "oyundan çıkış", "emülatörden çık", "oyunlardan çık", "oyunları kapatır mısın",
              "açık oyunları kapat", "bütün oyunları kapat", "oyunlardan çıkış yap"]
    # pencereler, sekmeler, sayfalar
    kalip += """pencereyi kapat|aktif pencereyi kapat|bu pencereyi kapat|açık pencereyi kapat|bunu kapat
    |bu programı kapat|bu uygulamayı kapat|pencereleri kapat|bütün pencereleri kapat|tüm pencereleri kapat
    |tüm uygulamaları kapat|her şeyi kapat|pencereleri değiştir|pencere değiştir|pencereyi değiştir
    |diğer pencereye geç|başka pencereye geç|önceki pencereye geç|sonraki pencereye geç|öbür pencereye geç
    |diğer uygulamaya geç|alt tab|pencereyi sola yasla|pencereyi sağa yasla|pencereyi sola al|pencereyi sağa al
    |pencereyi ortala|pencereyi eski haline getir|pencereleri göster|bütün pencereleri göster|uygulamaları göster
    |sekmeyi değiştir|sekmeleri değiştir|krom sekmelerini değiştir|sonraki sekme|sonraki sekmeye geç
    |önceki sekme|önceki sekmeye geç|diğer sekmeye geç|sekmeyi kapat|bu sekmeyi kapat|bütün sekmeleri kapat
    |yeni sekme aç|yeni sekme|kapattığım sekmeyi geri aç|son sekmeye geç|birinci sekmeye geç|ikinci sekmeye geç
    |üçüncü sekmeye geç|dördüncü sekmeye geç|beşinci sekmeye geç|sayfayı yenile|yenile|geri git|geri dön
    |ileri git|önceki sayfaya dön|aşağı kaydır|yukarı kaydır|aşağı in|yukarı çık|sayfayı aşağı kaydır
    |sayfayı yukarı kaydır|en üste çık|en aşağı in|sayfanın başına git|sayfanın sonuna git|yakınlaştır
    |uzaklaştır|yazıları büyüt|yazıları küçült|yazıyı büyüt|yazıyı küçült|tam ekran yap|tam ekrandan çık
    |kopyala|yapıştır|hepsini seç|tümünü seç|dosyayı kaydet|yazdır
    |zar at|iki zar at|yazı tura at|bir sayı tut|fıkra anlat|bir fıkra anlat|espri yap|diskte ne kadar yer var
    |ne kadar boş yer var|bellek ne durumda|bilgisayar ne zamandır açık|internet var mı|internete bağlı mıyım
    |internet çalışıyor mu|çöp kutusunu aç|oturumu kapat|çıkış yap|ekranı kilitle""".replace("\n", "").split("|")
    for ad in ("playstation", "playstation üç", "playstation iki", "pleystation", "ps üç", "nintendo",
               "switch", "xbox", "minecraft"):
        kalip += [f"{ad} emülatöründen çık", f"{ad} emülatörünü kapat", f"{ad} oyununu kapat",
                  f"{ad} oyunundan çık", f"{ad} kapat", f"{ad}dan çık", f"{ad}tan çık"]
    return [k.strip() for k in kalip if k.strip()] + ["[unk]"]


def ekle(kelime, ek):
    """Türkçe ses uyumuyla belirtme (ı) ya da yönelme (a) eki: oyunlar -> oyunları / oyunlara."""
    sesli = [h for h in kelime if h in "aeıioöuü"]
    son = sesli[-1] if sesli else "e"
    if ek == "ı":
        ek = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}[son]
    else:
        ek = "a" if son in "aıou" else "e"
    return kelime + ("y" if kelime[-1] in "aeıioöuü" else "") + ek


def ozel_uygulama_adlari(en_fazla=20):
    """Kullanıcının kendi kurduğu uygulamaların adları (Whisper'a ipucu): Oyunlar, TLauncher, Minecraft..."""
    ev = str(Path.home())
    adlar = []
    for u, liste in kurulu_uygulamalar():
        dosya = getattr(u, "get_filename", lambda: "")() or ""
        if not dosya.startswith(ev) or "/flatpak/" in dosya:
            continue
        for isim, _, _, tur in liste:
            # açıklamadan yalnız başlatıcının oyunu: "Minecraft Başlatıcı" -> Minecraft
            if tur == "ad" or (tur == "aciklama" and re.search(r"\b(başlatıcı|launcher)\b", isim)):
                ad = re.sub(r"\s*\b(başlatıcı|launcher|\d[\d.]*)$", "", isim).strip()
                ad = (u.get_display_name() if tur == "ad" else ad.split()[0].capitalize())
                if ad and ad not in adlar and len(ad) <= 24:
                    adlar.append(ad)
    return adlar[:en_fazla]


def uygulama_adlari():
    """Söylenebilecek uygulama adları: görünen ad + açıklama ('Minecraft Başlatıcı' -> minecraft)."""
    adlar = []
    for _, liste in kurulu_uygulamalar():
        for isim, _, _, tur in liste:
            if tur not in ("ad", "aciklama"):
                continue
            isim = re.sub(r"\s*\b(başlatıcı|launcher|\d[\d.]*)$", "", isim).strip()
            if 2 < len(isim) <= 24 and isim not in adlar:
                adlar.append(isim)
    return adlar


SAYILAR = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8,
           "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60,
           "yetmiş": 70, "seksen": 80, "doksan": 90, "yüz": 100}


def sure_bul(m):
    """'on beş dakika' -> 900, '1 saat' -> 3600, 'yarım saat' -> 1800, bulunamazsa None."""
    k = m.split()
    for i, kelime in enumerate(k):
        birim = 60 if kelime.startswith("dakika") else 3600 if kelime.startswith("saat") else 0
        if not birim:
            continue
        if i > 0 and k[i - 1] == "yarım":
            return birim // 2
        toplam, j = 0, i - 1
        while j >= 0 and (k[j] in SAYILAR or k[j].isdigit()):
            toplam += int(k[j]) if k[j].isdigit() else SAYILAR[k[j]]
            j -= 1
        if toplam:
            return toplam * birim
    return None


def zamanlayici_kur(saniye, eylem):
    """Kapatma / yeniden başlatmayı sistemin zamanlayıcısına verir (Esselam kapansa da çalışır)."""
    iptal_et()
    sistem = "poweroff" if eylem == "kapat" else "reboot"
    subprocess.run(["systemd-run", "--user", "--unit=esselam-zaman", f"--on-active={int(saniye)}",
                    "--timer-property=AccuracySec=1s", "systemctl", sistem],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if saniye > 90:                       # bir dakika kala hatırlat
        subprocess.run(["systemd-run", "--user", "--unit=esselam-uyari", f"--on-active={int(saniye - 60)}",
                        "notify-send", "-i", "esselam", "Esselam",
                        f"Bilgisayar 1 dakika sonra {'kapanacak' if eylem == 'kapat' else 'yeniden başlayacak'}."],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def iptal_et():
    for birim in ("esselam-zaman", "esselam-uyari"):
        subprocess.run(["systemctl", "--user", "stop", f"{birim}.timer", f"{birim}.service"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def zamanlayici_var():
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", "esselam-zaman.timer"]).returncode == 0


def sure_soyle(saniye):
    if saniye % 3600 == 0:
        return f"{saniye // 3600} saat"
    if saniye == 1800:
        return "yarım saat"
    return f"{saniye // 60} dakika"


# ---------------------------------------------------------------- eylemler

def tarayici_ac(url, ayar):
    tercih = ayar.get("tarayici", "google-chrome")
    for komut in (tercih, "google-chrome", "firefox-esr", "firefox", "xdg-open"):
        if shutil.which(komut):
            subprocess.Popen([komut, url], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


def okunus(metin, ingilizce=None):
    """Yazılışı ve söylenişi aynı biçime indirger: 'Minecraft' ~ 'maynkraft', 'Launcher' ~ 'lançır'."""
    m = kucult(metin)
    for eski, yeni in (("igh", "ay"), ("ine", "ayn"), ("ai", "ey"), ("au", "o"), ("ou", "u"), ("oo", "u"),
                       ("ee", "i"), ("ea", "i"), ("sch", "ş"), ("ch", "ç"), ("sh", "ş"), ("ph", "f"),
                       ("th", "t"), ("ck", "k"), ("qu", "kv"), ("x", "ks"), ("q", "k"),
                       ("w", "v"), ("j", "c"), ("y", "i")):
        m = m.replace(eski, yeni)
    if ingilizce is None:                      # Türkçe harf yoksa İngilizce say (uygulama adları)
        ingilizce = not re.search(r"[çğıöşü]", m)
    if ingilizce:
        m = re.sub(r"c(?=[aoulrkt]|$)", "k", m)  # sert c: craft, code; Türkçe 'cami' değil
    m = m.translate(str.maketrans("çğıöşüâîûe", "cgiosuaiui"))   # sesliler kaba: e/ı/i aynı
    m = re.sub(r"(.)\1+", r"\1", m)
    return re.sub(r"[^a-z0-9]", "", m)


def iskelet(metin, ingilizce=None):
    """Ünsüz iskeleti: 'TLauncher' ve 'tilançır' -> 'tlncr'; 'Minecraft' ve 'maynkraft' -> 'mnkrft'."""
    return re.sub(r"[aeiouy]", "", okunus(metin, ingilizce))


def uygulama_kelimesi_mi(kelime):
    """Kelime bu bilgisayardaki bir uygulamanın adına benziyor mu? (Whisper'a güvenmek için)"""
    ok = okunus(kok(kucult(kelime)), False)
    if len(ok) < 4:
        return False
    for _, liste in kurulu_uygulamalar():
        for isim, serbest, _, tur in liste:
            if tur in ("ad", "aciklama", "kimlik"):
                for w in isim.split():
                    if okunus(w) == ok or (len(iskelet(w)) >= 4 and iskelet(w) == iskelet(kok(kelime), False)):
                        return True
    return False


_UYGULAMALAR = (0.0, [])


def kurulu_uygulamalar():
    """[(uygulama, [aranacak adlar])] — 60 saniye önbellekli. Adlar: görünen ad, açıklama
    ('Minecraft Başlatıcı'), anahtar kelimeler, kimlik ve komut adı."""
    global _UYGULAMALAR
    if time.time() - _UYGULAMALAR[0] < 60:
        return _UYGULAMALAR[1]
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    liste = []
    for u in Gio.AppInfo.get_all():
        if not u.should_show():
            continue
        # (ad, benzerlik serbest mi, öncelik cezası, tür)
        adlar = [(u.get_display_name() or "", True, 0, "ad"), (u.get_name() or "", True, 0, "ad")]
        kimlik = (u.get_id() or "").removesuffix(".desktop")
        adlar.append((kimlik.split(".")[-1].replace("_", " ").replace("-", " "), True, 0.02, "kimlik"))
        komut = (u.get_executable() or "").rsplit("/", 1)[-1].split(".")[0].replace("_", " ")
        if komut not in ("java", "python3", "python", "bash", "sh", "env", "flatpak", "wine", "gtk-launch"):
            adlar.append((komut, True, 0.03, "komut"))
        try:
            adlar.append((u.get_generic_name() or "", True, 0.03, "aciklama"))
            adlar += [(x, False, 0.05, "anahtar") for x in (u.get_keywords() or [])]  # yalnız birebir
        except Exception:
            pass
        liste.append((u, [(kucult(a), f, c, t) for a, f, c, t in adlar if a and len(a) >= 2]))
    _UYGULAMALAR = (time.time(), liste)
    return liste


def _ad_puani(istek, ad, serbest=True):
    if istek == ad or (serbest and (istek in ad.split() or (len(istek) >= 4 and ad.startswith(istek)))):
        return 1.0
    oi, oa = okunus(istek, False), okunus(ad)
    if not oi or not oa:
        return 0.0
    if oi == oa:
        return 0.95
    if not serbest:
        return 0.0
    if len(oi) >= 4 and (oi in oa.split() or oa.startswith(oi)):
        return 0.95
    ii = iskelet(istek, False)
    if len(ii) >= 4 and any(iskelet(w) == ii for w in ad.split()):
        return 0.92                            # "tilançır" ~ "TLauncher"
    if len(ii) >= 4 and any(len(iskelet(w)) - len(ii) == 1 and iskelet(w).endswith(ii) for w in ad.split()):
        return 0.86                            # "lançır" ~ "TLauncher" (baştaki harf yutulmuş)
    puan = difflib.SequenceMatcher(None, oi, oa).ratio()
    for kelime in ad.split():                  # 'minecraft' ~ 'Minecraft Başlatıcı' içindeki kelime
        ok = okunus(kelime)
        if len(ok) >= 4:
            puan = max(puan, difflib.SequenceMatcher(None, oi, ok).ratio() - 0.02)
    if min(len(oi), len(oa)) < 6:              # kısa kelimelerde gevşek benzerlik yanıltır
        puan -= 0.08
    return puan


def uygulama_bul(ad, esik=0.78):
    """Bilgisayarda kurulu uygulamalar arasında isme göre arar (açıklama ve söyleniş dahil)."""
    ad = kucult(ad).strip()
    if not ad:
        return None
    uygulamalar = kurulu_uygulamalar()
    for kimlik in BILINEN_UYGULAMA.get(ad, []):
        for u, _ in uygulamalar:
            if (u.get_id() or "").removesuffix(".desktop") == kimlik:
                return u
    adaylar = {ad} | {x for x in (kok(ad), " ".join(kok(w) for w in ad.split())) if len(x) >= 4}
    if ad.startswith(("ti ", "t ")):               # "ti launcher" -> "tlauncher"
        adaylar.add("t" + ad.split(" ", 1)[1])
    en_iyi, puan = None, 0.0
    for u, adlar in uygulamalar:
        for isim, serbest, ceza, _ in adlar:
            p = max(_ad_puani(a, isim, serbest) for a in adaylar if a) - ceza
            p -= 0.001 * len(isim)                 # eşitlikte kısa ad: "oyun" -> Oyunlar
            if p > puan:
                en_iyi, puan = u, p
    return en_iyi if puan >= esik else None


def uygulama_ac(ad):
    u = uygulama_bul(ad)
    if not u:
        return None
    try:
        u.launch([], None)
        return u.get_display_name()
    except Exception:
        return None


def harfsiz(metin):
    """Türkçe harfleri sadeleştirir, sondaki d/t farkını kaldırır: 'Abdülhamit' ~ 'abdulhamid'."""
    metin = kucult(metin).translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))
    return " ".join(re.sub(r"t$", "d", w) for w in re.findall(r"\w+", metin))


GECMIS_AT = set("""youtube youtubeda youtubedan youtubeun geçmiş geçmişim geçmişime geçmişimde geçmişimden
geçmişe geçmişte geçmişten geçmişini izleme izlediğim izlediğimiz izlediklerim izlediğimi bak bakar bakıp
son en sonuncu sonki bölüm bölümü bölümünü bölümüne bölümleri video videoyu videosu videosunu aç açar açın
izle izlet oynat bul getir göster koy kaldığım kaldığımız yerden devam et ettir dizi dizisi dizisinin
dizisini dün bugün akşam""".split())


def gecmis_konusu(k):
    """Geçmiş isteğindeki asıl konu: 'youtube geçmişime bak son abdülhamid bölümünü aç' -> 'abdülhamid'."""
    return " ".join(w for w in k if w not in GECMIS_AT and kok(w) not in GECMIS_AT and w not in DOLGU
                    and not w.startswith(("geçmiş", "izledi", "istediğ", "bölüm", "video"))
                    and not icinde([w], TAKMA_AD["youtube"], 0.85))


_GECMIS_ONBELLEK = {"zaman": 0.0, "satirlar": []}


def _youtube_satirlari():
    """Chrome / Firefox geçmişindeki YouTube videoları: [(url, başlık, zaman)], yeniden eskiye."""
    import time
    if time.time() - _GECMIS_ONBELLEK["zaman"] < 20:
        return _GECMIS_ONBELLEK["satirlar"]
    ev = Path.home()
    kaynaklar = []
    for profil in ("google-chrome", "chromium"):
        for d in (ev / ".config" / profil).glob("*/History"):
            kaynaklar.append(("chrome", d))
    for d in (ev / ".mozilla/firefox").glob("*/places.sqlite"):
        kaynaklar.append(("firefox", d))
    sorgu = {
        "chrome": "SELECT url, title, last_visit_time/1000000-11644473600 FROM urls "
                  "WHERE url LIKE '%youtube.com/watch%' ORDER BY last_visit_time DESC LIMIT 3000",
        "firefox": "SELECT url, title, last_visit_date/1000000 FROM moz_places "
                   "WHERE url LIKE '%youtube.com/watch%' ORDER BY last_visit_date DESC LIMIT 3000",
    }
    satirlar = []
    for tur, yol in kaynaklar:
        try:
            with tempfile.TemporaryDirectory() as gecici:
                kopya = Path(gecici) / "gecmis.sqlite"
                shutil.copy2(yol, kopya)  # tarayıcı açıkken dosya kilitli olur
                with sqlite3.connect(kopya) as db:
                    satirlar += [(u, b, z or 0) for u, b, z in db.execute(sorgu[tur]).fetchall() if b]
        except Exception:
            continue
    satirlar.sort(key=lambda x: x[2], reverse=True)
    _GECMIS_ONBELLEK.update(zaman=time.time(), satirlar=satirlar)
    return satirlar


def _eslesir(k, baslik_kelime):
    return any(benzer(k, b, 0.75) or (len(k) >= 5 and b.startswith(k[:5])) for b in baslik_kelime)


def youtube_gecmisi(konu, gevsek=False):
    """Geçmişte konuya uyan en son YouTube videosu: (url, başlık, zaman) ya da None.

    gevsek=False: konudaki bütün kelimeler başlıkta olmalı.
    gevsek=True : ses tanıma bazı kelimeleri yanlış duymuş olabilir ("geçmişimde son" -> "içinde selen");
                  ayırt edici kelimelerden (ör. "abdülhamit") en çoğunu tutan en yeni video seçilir.
    """
    satirlar = _youtube_satirlari()
    if not satirlar:
        return None
    konu_kelime = [kok(k) for k in harfsiz(konu).split() if len(k) >= 3]
    if not konu_kelime:
        return satirlar[0]
    basliklar = [(u, b, z, harfsiz(b).split()) for u, b, z in satirlar]
    if not gevsek:
        for u, b, z, bk in basliklar:
            if all(_eslesir(k, bk) for k in konu_kelime):
                return (u, b, z)
        return None
    # gevşek: çok sayıda başlıkta geçen sıradan kelimeleri (bölüm, izle, full...) sayma
    ayirt = []
    for k in konu_kelime:
        if len(k) < 4 or k in GECMIS_AT or k in DOLGU:
            continue
        kac = sum(1 for *_x, bk in basliklar if _eslesir(k, bk))
        if 0 < kac <= max(3, len(basliklar) * 0.15) or (kac and len(k) >= 7):
            ayirt.append(k)
    if not ayirt:
        return None
    en_iyi, en_puan = None, 0
    for u, b, z, bk in basliklar:                       # zaten yeniden eskiye sıralı
        puan = sum(1 for k in ayirt if _eslesir(k, bk))
        if puan > en_puan:
            en_iyi, en_puan = (u, b, z), puan
    return en_iyi


def ses_ayari(yon):
    hedef = "@DEFAULT_AUDIO_SINK@"
    if yon == "artir":
        subprocess.run(["wpctl", "set-volume", "-l", "1.0", hedef, "10%+"])
        subprocess.run(["wpctl", "set-mute", hedef, "0"])
    elif yon == "azalt":
        subprocess.run(["wpctl", "set-volume", hedef, "10%-"])
    elif yon == "kapat":
        subprocess.run(["wpctl", "set-mute", hedef, "1"])
    elif yon == "ac":
        subprocess.run(["wpctl", "set-mute", hedef, "0"])


def akilli_cevap(soru, ad):
    """Ollama kuruluysa yerel yapay zekâya sorar (internetsiz). Yoksa None."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1) as y:
            modeller = [m["name"] for m in json.load(y).get("models", [])]
        if not modeller:
            return None
        istek = {
            "model": os.environ.get("SELAMSELAM_MODEL", modeller[0]),
            "stream": False,
            "messages": [
                {"role": "system", "content":
                    f"Sen Pardus bilgisayarında çalışan Esselam adlı Türkçe sesli asistansın. "
                    f"Kullanıcıya '{ad}' diye hitap et. Cevapların en fazla iki kısa cümle olsun."},
                {"role": "user", "content": soru},
            ],
        }
        req = urllib.request.Request("http://127.0.0.1:11434/api/chat",
                                     data=json.dumps(istek).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as y:
            return json.load(y)["message"]["content"].strip()
    except Exception:
        return None


# ---------------------------------------------------------------- beyin

AYLAR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
GUNLER = "Pazartesi Salı Çarşamba Perşembe Cuma Cumartesi Pazar".split()


class Cevap:
    """soz: söylenecek cevap, eylem: yapılacak iş, onay: "evet" denirse yapılacak iş,
    devam_dinle: asistan bir soru sorduysa cevabı "Esselam" demeden dinle."""

    def __init__(self, soz, eylem=None, kapan=False, gizlen=False, devam_dinle=False, onay=None):
        self.soz, self.eylem, self.onay = soz, eylem, onay
        self.kapan, self.gizlen, self.devam_dinle = kapan, gizlen, devam_dinle or onay is not None


def konu_cikar(kelimeler, haric=()):
    atilacak = set(DOLGU)
    for liste in TAKMA_AD.values():
        atilacak.update(liste)
    atilacak.update(haric)
    kalan = []
    for k in kelimeler:
        if k in atilacak or kok(k) in atilacak:
            continue
        if any(benzer(k, t, 0.85) for liste in TAKMA_AD.values() for t in liste if " " not in t):
            continue
        kalan.append(k)
    return " ".join(kalan)


# ---------------------------------------------------------------- ajanda / alarm

SON_KAYIT = {}          # "geri al" için son eklenen takvim kaydı

SORU = re.compile(r"\b(var mı|varmı|var mi|ne var|neler var|nedir|neler|ne işim|işim var mı|"
                  r"ne yapacağım|ne yapıyorum|boş muyum|programım ne|planım ne|kaç tane)\b")
AJANDA_KOK = ("ajanda", "takvim", "toplantı", "randevu", "görüşme", "etkinlik", "program", "plan",
              "işim", "işin var", "işler", "düğün", "nişan", "doğum günü", "doğumgünü", "davet", "seminer", "ders",
              "sınav", "muayene")
KAYDET_KOK = ("kaydet", "ekle", "unutma", "ajandaya", "takvime")
BASLIKTAN_AT = set("""var kaydet kaydeder kaydedin ekle ekler ekleyin misin mısın yaz yazar not al et
benim bana lütfen esselam için olacak gerek lazım şunu ki kur kurar saat günü bir de da ve
hatırlat hatırlatır hatırlatsana hatırlatın söyle haber ver mı mi mu mü""".split())


def _baslik(k, z, varsayilan):
    kalan = []
    for i, w in enumerate(k):
        if i in z.kullanilan or w in BASLIKTAN_AT or w.startswith(("ajanda", "takvim", "hatırla")):
            continue
        yalin = {"toplantım": "toplantı", "toplantımız": "toplantı", "toplantımı": "toplantı",
                 "randevum": "randevu", "randevumu": "randevu", "işim": "iş", "görüşmem": "görüşme",
                 "dersim": "ders", "sınavım": "sınav"}.get(w)
        if yalin:
            # "veli toplantım" -> "veli toplantısı", "Ahmet Bey'le toplantım" -> "Ahmet Bey'le toplantı"
            if kalan and not kalan[-1].endswith(("le", "la")):
                yalin += {"toplantı": "sı", "randevu": "su", "iş": "i", "görüşme": "si", "ders": "i",
                          "sınav": "ı"}[yalin]
            w = yalin
        kalan.append(w)
    import ajanda
    return ajanda.buyuk(" ".join(kalan).strip() or varsayilan)


def _olaylari_soyle(olaylar, aralik_adi, hitap, tek_gun=False):
    import ajanda
    if not olaylar:
        return f"{ajanda.buyuk(aralik_adi)} takviminizde bir şey görünmüyor{hitap}."
    parcalar = []
    onceki_gun = None
    for an, tum, ozet, yer in olaylar[:6]:
        gun = ajanda.gun_soyle(an.date())
        bas = "" if gun == onceki_gun or tek_gun else f"{gun} "
        onceki_gun = gun
        zaman = "" if tum else ajanda.saat_soyle(an) + " "
        parcalar.append(f"{bas}{zaman}{ozet}{', ' + yer if yer else ''}".strip())
    fazla = f" ve {len(olaylar) - 6} iş daha" if len(olaylar) > 6 else ""
    sayi = f"{len(olaylar)} işiniz var" if len(olaylar) > 1 else "bir işiniz var"
    return f"{ajanda.buyuk(aralik_adi)} {sayi}: " + "; ".join(parcalar) + fazla + "."


def ikinci_kisi(metin):
    """'ilacımı' -> 'ilacınızı', 'annemi aramayı' -> 'annenizi aramayı' (hatırlatırken)."""
    ekler = (("ımı", "ınızı"), ("imi", "inizi"), ("umu", "unuzu"), ("ümü", "ünüzü"),
             ("ım", "ınız"), ("im", "iniz"), ("um", "unuz"), ("üm", "ünüz"))
    sonuc = []
    for w in metin.split():
        if re.search(r"[aeıioöuü]m[ıiuü]$", w) and len(w) > 4:     # annemi -> annenizi
            sonuc.append(w[:-2] + "n" + w[-1] + "z" + w[-1])
            continue
        for eski, yeni in ekler:
            if w.endswith(eski) and len(w) > len(eski) + 2 and w not in ("hepimi",):
                w = w[: -len(eski)] + yeni
                break
        sonuc.append(w)
    return " ".join(sonuc)


def ajanda_anla(m, k, ayar, hitap):
    """Toplantı, randevu, alarm ve hatırlatma cümlelerini yorumlar. Değilse None."""
    import ajanda
    alarm = any(w.startswith(("alarm", "uyandır", "zamanlayıcı")) for w in k) or "geri sayım" in m
    hatirlat = any(w.startswith("hatırla") for w in k)
    ajanda_sozu = any(x in m for x in AJANDA_KOK)
    if not ajanda_sozu and k[-1:] == ["var"] and len(k) >= 4:
        # "yarın saat onda doktor randevum var": tarih ve saat söylenmiş bir "... var" cümlesi
        z0 = ajanda.zaman_coz(k)
        ajanda_sozu = bool(z0.gun and z0.saat)
    kaydet = any(x in m for x in KAYDET_KOK)
    z = ajanda.zaman_coz(k)
    # "toplantım var" bazen "toplantı mı" diye duyuluyor: saat söylendiyse soru sayma
    soru = bool(SORU.search(m)) or (m.endswith((" mı", " mi")) and not z.saat)
    iptal = any(x in m for x in ("iptal", "sil", "kaldır", "vazgeç", "kapat"))

    # --- son kaydı geri al
    if m in ("geri al", "onu sil", "son kaydı sil", "kaydı sil", "son kaydı geri al") or \
            ("geri al" in m and len(k) <= 4):
        if not SON_KAYIT:
            return Cevap("Geri alınacak bir kayıt yok.")
        kayit = dict(SON_KAYIT)

        def sil():
            ajanda.olay_sil(kayit["takvim"], kayit["uid"])
            SON_KAYIT.clear()
        return Cevap(f"Tamam, {kayit['baslik']} kaydını sildim.", sil)

    if not (alarm or hatirlat or ajanda_sozu or kaydet):
        return None

    # --- alarmlar
    if alarm and iptal:
        sayi = len(ajanda.alarmlar())
        if not sayi:
            return Cevap("Kurulu bir alarm yok.")
        return Cevap(f"Tamam, {sayi} alarmı iptal ettim." if sayi > 1 else "Tamam, alarmı iptal ettim.",
                     ajanda.alarmlari_iptal)
    if alarm and (soru or "alarmlarım" in m or "listele" in m) and not z.var():
        liste = ajanda.alarmlar()
        if not liste:
            return Cevap("Kurulu bir alarm yok.")
        import datetime as dt
        anlar = [dt.datetime.fromtimestamp(a["zaman"]) for a in liste[:4]]
        return Cevap("Kurulu alarmlar: " + "; ".join(
            f"{ajanda.gun_soyle(a.date())} {ajanda.saat_soyle(a)}" for a in anlar) + ".")
    if alarm or (hatirlat and not ajanda_sozu) or (hatirlat and z.goreli):
        if not (z.goreli or z.saat or z.gun):
            ne = "Alarmı" if alarm else "Ne zaman hatırlatayım? Mesela"
            return Cevap(f"{ne} ne zamana kurayım? Mesela: Esselam, yarın sabah yedide alarm kur."
                         if alarm else "Ne zaman hatırlatayım? Mesela: Esselam, iki saat sonra ilacımı hatırlat.")
        an, _saatli = z.ne_zaman(aksam_varsay=False)
        mesaj = "" if alarm and not hatirlat else ikinci_kisi(kucult(_baslik(k, z, "")))
        import datetime as dt
        kalan = an - dt.datetime.now()
        if kalan.total_seconds() < 30:
            return Cevap("Bu zaman geçmiş görünüyor. Tekrar söyler misiniz?", devam_dinle=True)
        if z.goreli:
            ne_zaman = f"{ajanda.sure_soyle(kalan)} sonra, {ajanda.saat_de(an)}"
        else:
            ne_zaman = f"{ajanda.gun_soyle(an.date())} {ajanda.saat_de(an)}"
        if mesaj:
            soz = f"Tamam{hitap}. {ajanda.buyuk(ne_zaman)} size {mesaj} hatırlatacağım."
        else:
            soz = f"Tamam{hitap}. Alarmı {ne_zaman} çalacak şekilde kurdum."
        return Cevap(soz, lambda: ajanda.alarm_kur(an, mesaj))

    # --- takvimi sorma: "bugün ne işim var", "bu hafta toplantım var mı"
    if (ajanda_sozu or "işim" in m) and soru:
        import datetime as dt
        bugun = dt.date.today()
        if z.aralik:
            bas, bit = z.aralik
            ad = "bu hafta" if bas == bugun else ("haftaya" if bas > bugun else "bu ay")
            if bit.month != bas.month and (bit - bas).days > 7:
                ad = "bu ay"
        elif z.gun:
            bas = bit = z.gun
            ad = ajanda.gun_soyle(z.gun)
        else:
            bas, bit, ad = bugun, bugun + dt.timedelta(days=6), "önümüzdeki bir hafta"
        bas_an = dt.datetime.combine(bas, dt.time(0, 0))
        if bas == bugun:
            bas_an = max(bas_an, dt.datetime.now() - dt.timedelta(hours=1))
        bit_an = dt.datetime.combine(bit, dt.time(23, 59))
        try:
            olaylar = ajanda.olaylari_getir(bas_an, bit_an)
        except Exception:
            return Cevap("Takviminize şu an ulaşamadım.")
        return Cevap(_olaylari_soyle(olaylar, ad, hitap, tek_gun=bas == bit))

    # --- takvime kaydetme: "haftaya salı saat üçte Ahmet Bey'le toplantım var"
    if (ajanda_sozu or kaydet or hatirlat) and (z.gun or z.saat or z.goreli) and not soru:
        an, saatli = z.ne_zaman()
        baslik = _baslik(k, z, "Toplantı" if "toplantı" in m else "Etkinlik")
        ne_zaman = ajanda.gun_soyle(an.date()) + (f" {ajanda.saat_de(an)}" if saatli else "")

        def kaydet_():
            takvim, uid = ajanda.olay_ekle(baslik, an, saatli, ayar=ayar)
            SON_KAYIT.update(takvim=takvim, uid=uid, baslik=baslik)
        hatirlatma = " On beş dakika önce hatırlatacağım." if saatli else ""
        return Cevap(f"Tamam{hitap}. {ajanda.buyuk(ne_zaman)}: {baslik}. Takviminize kaydettim.{hatirlatma}",
                     kaydet_)
    if (ajanda_sozu or kaydet) and not z.var() and not soru and not any(
            w in ACMA for w in k) and any(x in m for x in ("toplantı", "randevu", "kaydet")):
        return Cevap("Ne zaman olduğunu da söyler misiniz? Mesela: Esselam, yarın saat onda "
                     "doktor randevum var.")
    return None


# ---------------------------------------------------------------- günlük yetenekler

def _konum_iste(hitap):
    return Cevap(f"Önce hangi şehirde olduğunuzu bilmem lazım{hitap}. "
                 "Mesela: Esselam, şehrim Ankara deyin.")


def _sehir_ayarla(ad, ayar, hitap):
    import yetenekler
    try:
        bulunan = yetenekler.sehir_bul(ad)
    except Exception:
        return Cevap("Şehri bulmak için internete bağlanamadım.")
    if not bulunan:
        return Cevap(f"{ad} adında bir yer bulamadım. Tekrar söyler misiniz?", devam_dinle=True)
    isim, enlem, boylam = bulunan

    def kaydet_():
        import ayarlar
        ayar.update(sehir=isim, enlem=enlem, boylam=boylam)
        ayarlar.kaydet(ayar)
    return Cevap(f"Tamam{hitap}. Şehriniz {isim}. Hava durumu ve namaz vakitlerini buna göre söyleyeceğim.",
                 kaydet_)


VAKIT_SOZ = {"imsak": "İmsak", "sahur": "İmsak", "sabah": "İmsak", "güneş": "Güneş", "öğle": "Öğle",
             "ikindi": "İkindi", "akşam": "Akşam", "iftar": "Akşam", "yatsı": "Yatsı"}


# Pencereyi öne getirmek için söylenebilecek her şey (pencere kelimesi geçmese de anlaşılır)
ONE_GETIR = ("öne getir", "öne al", "öne çıkar", "öne gel", "önüne getir", "önüme getir", "aktif yap",
             "aktif et", "aktifleştir", "aktif pencere", "etkin yap", "etkinleştir", "odaklan", "odakla",
             "ön plana", "en öne", "üste getir", "üste al", "yukarı getir", "ekrana getir", "ekrana al")
PENCERE_FIIL = ONE_GETIR + ("aktif", "etkin", "göster", "aç")
PENCERE_AT = set("pencere penceresi penceresini pencereyi pencereye pencerey aktif etkin pencere yap yapar et"
                 " öne getir al çıkar gel odaklan odakla göster geç geçir geçelim git bana şu o bu önüne önüme"
                 " aktifleştir etkinleştir ön plana en üste yukarı ekrana aç".split())


TARAYICI_SOZ = ("internet", "tarayıcı", "browser")
TARAYICILAR = ("chrome", "chromium", "firefox", "brave", "edge", "opera", "epiphany", "vivaldi")


def _pencere_bul(liste, hedef):
    """Eklentideki aramanın aynısı (salt okunur): uygulama adı/kimliği, sonra pencere başlığı."""
    h = kucult(hedef)
    for alan in (("uygulama", "kimlik", "sinif"), ("baslik",)):
        for p in liste:
            if any(h in kucult(p.get(a, "")) for a in alan):
                return p
    return None


def pencere_anla(m, k, ayar, y):
    """Pencere komutları. Burada yalnızca okunur; asıl iş Cevap'ın eylemindedir
    (böylece --dene ya da aday karşılaştırması pencereleri oynatmaz)."""
    def liste():
        return y.pencere_listesi()

    # "masaüstünü getir / göster / aktifleştir / aç": bütün pencereleri küçült (klasör denmedikçe)
    if any(w.startswith(("masaüstü", "masa")) for w in k) and "klasör" not in m and \
            any(x in m for x in ONE_GETIR + ("getir", "göster", "dön", "geç", "aç", "temizle")):
        try:
            liste()
        except y.EklentiYok:
            return _eklenti_gerek()
        return Cevap("", y.masaustunu_goster)
    pencere_sozu = any(w.startswith("pencere") for w in k)
    gec = re.search(r"(\w+?)(?:ya|ye|a|e|na|ne)? geç(?:elim|er misin|ebilir misin)?$", m)
    if pencere_sozu:
        islem = ("kucult" if any(x in m for x in ("küçült", "simge durumu", "aşağı al")) else
                 "buyut" if any(x in m for x in ("büyü", "ekranı kapla", "kocaman")) else
                 "tamekran" if "tam ekran" in m else
                 "eski" if any(x in m for x in ("eski haline", "normal boyut", "küçük boyut")) else None)
        hedef_var = any(w not in PENCERE_AT and w not in DOLGU for w in k)
        if islem and not hedef_var or (islem and any(w in ("bu", "şu", "pencereyi") for w in k)):
            try:
                liste()
            except y.EklentiYok:
                return _eklenti_gerek()
            return Cevap("", lambda: y.etkin_pencere(islem))
    if not ((pencere_sozu and any(x in m for x in PENCERE_FIIL)) or any(x in m for x in ONE_GETIR) or
            (gec and not any(x in m for x in ("dakika", "saat", "sonra")))):
        return None
    # "internet / tarayıcı penceresi": hangi tarayıcı açıksa onu öne getir, yoksa aç
    if any(w.startswith(TARAYICI_SOZ) for w in k):
        try:
            acik = liste()
        except y.EklentiYok:
            acik = None
        if acik is not None:
            for t in TARAYICILAR:
                if _pencere_bul(acik, t):
                    return Cevap("", lambda t=t: y.pencere_one_getir(t))
        return Cevap("İnterneti açıyorum.", lambda: tarayici_ac("https://www.google.com", ayar))
    # hedefi bul: bilinen takma adlar önce ("googla krom" -> chrome)
    hedef = None
    for anahtar in ("chrome", "firefox", "youtube"):
        if icinde(k, TAKMA_AD[anahtar], 0.85):
            hedef = {"youtube": "YouTube"}.get(anahtar, anahtar)
            break
    if not hedef:
        kalan = [w for w in k if w not in PENCERE_AT and w not in DOLGU]
        hedef = kok(" ".join(kalan)) if kalan else ""
        hedef = {"terminal": "console", "konsol": "console", "uçbirim": "console"}.get(hedef, hedef)
    if not hedef:
        return None
    try:
        bulunan = _pencere_bul(liste(), hedef)
    except y.EklentiYok:
        return _eklenti_gerek()
    if bulunan:
        return Cevap("", lambda: y.pencere_one_getir(hedef))
    if not any(x in m for x in ONE_GETIR):
        return None          # "X penceresini aç" ve X açık değil: aşağıda uygulama olarak açılsın
    return Cevap(f"Açık bir {hedef} penceresi bulamadım. Açmamı isterseniz: Esselam, {hedef} aç deyin.")


def _once_one_getir(hedef, yoksa):
    """Uygulama zaten açıksa penceresini öne getir, değilse aç."""
    import yetenekler
    try:
        if yetenekler.pencere_one_getir(hedef):
            return
    except yetenekler.EklentiYok:
        pass
    yoksa()


KAPATMA_KOK = ("kapat", "kapa", "çık", "sonlandır", "bitir", "öldür")
OYUN_SOZ = ("oyun", "emülatör", "emulatör", "emilatör")
KAPATMA_AT = set("""kapat kapa kapatır kapatın kapatalım kapatsana kapatıver çık çıkış çıkalım çıkar çıkın çıkıver
sonlandır bitir öldür açık olan şu bu şuan şimdi şimdiki hemen lütfen mısın misin musun müsün ki uygulamasını
uygulamasından uygulama programını programından programı penceresini penceresinden""".split())


def kapatma_sozu(k):
    return any(w.startswith(KAPATMA_KOK) for w in k) and not any(w.startswith("çıkar") for w in k[:1])


def kapatma_anla(m, k, ayar):
    """'Açık oyunu kapat', 'PlayStation 3 emülatöründen çık', 'Minecraft'ı kapat', 'Chrome'u kapat'.
    Yalnız okur; kapatma işi Cevap'ın eylemindedir."""
    if not kapatma_sozu(k) or "öne çıkar" in m:
        return None
    # başka komutların kapatmaları (bilgisayar, wifi, ses, müzik, alarm...) burada değil
    if any(w.startswith(x) for w in k for x in ("bilgisayar", "wifi", "kablosuz", "bluetooth", "ses", "müzi",
                                                 "şarkı", "video", "alarm", "gece", "karanlık", "esselam",
                                                 "kendi", "ışı", "oturum", "ekran", "internet")):
        return None
    import yetenekler as y
    hedef = " ".join(w for w in k if w not in KAPATMA_AT and w not in DOLGU and not w.startswith(KAPATMA_KOK))
    kayit = y.oyun_bul(hedef) if hedef else None
    genel = not kayit and bool(hedef) and (all(w.startswith(OYUN_SOZ) or w in ("açık", "oyunlar", "oyunları",
                                                                          "oyunlardan") for w in hedef.split()))
    if kayit:                                  # belli bir emülatör / oyun
        ad, _, desen, flatpak = kayit
        if y._pgrep(desen):
            return Cevap(f"{ad} kapatıyorum.", lambda: y.surecleri_kapat(desen=desen, flatpak=flatpak))
        # "PlayStation'ı kapat" dendi ama açık olan PlayStation 3: aynı ailedeki açık olanı kapat
        if not re.search(r"\d", hedef):
            aile = [kelime.split()[0] for kelime in kayit[1] if " " in kelime] or [kayit[1][0]]
            for ad2, desen2, flatpak2, pid2 in y.acik_oyunlar():
                kayit2 = next((x for x in y.OYUN_SURECLERI if x[2] == desen2), None)
                if kayit2 and any(a.startswith(tuple(aile)) for a in kayit2[1]):
                    return Cevap(f"{ad2} kapatıyorum.",
                                 lambda d=desen2, f=flatpak2, p=pid2: y.surecleri_kapat(p, d, f))
        temel = re.sub(r" oyununu$|'[ıiuü]$|'[yn]?[ıiuü]$", "", ad)
        u = uygulama_bul(hedef) or uygulama_bul(kok(hedef))   # "Minecraft" kapalı ama TLauncher açık
        if u and y.uygulama_deseni(u):
            return Cevap(f"{u.get_display_name()} kapatılıyor.", lambda: y.uygulama_kapat(u))
        return Cevap(f"{temel} şu an açık görünmüyor.")
    if genel:                                  # "oyunu kapat", "açık oyunu kapat", "oyundan çık"
        acik = y.acik_oyunlar()
        if acik:
            adlar = [a for a, *_ in acik]
            adlar = ", ".join(adlar[:-1]) + " ve " + adlar[-1] if len(adlar) > 1 else adlar[0]
            return Cevap(f"{adlar} kapatıyorum.", lambda: y.oyunlari_kapat(acik))
        if y.esde_acik():
            return Cevap("Açık bir oyun yok, Oyunlar menüsünü kapatıyorum.", y.esde_kapat)
        return Cevap("Şu an açık bir oyun görmüyorum.")
    if not hedef:
        return None
    # kurulu bir uygulama: "Chrome'u kapat", "hesap makinesini kapat", "TLauncher'dan çık"
    for anahtar in ("chrome", "firefox"):
        if icinde(hedef.split(), TAKMA_AD[anahtar], 0.85):
            hedef = {"chrome": "google chrome"}.get(anahtar, anahtar)
            break
    u = uygulama_bul(hedef) or uygulama_bul(kok(hedef))
    if not u:
        return Cevap(f"{hedef} adında bir uygulama bulamadım.")
    isim = u.get_display_name()
    if (u.get_id() or "").startswith("esselam"):
        return None
    if kucult(isim) == "oyunlar":
        acik = y.acik_oyunlar()
        return Cevap("Oyunları kapatıyorum.", lambda: (y.oyunlari_kapat(acik), y.esde_kapat()))
    if not y.uygulama_deseni(u):
        return Cevap(f"{isim} şu an açık görünmüyor.")
    return Cevap(f"{isim} kapatılıyor.", lambda: y.uygulama_kapat(u))


# ---------------------------------------------------------------- pencere, sekme ve sayfa kısayolları
SIRA_SOZ = {"birinci": 1, "ilk": 1, "ikinci": 2, "üçüncü": 3, "dördüncü": 4, "beşinci": 5, "altıncı": 6,
            "yedinci": 7, "sekizinci": 8}
BU_SOZ = set("""bu şu bunu şunu buna aktif etkin açık önümdeki öndeki şimdiki mevcut şuanki şu an üstteki en son
pencere penceresi penceresini pencereyi uygulamayı programı uygulama program uygulamasını""".split())
HEPSI_SOZ = ("bütün", "tüm", "hepsini", "hepsi", "tümünü", "tamamını", "her")
GECIS_KOK = ("değiş", "diğer", "başka", "öbür", "sonraki", "önceki", "geçiş", "sıradaki")


def _yeni_eklenti(y):
    """Yeni pencere komutları için eklenti hazır değilse söylenecek cevap; hazırsa None."""
    try:
        if y.eklenti_yontemi_var("Tus"):
            return None
    except y.EklentiYok:
        return _eklenti_gerek()
    return Cevap("Bunun için Esselam eklentisinin yeni sürümü kuruldu ama henüz devrede değil. "
                 "Bir kez oturumu kapatıp açtığınızda çalışacak.")


def _acik_tarayici(y):
    try:
        acik = y.pencere_listesi()
    except y.EklentiYok:
        return None
    return next((t for t in TARAYICILAR if _pencere_bul(acik, t)), None)


def kisayol_anla(m, k, ayar):
    """Pencereyi kapat / değiştir / sola yasla, Chrome sekmeleri, sayfayı yenile, geri git, kaydır...
    Yalnızca okur; asıl iş Cevap'ın eylemindedir."""
    import yetenekler as y
    kapat = any(w.startswith(KAPATMA_KOK) for w in k)
    pencere = any(w.startswith("pencere") for w in k)
    hepsi = any(w in HEPSI_SOZ for w in k) or "her şeyi" in m or \
        any(w.startswith(("pencereler", "uygulamalar", "programlar")) for w in k)
    ses_vb = any(w.startswith(("ses", "parlak", "ışı", "müzi", "şarkı", "alarm")) for w in k)

    def yap(eylem, soz=""):
        return _yeni_eklenti(y) or Cevap(soz, eylem)

    if m in ("alt tab", "alt tap", "alt tab yap", "alt tab bas"):
        return yap(lambda: y.etkin_pencere("sonraki"))
    # --- tarayıcı sekmeleri
    if any(w.startswith("sekme") for w in k) or (any(w in ("tab", "tabı", "tabları", "taba") for w in k) and
                                                  "alt" not in k):
        hata = _yeni_eklenti(y)
        if hata:
            return hata
        tarayici = _acik_tarayici(y)
        yeni = any(w.startswith("yeni") for w in k)
        if not tarayici:
            if yeni:
                return Cevap("İnterneti açıyorum.", lambda: tarayici_ac("https://www.google.com", ayar))
            return Cevap("Açık bir internet penceresi görmüyorum.")

        def tus(t, soz=""):
            return yap(lambda: y.tus(t, tarayici), soz)
        if any(x in m for x in ("geri aç", "geri getir", "kapattığım", "kapatılan", "kapanan", "kapattığımız")):
            return tus("ctrl+shift+t", "Kapattığınız sekmeyi geri açıyorum.")
        if kapat:
            if hepsi:
                return Cevap("Bu internet penceresindeki bütün sekmeleri kapatayım mı? Evet ya da hayır deyin.",
                             onay=lambda: y.tus("ctrl+shift+w", tarayici))
            return tus("ctrl+w")
        if yeni:
            return tus("ctrl+t")
        sira = next((SIRA_SOZ[w] for w in k if w in SIRA_SOZ), None)
        r = re.search(r"\b([1-8])\b", m)
        if sira or r:
            return tus(f"ctrl+{sira or r.group(1)}")
        if "son" in k or "sonuncu" in m or "en sağ" in m:
            return tus("ctrl+9")
        if any(w.startswith(("önceki", "geri", "sol")) for w in k):
            return tus("ctrl+shift+Tab")
        return tus("ctrl+Tab")

    # --- bütün pencereleri kapat
    if kapat and hepsi and (pencere or any(w.startswith(("uygulama", "program")) for w in k) or "her şeyi" in m):
        hata = _yeni_eklenti(y)
        if hata:
            return hata
        return Cevap("Bütün pencereleri kapatayım mı? Kaydedilmemiş bir işiniz varsa uygulamalar size sorar. "
                     "Evet ya da hayır deyin.", onay=y.hepsini_kapat)
    # --- önümdeki pencereyi kapat: "pencereyi kapat", "aktif pencereyi kapat", "bunu kapat"
    if kapat and (pencere or any(w in ("bunu", "şunu", "bu", "şu") for w in k)) and \
            all(w in BU_SOZ or w in DOLGU or w in KAPATMA_AT or w.startswith(KAPATMA_KOK) for w in k):
        return yap(lambda: y.etkin_pencere("kapat"))

    # --- pencereler arasında geçiş: "pencereleri değiştir", "diğer pencereye geç", "alt tab"
    if (pencere or any(w.startswith(("uygulama", "program")) for w in k)) and \
            any(w.startswith(GECIS_KOK) for w in k) and not kapat:
        return yap(lambda: y.etkin_pencere("onceki" if "önceki" in m else "sonraki"))
    # --- pencereyi sola / sağa yasla, ortala
    if (pencere or "ekranın" in k) and not kapat:
        islem = ("sola" if any(w.startswith("sol") for w in k) else
                 "saga" if any(w.startswith("sağ") for w in k) else
                 "ortala" if any(w.startswith("orta") for w in k) else None)
        if islem:
            return yap(lambda: y.etkin_pencere(islem))
    # --- genel bakış ve uygulama listesi
    if (pencere and any(w.startswith("pencereler") for w in k) and
            any(w.startswith(("göster", "listele", "gör")) for w in k)) or "genel bakış" in m or \
            (k[0].startswith("etkinlik") and len(k) <= 3):
        return yap(lambda: y.etkin_pencere("genelbakis"))
    if any(w.startswith("uygulama") for w in k) and (any(w.startswith(("göster", "listele", "menü", "liste"))
                                                         for w in k) or hepsi) and not kapat:
        return yap(lambda: y.etkin_pencere("uygulamalar"))
    # --- tam ekran ("pencere" denmese de)
    if "tam ekran" in m and not pencere:
        return yap(lambda: y.etkin_pencere("tamekran"))

    # --- sayfa / belge kısayolları (önümdeki pencereye)
    def tus(t, soz=""):
        return yap(lambda: y.tus(t), soz)
    if ses_vb or len(k) > 6:
        return None
    sayfa = any(w.startswith(("sayfa", "site")) for w in k)
    if any(w.startswith("yenile") for w in k) and (sayfa or len(k) <= 2):
        return tus("F5")
    if m in ("geri git", "geri dön", "geri gel", "geri gidelim", "geriye git", "bir geri", "geri") or \
            (sayfa and any(w.startswith(("geri", "önceki")) for w in k)):
        return tus("alt+Left")
    if m in ("ileri git", "ileri gel", "ileriye git", "ileri") or \
            (sayfa and any(w.startswith(("ileri", "sonraki")) for w in k)):
        return tus("alt+Right")
    kaydir = sayfa or any(w.startswith(("kaydır", "in", "çık", "git")) for w in k)
    if kaydir and not pencere:
        en = "en" in k or any(w.startswith(("son", "baş")) for w in k)
        if any(w.startswith("aşağı") for w in k) or (en and any(w.startswith("son") for w in k)):
            return tus("End" if en else "Page_Down")
        if any(w.startswith(("yukarı", "üst")) for w in k) or (en and any(w.startswith("baş") for w in k)):
            return tus("Home" if en else "Page_Up")
    yazi = any(w.startswith(("yazı", "sayfa", "harf")) for w in k)
    if any(w.startswith("yakınlaştır") for w in k) or (yazi and any(w.startswith("büyüt") for w in k)):
        return tus("ctrl+KP_Add")
    if any(w.startswith("uzaklaştır") for w in k) or (yazi and any(w.startswith("küçült") for w in k)):
        return tus("ctrl+KP_Subtract")
    if yazi and any(x in m for x in ("normal boyut", "eski boyut", "eski haline", "sıfırla")):
        return tus("ctrl+0")
    if len(k) <= 3:
        if any(w.startswith("kopyala") for w in k):
            return tus("ctrl+c")
        if any(w.startswith("yapıştır") for w in k):
            return tus("ctrl+v")
        if any(w in ("hepsini", "tümünü", "tamamını", "her") for w in k) and any(w.startswith("seç") for w in k):
            return tus("ctrl+a")
        if any(w.startswith("yazdır") for w in k):
            return tus("ctrl+p")
        if any(w.startswith(("dosya", "belge", "değişiklik")) for w in k) and any(w.startswith("kaydet") for w in k):
            return tus("ctrl+s", "Kaydediyorum.")
    return None


def _eklenti_gerek():
    import yetenekler
    kurulu = (Path.home() / ".local/share/gnome-shell/extensions" / yetenekler.EKLENTI).exists()
    if kurulu:
        return Cevap("Pencereleri yönetmemi sağlayan eklenti kurulu ama henüz devrede değil. "
                     "Bir kez oturumu kapatıp yeniden açtığınızda çalışacak.")
    return Cevap("Pencereleri yönetebilmem için Esselam'ın GNOME eklentisi gerekiyor. Esselam'ı yeniden "
                 "kurup bir kez oturumu kapatıp açmanız yeterli.")


def yetenek_anla(m, k, ayar, hitap):
    """Hesap, hava, namaz vakitleri, döviz, Vikipedi, müzik kontrolü, sistem ayarları, notlar..."""
    import ajanda
    import yetenekler as y
    ac = icinde(k, ACMA, 0.9)
    kapat = any(w.startswith(("kapat", "kapa")) for w in k)

    # --- pencereler: "Chrome penceresini aktif pencere yap", "YouTube'a geç", "pencereyi büyüt"
    cevap = kisayol_anla(m, k, ayar) or pencere_anla(m, k, ayar, y)
    if cevap:
        return cevap

    # --- şehir: "şehrim Ankara", "ben Kayseri'deyim", "konumum İzmir"
    r = re.search(r"\b(?:şehrim|şehir olarak|konumum|yaşadığım şehir|memleketim)\s+(\w+)", m) or \
        re.fullmatch(r"(?:ben )?(\w{3,}?)(?:dayım|deyim|tayım|teyim|liyim|lıyım|luyum|lüyüm)", m)
    if r:
        return _sehir_ayarla(r.group(1), ayar, hitap)

    # --- hesap: "yirmi üç çarpı on dört kaç", "iki yüzün yüzde on beşi"
    if any(w in y.ISLECLER for w in k):
        sonuc = y.hesapla(k)
        if sonuc == "sifira":
            return Cevap("Sıfıra bölme yapılamaz.")
        if sonuc is not None:
            return Cevap(f"Sonuç {y._ondalik(sonuc)}.")

    # --- namaz vakitleri
    if any(x in m for x in ("ezan", "namaz", "iftar", "sahur", "imsak")) or \
            (any(x in m for x in ("vakti", "vakit")) and any(x in m for x in VAKIT_SOZ)):
        yer = y.konum(ayar)
        if not yer:
            return _konum_iste(hitap)
        sehir, enlem, boylam = yer
        import datetime as dt
        simdi = dt.datetime.now()
        bugun = y.namaz_vakitleri(enlem, boylam)
        yarin = y.namaz_vakitleri(enlem, boylam, simdi.date() + dt.timedelta(days=1))
        istenen = next((v for w in k for s_, v in VAKIT_SOZ.items() if w.startswith(s_)), None)
        if "yarın" in k and istenen:
            return Cevap(f"Yarın {sehir} için {kucult(istenen)} vakti {yarin[istenen]:%H:%M}.")
        if istenen:
            an = bugun[istenen] if bugun[istenen] > simdi else yarin[istenen]
            kalan = an - simdi
            gun = "" if an.date() == simdi.date() else "yarın "
            sorulan = any(x in m for x in ("ne kadar", "kaç dakika", "kaç saat", "kaldı"))
            ek = f" {ajanda.sure_soyle(kalan)} kaldı." if kalan < dt.timedelta(hours=6) or sorulan else ""
            ad_ = {"Akşam": "iftar" if "iftar" in m else "akşam ezanı", "İmsak": "imsak",
                   "Güneş": "güneşin doğuşu"}.get(istenen, f"{kucult(istenen)} ezanı")
            return Cevap(f"{ajanda.buyuk(gun + ad_)} saat {an:%H:%M}.{ek}")
        sonraki = next(((a, t) for a, t in bugun.items() if t > simdi), ("İmsak", yarin["İmsak"]))
        liste = ", ".join(f"{kucult(a)} {t:%H:%M}" for a, t in bugun.items())
        return Cevap(f"{sehir} için bugün: {liste}. Sıradaki {kucult(sonraki[0])}, "
                     f"{ajanda.sure_soyle(sonraki[1] - simdi)} sonra.")

    # --- hava durumu
    if not ac and not icinde(k, ARAMA, 0.9) and (("hava" in k and any(x in m for x in ("nasıl", "durum", "derece", "soğuk", "sıcak",
                                                          "yağ", "ne olacak")))
                   or any(x in m for x in ("yağmur yağacak", "kar yağacak", "kaç derece", "şemsiye"))):
        yer = y.konum(ayar)
        if not yer:
            return _konum_iste(hitap)
        sehir, enlem, boylam = yer
        gun_no = 2 if ("öbür" in k or "yarından" in m) else 1 if any(w.startswith("yarın") for w in k) else 0
        try:
            return Cevap(y.hava_soyle(y.hava(enlem, boylam), gun_no, sehir, yagis_sor="yağ" in m))
        except Exception:
            return Cevap("Hava durumu için internete bağlanamadım.")

    # --- altın (Harem Altın)
    soru_fiyat = any(x in m for x in ("kaç", "ne kadar", "fiyat", "lira", "kur"))
    if soru_fiyat and ("altın" in m or "gümüş" in m or "ons" in k or
                       (any(w.startswith(("çeyrek", "gremse", "bilezik")) for w in k) and
                        not any(x in m for x in ("geçe", "kala")))):
        sayilar = [x for x in y.sayilari_oku([w for w in k if not w.startswith("ayar")]) if not isinstance(x, str)]
        miktar = sayilar[0] if sayilar and not re.search(r"\b(22|14|yirmi iki|on dört) ayar", m) else 1
        try:
            metin_ = y.altin_soyle(m, miktar)
        except Exception:
            return Cevap("Altın fiyatı için internete bağlanamadım.")
        return Cevap(metin_ or "Bu altın türünün fiyatını bulamadım.")

    # --- döviz
    para = next((y.PARA[w2] for w in k for w2 in y.PARA if w.startswith(w2)), None)
    if para and any(x in m for x in ("kaç", "ne kadar", "kur", "lira", "fiyat")):
        miktar = next((x for x in y.sayilari_oku(k) if not isinstance(x, str)), 1)
        try:
            deger = y.kur(para[0])
        except Exception:
            return Cevap("Döviz kuru için internete bağlanamadım.")
        if miktar == 1:
            return Cevap(f"1 {para[1]} yaklaşık {y._ondalik(deger)} Türk lirası.")
        return Cevap(f"{y._ondalik(miktar)} {para[1]} yaklaşık {y._ondalik(miktar * deger)} Türk lirası.")

    # --- müzik / video kontrolü (YouTube dahil, tarayıcıdaki oynatıcılar)
    if any(x in m for x in ("durdur", "duraklat")) or m in ("dur", "durdu", "sus", "müziği kapat", "videoyu kapat"):
        if y.calan_var("Playing"):
            return Cevap("", lambda: y.medya("Pause"))
        if len(k) <= 3:
            return Cevap("Şu an çalan bir şey görmüyorum.")
    if m in ("devam et", "devam ettir", "oynat", "müziği aç", "videoyu oynat", "devam", "videoya devam et",
             "müziğe devam et", "kaldığı yerden devam et") and y.calan_var("Paused"):
        return Cevap("", lambda: y.medya("Play"))
    if any(x in m for x in ("sonraki", "sıradaki", "geç")) and any(x in m for x in ("şarkı", "video", "parça")):
        return Cevap("", lambda: y.medya("Next"))
    if "önceki" in m and any(x in m for x in ("şarkı", "video", "parça")):
        return Cevap("", lambda: y.medya("Previous"))

    # --- pil
    if any(x in m for x in ("şarj", "batarya")) or "pil" in k or "pilim" in k:
        bilgi = y.pil()
        if not bilgi:
            return Cevap("Bu bilgisayarda pil görünmüyor; prize takılı çalışıyor.")
        yuzde, doluyor, dakika = bilgi
        ek = " Şarj oluyor." if doluyor else (f" Yaklaşık {ajanda.sure_soyle(dt_dk(dakika))} yeter."
                                               if dakika else "")
        return Cevap(f"Pil yüzde {round(yuzde)}.{ek}")

    # --- ekran görüntüsü
    if "ekran görüntüsü" in m or "ekranın fotoğrafı" in m or "ekran resmi" in m:
        return Cevap("Ekran görüntüsünü Resimler klasörüne kaydediyorum.", y.ekran_goruntusu)

    # --- görünüm ve donanım
    if any(x in m for x in ("karanlık mod", "karanlık tema", "gece modu", "koyu tema", "koyu mod")):
        if kapat:
            return Cevap("Aydınlık temaya geçiyorum.",
                         lambda: y.gsettings("org.gnome.desktop.interface", "color-scheme", "default"))
        return Cevap("Karanlık temaya geçiyorum.",
                     lambda: y.gsettings("org.gnome.desktop.interface", "color-scheme", "prefer-dark"))
    if any(x in m for x in ("aydınlık mod", "aydınlık tema", "açık tema", "gündüz modu")):
        return Cevap("Aydınlık temaya geçiyorum.",
                     lambda: y.gsettings("org.gnome.desktop.interface", "color-scheme", "default"))
    if "gece ışığı" in m or "mavi ışık" in m:
        acik = "false" if kapat else "true"
        return Cevap(f"Gece ışığını {'kapattım' if kapat else 'açtım'}.",
                     lambda: y.gsettings("org.gnome.settings-daemon.plugins.color", "night-light-enabled", acik))
    if "parlaklı" in m or any(w.startswith(("parlat", "karart")) for w in k):
        if any(x in m for x in ("azalt", "düşür", "karart", "kıs")):
            return Cevap("Ekranı biraz kararttım.", lambda: y.parlaklik("azalt"))
        return Cevap("Ekranı biraz parlattım.", lambda: y.parlaklik("artir"))
    if any(x in m for x in ("wifi", "wi fi", "vayfay", "vay fay", "kablosuz")):
        if kapat:
            return Cevap("Kablosuz interneti kapatıyorum. Açmak için: Esselam, wifi aç.", lambda: y.wifi(False))
        return Cevap("Kablosuz interneti açıyorum.", lambda: y.wifi(True))
    if any(x in m for x in ("bluetooth", "blutut", "bluetut", "blu tut")):
        if kapat:
            return Cevap("Bluetooth'u kapattım.", lambda: y.bluetooth(False))
        return Cevap("Bluetooth'u açtım.", lambda: y.bluetooth(True))

    # --- klasörler
    for ad_, tur in y.KLASORLER.items():
        if ad_ in m and ("klasör" in m or (ac and ad_ != "masaüstü")):
            return Cevap(f"{y.KLASOR_ADI[tur]} klasörünü açıyorum.", lambda t=tur: y.klasor_ac(t))

    # --- notlar: "not al: süt alınacak", "notlarımı oku"
    r = re.match(r"^(?:şunu )?(?:not al|not et|not yaz|bunu not al|not)\s+(.+)$", m) or \
        re.match(r"^(.+?)\s+(?:diye )?not (?:al|et)$", m)
    if r and not m.startswith(("notlar", "notum")):
        metin = r.group(1).strip()
        return Cevap(f"Not aldım: {metin}.", lambda: y.not_ekle(metin))
    if m.startswith(("notlarım", "notlarımı", "notları oku", "notlarımda")) or ("notlar" in m and "oku" in m):
        liste = y.notlar()
        if not liste:
            return Cevap("Henüz bir notunuz yok.")
        return Cevap("Son notlarınız: " + "; ".join(liste) + ".")

    # --- eğlence: zar, yazı tura, sayı tut, fıkra
    if "zar" in k or "zarı" in k or "zarları" in k:
        adet = 2 if any(w in ("iki", "2", "çift") for w in k) else 1
        zarlar = [random.randint(1, 6) for _ in range(adet)]
        return Cevap(f"Zar {zarlar[0]} geldi." if adet == 1 else
                     f"Zarlar {zarlar[0]} ve {zarlar[1]}, toplam {sum(zarlar)}.")
    if "yazı tura" in m or "yazı mı tura mı" in m or "para at" in m:
        return Cevap(random.choice(("Yazı geldi.", "Tura geldi.")))
    if any(x in m for x in ("sayı tut", "rastgele sayı", "rasgele sayı", "bir sayı söyle", "sayı seç")):
        r = re.search(r"(\d+) (?:ile|ila|-) (\d+)", m)
        alt, ust = (int(r.group(1)), int(r.group(2))) if r else (1, 100)
        alt, ust = min(alt, ust), max(alt, ust)
        return Cevap(f"{alt} ile {ust} arasında {random.randint(alt, ust)} dedim.")
    if any(w.startswith(("fıkra", "espri", "şaka")) for w in k) or "beni güldür" in m:
        return Cevap(random.choice(y.FIKRALAR))

    # --- bilgisayar bilgileri
    if any(w.startswith(("disk", "depolama", "hard")) for w in k) or \
            ("boş yer" in m or "yer var mı" in m or "ne kadar yer" in m):
        return Cevap(y.disk_durumu())
    if any(w.startswith(("bellek", "ram", "hafıza")) for w in k) and len(k) <= 6:
        return Cevap(y.bellek_durumu())
    if "bilgisayar" in m and re.search(r"(ne zamandır|ne zamandan beri|kaç saattir|ne kadar zamandır|"
                                       r"ne kadar süredir|ne kadar süre) aç", m):
        return Cevap(y.acik_kalma_suresi())
    if any(x in m for x in ("internet var mı", "internet bağlantısı var mı", "internete bağlı mıyım",
                            "internet çalışıyor mu", "internet gidiyor mu", "internet geldi mi",
                            "internet bağlantım", "internet kesik mi", "internet gitti mi")):
        return Cevap("İnternet bağlantınız var." if y.internet_var_mi() else
                     "Şu an internete bağlanamıyorum. Modeme ya da kablosuz bağlantıya bakar mısınız?")
    if ("çöp" in m or "geri dönüşüm" in m) and not any(x in m for x in ("boşalt", "temizle", "sil")):
        return Cevap("Çöp kutusunu açıyorum.", y.cop_kutusu_ac)
    if any(x in m for x in ("oturumu kapat", "oturumdan çık", "oturumu sonlandır", "hesaptan çık",
                            "hesabımdan çık", "oturumu kapatır")) or m in ("çıkış yap", "çıkış yapalım"):
        return Cevap("Oturumu kapatayım mı? Açık işleriniz kapanır. Evet ya da hayır deyin.",
                     onay=y.oturumu_kapat)

    # --- atasözü
    if "atasöz" in m or "güzel bir söz" in m or "bir söz söyle" in m:
        return Cevap(random.choice(y.ATASOZLERI))

    # --- bilgisayarı uyutma
    if "bilgisayar" in m and any(x in m for x in ("uyut", "uyku")):
        return Cevap("Bilgisayarı uyku moduna alayım mı? Evet ya da hayır deyin.",
                     onay=lambda: subprocess.Popen(["systemctl", "suspend"]))

    # --- günaydın: kısa günlük özet
    if k[0] == "günaydın" and len(k) <= 3:
        import datetime as dt
        b = dt.date.today()
        parca = [f"Günaydın{hitap}. Bugün {b.day} {AYLAR[b.month - 1]} {GUNLER[b.weekday()]}."]
        try:
            olaylar = ajanda.olaylari_getir(dt.datetime.now(), dt.datetime.combine(b, dt.time(23, 59)))
            if olaylar:
                parca.append(f"Bugün takviminizde {len(olaylar)} iş var. İlki {ajanda.saat_soyle(olaylar[0][0])} "
                             f"{olaylar[0][2]}." if not olaylar[0][1] else
                             f"Bugün takviminizde {len(olaylar)} iş var: {olaylar[0][2]}.")
        except Exception:
            pass
        yer = y.konum(ayar)
        if yer:
            try:
                v = y.hava(yer[1], yer[2])
                parca.append(f"Hava {y.HAVA_KODU.get(v['current']['weather_code'], 'değişken')}, "
                             f"{y._derece(v['current']['temperature_2m'])} derece.")
            except Exception:
                pass
        return Cevap(" ".join(parca), devam_dinle=True)

    # --- Vikipedi: "Mimar Sinan kimdir", "fotosentez nedir"
    r = re.match(r"^(.+?)\s+(?:kimdir|kim|nedir|ne demek|nerededir|nerede|hakkında bilgi ver|"
                 r"hakkında bilgi|kaç yaşında)$", m)
    if r and r.group(1) not in ("sen", "siz", "bu", "o", "şu", "senin adın", "adın", "saat", "bugün"):
        konu = r.group(1)
        try:
            bulunan = y.vikipedi(konu)
        except Exception:
            return Cevap("Bunun için internete bağlanamadım.")
        # yanlış duyulmuş bir sözcükle alakasız bir maddeye düşmeyelim: başlık söylenene benzemeli
        def ilgili(baslik, ozet):
            metin_ = harfsiz(baslik + " " + ozet[:200]).split()
            onemli = [a for a in harfsiz(konu).split() if len(a) >= 3]
            tutan = sum(1 for a in onemli if any(benzer(a, b, 0.88) for b in metin_))
            return onemli and tutan / len(onemli) >= 0.6
        if bulunan and bulunan[1] and ilgili(*bulunan):
            return Cevap(bulunan[1])
        return Cevap(f"{konu} hakkında bir bilgi bulamadım.")
    return None


def dt_dk(dakika):
    import datetime as dt
    return dt.timedelta(minutes=dakika)


def anla(metin, ayar):
    """Söylenen cümleyi yorumlar, yapılacak işi ve verilecek cevabı döndürür."""
    ad = ayar.get("ad", "")
    hitap = f" {ad}" if ad else ""
    m = sadelestir(metin)
    k = m.split()
    if not k:
        return Cevap("Sizi duyamadım, tekrar söyler misiniz?", devam_dinle=True)

    youtube = icinde(k, TAKMA_AD["youtube"])
    google = icinde(k, TAKMA_AD["google"]) and not icinde(k, TAKMA_AD["chrome"], 0.85)
    ac = icinde(k, ACMA, 0.9)
    devam = icinde(k, DEVAM, 0.8) or "kaldı" in m
    ara = icinde(k, ARAMA, 0.9)
    izle = icinde(k, IZLE, 0.9)

    # --- "dosyayı kaydet" bir belge kısayoludur, takvim kaydı değil
    if re.fullmatch(r"(?:bu )?(?:dosyayı|belgeyi|değişiklikleri|sayfayı) kaydet(?: et)?", m):
        return kisayol_anla(m, k, ayar)
    # --- ajanda, alarm, hatırlatma
    cevap = ajanda_anla(m, k, ayar, hitap) or yetenek_anla(m, k, ayar, hitap)
    if cevap:
        return cevap

    # --- bilgisayarı kapatma / yeniden başlatma
    if ("iptal" in m or "vazgeç" in m) and zamanlayici_var():
        return Cevap("Tamam, kapatmayı iptal ettim.", iptal_et)
    if m in ("iptal", "iptal et", "vazgeç", "vazgeçtim") or ("iptal" in m and "kapat" in m):
        return Cevap("Şu an iptal edilecek bir kapatma yok.")
    bilgisayar = "bilgisayar" in m or "pc" in k
    if bilgisayar and ("kapat" in m or "yeniden başlat" in m or "kapan" in m):
        eylem = "yeniden" if "yeniden" in m else "kapat"
        is_adi = "yeniden başlatacağım" if eylem == "yeniden" else "kapatacağım"
        sure = sure_bul(m)
        if sure:
            return Cevap(f"Tamam{hitap}. Bilgisayarı {sure_soyle(sure)} sonra {is_adi}. "
                         "Vazgeçerseniz Esselam, iptal et demeniz yeter.",
                         lambda: zamanlayici_kur(sure, eylem))
        return Cevap(f"Bilgisayarı hemen {'yeniden başlatayım' if eylem == 'yeniden' else 'kapatayım'} mı? "
                     "Evet ya da hayır deyin.",
                     onay=lambda: zamanlayici_kur(5, eylem))

    # --- ad öğrenme
    eslesme = re.search(r"(?:benim adıma?|adım|bana) (\w+(?: \w+)?)(?: de| diye seslen| diyebilirsin)?$", m)
    if eslesme and ("adım" in m or m.endswith(" de") or "seslen" in m):
        yeni = eslesme.group(1).title()
        ayar["ad"] = yeni
        return Cevap(f"Memnun oldum {yeni}. Bundan sonra size böyle hitap edeceğim.")

    # --- kapanma / gizlenme
    if m in ("kapan", "kendini kapat", "güle güle", "programı kapat", "esselamı kapat") or \
            ("kendini" in m and "kapat" in m):
        return Cevap(f"Güle güle{hitap}. Görüşmek üzere.", kapan=True, devam_dinle=False)
    cevap = kapatma_anla(m, k, ayar)
    if cevap:
        return cevap
    if any(x in m for x in ("gizlen", "kaybol", "saklan", "küçül")) or \
            ("kendini" in m and any(x in m for x in ("küçü", "gizle", "izle"))):
        return Cevap("Peki, buradayım. Esselam demeniz yeter.", gizlen=True, devam_dinle=False)

    # --- YouTube geçmişi: "geçmişime bak son Abdülhamid bölümünü aç", "en son izlediğim videoyu aç"
    sonraki = any(w.startswith(("sonraki", "yeni")) for w in k) and any(w.startswith("bölüm") for w in k)
    gecmis = any(w.startswith("geçmiş") for w in k) or "son izlediğim" in m or "en son izlediğim" in m or \
        (any(w in ("son", "sonuncu") for w in k) and any(w.startswith(("bölüm", "video")) for w in k)) or sonraki
    if gecmis:
        konu = " ".join(w for w in gecmis_konusu(k).split() if not w.startswith(("sonraki", "yeni")))
        bulunan = youtube_gecmisi(konu) or youtube_gecmisi(konu, gevsek=True)
        if bulunan and sonraki:
            # "Payitaht Abdülhamid 140. Bölüm" -> YouTube'da "Payitaht Abdülhamid 141. Bölüm" ara
            baslik = bulunan[1].removesuffix(" - YouTube")
            r = re.search(r"(\d+)\s*\.?\s*[Bb]ölüm", baslik)
            if r:
                yeni = baslik[:r.start()] + f"{int(r.group(1)) + 1}. Bölüm"
                adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(yeni)
                return Cevap(f"Son izlediğiniz {r.group(1)}. bölümdü. {int(r.group(1)) + 1}. bölümü buluyorum.",
                             lambda: tarayici_ac(adres, ayar))
        if bulunan:
            url, baslik, _ = bulunan
            return Cevap(f"{baslik.removesuffix(' - YouTube')}. Açıyorum.", lambda: tarayici_ac(url, ayar))
        if konu:
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)
            return Cevap(f"Geçmişinizde {konu} bulamadım. YouTube'da arıyorum.",
                         lambda: tarayici_ac(adres, ayar))
        return Cevap("Tarayıcı geçmişinizde YouTube videosu bulamadım.")

    # --- YouTube: kaldığımız yerden devam
    if devam and (youtube or "izle" in m or "video" in m or len(k) >= 2):
        konu = konu_cikar(k, ["video", "videosu", "videoyu", "izlediğimiz", "izlediğim", "bölüm", "dizi"])
        bulunan = youtube_gecmisi(konu) or youtube_gecmisi(konu, gevsek=True)
        if bulunan:
            url, baslik, _ = bulunan
            return Cevap(f"{baslik.removesuffix(' - YouTube')}. Kaldığınız yerden açıyorum.",
                         lambda: tarayici_ac(url, ayar))
        if konu:
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)
            return Cevap(f"Geçmişte {konu} bulamadım. YouTube'da arıyorum.",
                         lambda: tarayici_ac(adres, ayar))

    # --- YouTube'da bir şey arama / izleme
    if youtube:
        konu = konu_cikar(k, ["video", "videosu", "videoyu", "videolar"])
        # Yorum: daha önce izlenen bir şey söylendiyse (ör. "Abdülhamit") aramak yerine geçmişten aç.
        # Açıkça "ara" denirse YouTube'da arar.
        if konu and not ara:
            bulunan = youtube_gecmisi(konu, gevsek=True)
            if bulunan:
                url, baslik, _ = bulunan
                return Cevap(f"Geçmişinizden açıyorum: {baslik.removesuffix(' - YouTube')}. "
                             "Aramamı isterseniz: Esselam, YouTube'da ara deyin.",
                             lambda: tarayici_ac(url, ayar))
        if konu and (ara or izle or ac):
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)
            return Cevap(f"YouTube'da {konu} arıyorum.", lambda: tarayici_ac(adres, ayar))
        return Cevap("YouTube'u açıyorum.", lambda: tarayici_ac("https://www.youtube.com", ayar))

    # --- sık kullanılan siteler: Instagram, WhatsApp Web, e-Devlet...
    for anahtar, (adlar, adres, soylenis) in SITELER.items():
        if icinde(k, adlar, 0.9) and not (ara and anahtar in ("haberler",)):
            soz = soylenis if soylenis.startswith("e-") else soylenis[0].upper() + soylenis[1:]
            return Cevap(f"{soz} açıyorum.", lambda a=adres: tarayici_ac(a, ayar))

    # --- Google'da arama
    if (google and (ara or len(k) > 2)) or (ara and len(k) >= 2):
        konu = konu_cikar(k, ["internette", "internet", "google'da", "googleda"])
        if konu:
            adres = "https://www.google.com/search?q=" + urllib.parse.quote(konu)
            return Cevap(f"{konu} için arama yapıyorum.", lambda: tarayici_ac(adres, ayar))
    if google and ac:
        return Cevap("Google'ı açıyorum.", lambda: tarayici_ac("https://www.google.com", ayar))

    # --- ses
    if "ses" in k or "sesi" in k or "sesini" in k:
        if any(x in m for x in ("aç", "yükselt", "artır", "arttır")):
            return Cevap("Sesi açtım.", lambda: ses_ayari("artir"))
        if any(x in m for x in ("kıs", "azalt", "düşür", "alçalt")):
            return Cevap("Sesi kıstım.", lambda: ses_ayari("azalt"))
        if "kapat" in m or "sessiz" in m:
            return Cevap("", lambda: ses_ayari("kapat"))
    if "sessize al" in m:
        return Cevap("", lambda: ses_ayari("kapat"))

    # --- ekran kilidi
    if "kilit" in m:
        return Cevap("Ekranı kilitliyorum.",
                     lambda: subprocess.Popen(["loginctl", "lock-session"]), devam_dinle=False)

    # --- tarayıcılar ve uygulamalar
    if icinde(k, TAKMA_AD["chrome"], 0.85):
        return Cevap("Chrome'u açıyorum.", lambda: _once_one_getir(
            "chrome", lambda: tarayici_ac("about:blank", {"tarayici": "google-chrome"})))
    if icinde(k, TAKMA_AD["firefox"], 0.85):
        return Cevap("Firefox'u açıyorum.", lambda: _once_one_getir("firefox", lambda: uygulama_ac("firefox")))
    if ac and any(x in m for x in ("internet", "tarayıcı")):
        return Cevap("İnterneti açıyorum.", lambda: tarayici_ac("https://www.google.com", ayar))
    if ac:
        istek = konu_cikar(k, ["uygulama", "uygulamasını", "programı", "program"])
        if istek:
            for anahtar in BILINEN_UYGULAMA:
                if benzer(istek, anahtar, 0.8) or re.search(rf"\b{anahtar}\b", istek):
                    istek = anahtar
                    break
            u = uygulama_bul(istek) or uygulama_bul(kok(istek))
            if u:
                isim = u.get_display_name()
                return Cevap(f"{isim} açılıyor.", lambda: u.launch([], None))
            # yedek: Chrome'a gevşek benzerlik ("george aç" -> Chrome)
            if icinde(istek.split(), TAKMA_AD["chrome"], 0.8):
                return anla("chrome aç", ayar)
            return Cevap(f"{istek} adında bir uygulama bulamadım.")

    # --- sohbet
    if "selam" in m and len(k) <= 3:
        return Cevap(f"Aleykümselam{hitap}. Buyurun.", devam_dinle=True)
    if any(x in m for x in ("merhaba", "günaydın", "iyi akşamlar", "iyi günler")):
        saat = datetime.datetime.now().hour
        selam = "Günaydın" if saat < 11 else ("İyi akşamlar" if saat >= 18 else "Merhaba")
        return Cevap(f"{selam}{hitap}. Size nasıl yardımcı olabilirim?", devam_dinle=True)
    if "nasılsın" in m or "naber" in m or "ne haber" in m:
        return Cevap(f"İyiyim, teşekkür ederim{hitap}. Siz nasılsınız?", devam_dinle=True)
    if any(x in m for x in ("teşekkür", "sağ ol", "sağol", "eyvallah", "eline sağlık")):
        return Cevap(f"Rica ederim{hitap}. Her zaman buradayım.", devam_dinle=False)
    if "adın ne" in m or "sen kimsin" in m or "kimsin" in m:
        return Cevap("Benim adım Esselam. Pardus için yapılmış sesli yardımcınızım.")
    if "saat" in k and ("kaç" in m or len(k) <= 2):
        simdi = datetime.datetime.now()
        return Cevap(f"Saat {simdi.hour}:{simdi.minute:02d}.")
    if "tarih" in m or "günlerden" in m or "bugün ayın" in m or "hangi gün" in m:
        b = datetime.date.today()
        return Cevap(f"Bugün {b.day} {AYLAR[b.month - 1]} {b.year}, {GUNLER[b.weekday()]}.")
    if "neler yapabilirsin" in m or "ne yapabilirsin" in m or "yardım" in m:
        return Cevap("Uygulama ve site açarım, YouTube'da kaldığınız videoyu bulurum. Toplantılarınızı "
                     "takvime yazar, alarm ve hatırlatma kurarım. Hava durumunu, namaz vakitlerini, döviz "
                     "kurunu ve altın fiyatını söylerim, hesap yaparım, Vikipedi'den bilgi okurum, not alırım. Müziği durdurur, "
                     "sesi, parlaklığı, Wi-Fi'ı ayarlarım. Pencereleri ve internet sekmelerini değiştirir, kapatırım; "
                     "oyunları açıp kapatırım. Zar atar, fıkra anlatırım. Mesela: Esselam, öğle ezanı ne zaman?")

    # --- yalnızca bir uygulama adı ya da "Minecraft oynayalım / oyun oynamak istiyorum"
    kalan = [w for w in k if w not in DOLGU and not w.startswith(("oyna", "istiyo", "açalım", "lazım"))]
    if 0 < len(kalan) <= 3 and not kapatma_sozu(k):
        # "Minecraft art" gibi: son kelime yanlış duyulmuş "aç" olabilir
        u = uygulama_bul(" ".join(kalan), 0.9) or (len(kalan) > 1 and uygulama_bul(" ".join(kalan[:-1]), 0.9))
        if u:
            isim = u.get_display_name()
            return Cevap(f"{isim} açılıyor.", lambda: u.launch([], None))

    # --- akıllı mod (yerel yapay zekâ varsa)
    cevap = akilli_cevap(metin, ad)
    if cevap:
        return Cevap(cevap)
    return Cevap("Bunu henüz anlayamadım. Başka türlü söyler misiniz?", devam_dinle=True)


def anlasildi(cevap):
    """Cevap gerçekten bir şey anlamış mı (yoksa 'anlayamadım / bulamadım' mı)?"""
    soz = cevap.soz or ""
    if soz.startswith(("Bunu henüz anlayamadım", "Sizi duyamadım")) or "adında bir uygulama bulamadım" in soz \
            or "penceresi bulamadım" in soz or "hakkında bir bilgi bulamadım" in soz:
        return False
    return True


def anla_en_iyi(adaylar, ayar):
    """Aynı cümlenin iki ayrı duyuluşundan (Whisper ve hafif model) anlaşılanı seçer.

    Hafif modelin duyduğu, bilinen bir komut kalıbıyla birebir aynıysa ona öncelik verilir
    ("masaüstünü getir" gibi kısa komutlarda o daha isabetlidir); yoksa Whisper'ınki önce denenir.
    """
    adaylar = [a for a in adaylar if a and a.strip()]
    if not adaylar:
        return Cevap("Sizi duyamadım, tekrar söyler misiniz?", devam_dinle=True)
    if len(adaylar) > 1 and sadelestir(adaylar[1]) in set(komut_kaliplari()):
        adaylar = [adaylar[1], adaylar[0]]
    ilk = None
    for aday in adaylar:
        cevap = anla_coklu(aday, ayar)
        if anlasildi(cevap):
            return cevap
        ilk = ilk or cevap
    return ilk


BAGLAC = r"\b(?:ve sonra|ondan sonra|sonra da|daha sonra|sonra|ardından|ayrıca|ve)\b"


def anla_coklu(metin, ayar):
    """'google gir sonra youtube gir' gibi art arda komutları sırayla yapar.

    Bölünen parçaların hepsi anlaşılırsa sırayla yapılır; anlaşılmazsa cümle bütün olarak yorumlanır
    (ör. 'Tom ve Jerry'yi YouTube'da aç' bölünmemeli).
    """
    m = sadelestir(metin)
    parcalar = [p.strip() for p in re.split(BAGLAC, m) if p.strip()]
    if len(parcalar) < 2 or re.search(r"\b(dakika|saat|gün|hafta|yarın|yarından|öğleden)\w* sonra", m):
        return anla(metin, ayar)
    cevaplar = [anla(p, ayar) for p in parcalar]
    if not all(c.eylem for c in cevaplar) or any(c.onay or c.kapan for c in cevaplar):
        return anla(metin, ayar)

    def hepsini_yap():
        import time
        for i, c in enumerate(cevaplar):
            if i:
                time.sleep(1.5)       # tarayıcı bir öncekini açmaya fırsat bulsun
            c.eylem()

    import threading
    soz = ", sonra ".join(c.soz.rstrip(".") for c in cevaplar if c.soz) + "."
    return Cevap(soz, lambda: threading.Thread(target=hepsini_yap, daemon=True).start(),
                 gizlen=any(c.gizlen for c in cevaplar))
