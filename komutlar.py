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
    # cümle başındaki uyandırma sözü ("Esselam, ben de iyiyim"): ardından söz varsa at
    metin = re.sub(r"^\W*(?:e[sş]+\s?-?\s?sel[aâ]m\w*|[iı]s+\s?sel[aâ]m\w*|eselam\w*)[\s,.!]+(?=\w)", "", metin)
    # cümle ortasında yeniden "Esselam" denmiş: "oyunlar aç, esselam, oyunlar aç"
    metin = re.sub(r"[\s,.!]+(?:e[sş]+\s?sel[aâ]m|[iı]s+\s?sel[aâ]m|eselam)\b[\s,.!]*", " ", metin).strip()
    metin = re.sub(r"[’'`´]", "", metin)
    # Whisper hesabı rakam ve işaretle yazar: "9 x 9", "5+3", "10/2", "%15", "2,5" -> sözle söylenen biçim
    metin = re.sub(r"(\d)\s*[×x*]\s*(?=\d)", r"\1 çarpı ", metin)
    metin = re.sub(r"(\d)\s*\+\s*(?=\d)", r"\1 artı ", metin)
    metin = re.sub(r"(\d)\s*[/÷]\s*(?=\d)", r"\1 bölü ", metin)
    metin = re.sub(r"(\d)\s+[-−–]\s+(?=\d)", r"\1 eksi ", metin)
    metin = re.sub(r"%\s*(\d)", r"yüzde \1", metin)
    metin = re.sub(r"(\d)\.(\d{3})\b", r"\1\2", metin)              # 1.250 -> 1250
    if "saat" not in metin:
        metin = re.sub(r"(\d),(\d)", r"\1virgül\2", metin)          # 2,5 -> 2virgül5 (tek kelime kalsın)
    metin = re.sub(r"[^\wçğıöşü ]+", " ", metin)
    metin = re.sub(r"\s+", " ", metin).strip()
    for yanlis, dogru in DUZELTME.items():
        metin = re.sub(rf"\b{yanlis}\b", dogru, metin)
    # cümle sonundaki "aç" sık sık "ağaç / taç / araç" diye duyuluyor
    metin = re.sub(r"\b(ağacı|taç|haç|araç|açık|acı)$", "aç", metin)
    # "… kaç" bazen "… aç"ın yanlış duyuluşudur; ama hesapta, fiyatta, derecede gerçekten "kaç"tır
    if "saat" not in metin and not re.search(r"\d|\b(artı|eksi|çarpı|bölü|kere|yüzde|üzeri|kök\w*|kare\w*|küp\w*|"
                                             r"dolar|euro|avro|sterlin|altın|lira|derece|yaş\w*|kilo|metre|"
                                             r"bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli|"
                                             r"altmış|yetmiş|seksen|doksan|yüz\w*|bin\w*)\b", metin):
        metin = re.sub(r"\bkaç$", "aç", metin)
    metin = re.sub(r"\bkapa$", "kapat", metin)
    # "saat 3 te" -> "saat 3te": sayıdan kopan eki geri yapıştır
    metin = re.sub(r"\b(\d+) (te|ta|de|da|e|a|ye|ya|ten|tan|den|dan|e kadar|a kadar)\b", r"\1\2", metin)
    # aynı cümle iki kez söylenmiş: "oyunlar aç oyunlar aç" -> "oyunlar aç"
    metin = re.sub(r"^(\w+(?: \w+){0,4}) \1$", r"\1", metin)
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
    "kuran": (["kuran", "kuranı", "kuranıkerim", "kuranı kerim", "mushaf", "mushafı"],
              "https://kuran.diyanet.gov.tr/mushaf", "Kur'an-ı Kerim'i"),
    "radyo": (["radyo", "radyoyu", "radyolar", "radyoları"], "https://www.trtdinle.com/radyolar", "radyoları"),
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
    try:                                   # kullanıcının kendi öğrettiği komutlar
        import ogrenme
        kalip += list(ogrenme.rutinler())
    except Exception:
        pass
    kalip += """sus|sus artık|yanlış anladın|onu demedim|neler öğrendin|öğrendiklerini unut|sesimi tanı
    |sesime alış|yeni komut öğret|kendi komutlarım|komutlarım neler|film modu|dediğimde|deyince
    |vazgeç|her gün|her sabah|her akşam|her gece|hafta içi|hafta sonu|her cuma|her pazartesi|saatte bir
    |her gün saat dokuzda ilacımı hatırlat|ilacımı hatırlat|hatırlatmalarım neler|zamanlanmış komutlarım
    |hatırlatmayı iptal et|namaz vakitlerini hatırlat|ezan vaktini hatırlat|sabah ezanını da hatırlat
    |namaz hatırlatmasını kapat|ezandan on dakika önce haber ver|çalıştır""".replace("\n", "").split("|")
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
    |internet çalışıyor mu|çöp kutusunu aç|oturumu kapat|çıkış yap|ekranı kilitle
    |bir daha|tekrar|ne dedin|tekrar söyle|şunu yaz|bunu yaz|seçili yazıyı oku|seçtiğim yazıyı oku|bunu oku
    |şunu oku|kopyaladığımı oku|panodakini oku|sesi yüzde elli yap|sesi yarıya indir|sesi sonuna kadar aç
    |kilometre kaç mil|kaç santim|kaç gram|kaç litre|kaç derece|yılbaşına kaç gün var|kaç gün kaldı
    |kaç gün sonra|hangi güne denk geliyor|kaç yaşında|kronometreyi başlat|kronometreyi durdur
    |kronometre kaç oldu|kıble ne tarafta|kıble nerede|ay hangi evrede|bu gece dolunay mı|haberleri oku
    |haberleri söyle|gündemde ne var|son dakika|ne demek|kelimesinin anlamı|dosyasını aç|klasörünü aç
    |müziklerimi çal|müzik çal|hangi programlar açık|açık pencereler|ekran kaydını başlat|ekran kaydını durdur
    |yazı boyutunu büyüt|yazı boyutunu küçült|yazılar çok küçük|büyüteci aç|büyüteci kapat
    |ekran okuyucuyu aç|ekran okuyucuyu kapat|rahatsız etme modunu aç|rahatsız etme modunu kapat
    |bildirimleri aç|duvar kağıdını değiştir|bilgisayarın sıcaklığı kaç|bilmece sor|cevabı ne
    |akşama ne pişirsem|bugün ne yesek|radyo aç|kuranı kerimi aç|kuran aç|listeye ekle|alışveriş listesine ekle
    |alışveriş listemi oku|listemde ne var|listeden çıkar|listeyi temizle""".replace("\n", "").split("|")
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
                    and not w.startswith(("geçmiş", "izledi", "istediğ", "bölüm", "video", "youtube", "yutub",
                                          "oynat", "oynad", "oynar"))
                    and not icinde([w], TAKMA_AD["youtube"], 0.85))


_GECMIS_ONBELLEK = {}


def _gecmis_oku(desen, basliksiz=False):
    """Chrome / Firefox geçmişinde adresi desene uyan sayfalar: [(url, başlık, zaman)], yeniden eskiye."""
    import time
    kayit = _GECMIS_ONBELLEK.get(desen)
    if kayit and time.time() - kayit[0] < 8:
        return kayit[1]
    ev = Path.home()
    kaynaklar = []
    for profil in ("google-chrome", "chromium"):
        for d in (ev / ".config" / profil).glob("*/History"):
            kaynaklar.append(("chrome", d))
    for d in (ev / ".mozilla/firefox").glob("*/places.sqlite"):
        kaynaklar.append(("firefox", d))
    sorgu = {
        "chrome": "SELECT url, title, last_visit_time/1000000-11644473600 FROM urls "
                  "WHERE url LIKE ? ORDER BY last_visit_time DESC LIMIT 3000",
        "firefox": "SELECT url, title, last_visit_date/1000000 FROM moz_places "
                   "WHERE url LIKE ? ORDER BY last_visit_date DESC LIMIT 3000",
    }
    satirlar = []
    for tur, yol in kaynaklar:
        try:
            with tempfile.TemporaryDirectory() as gecici:
                kopya = Path(gecici) / "gecmis.sqlite"
                shutil.copy2(yol, kopya)  # tarayıcı açıkken dosya kilitli olur
                for ek in ("-journal", "-wal"):  # henüz ana dosyaya yazılmamış son ziyaretler
                    if Path(str(yol) + ek).exists():
                        shutil.copy2(str(yol) + ek, str(kopya) + ek)
                with sqlite3.connect(kopya) as db:
                    satirlar += [(u, b, z or 0) for u, b, z in db.execute(sorgu[tur], (desen,)).fetchall()
                                 if b or basliksiz]
        except Exception:
            continue
    satirlar.sort(key=lambda x: x[2], reverse=True)
    _GECMIS_ONBELLEK[desen] = (time.time(), satirlar)
    return satirlar


def _youtube_satirlari():
    """Chrome / Firefox geçmişindeki YouTube videoları: [(url, başlık, zaman)], yeniden eskiye."""
    return _gecmis_oku("%youtube.com/watch%")


def _video_kimligi(url):
    r = re.search(r"[?&]v=([\w-]{11})", url)
    return r.group(1) if r else url


def youtube_videolari():
    """Geçmişteki YouTube videoları, her video bir kez: [(url, başlık, zaman)], yeniden eskiye."""
    gorulen, liste = set(), []
    for u, b, z in _youtube_satirlari():
        v = _video_kimligi(u)
        if v not in gorulen:
            gorulen.add(v)
            liste.append((u, b, z))
    return liste


# YouTube'da en son ne yapıldı (yalnızca işler yazar, anla() okur): "ilk videoyu aç", "başka bir şarkı çal",
# "ondan önceki videoyu aç" gibi devam sözleri buna bakar.
YT = {"arama": None, "arama_zaman": 0.0, "oynanan": [], "gecmis_sira": None, "gecmis_zaman": 0.0}
YT_SURE = 1800          # yarım saat sonra "ilk videoyu aç" artık eski aramaya bakmaz


def son_youtube_aramasi():
    """Son yarım saatte YouTube'da aranan söz ve zamanı: Esselam'ın yaptığı ya da elle yapılan arama.
    Yoksa (None, 0)."""
    simdi = time.time()
    esselam = (YT["arama"], YT["arama_zaman"]) if YT["arama"] else (None, 0.0)
    elle = (None, 0.0)
    for u, _b, z in _gecmis_oku("%youtube.com/results?search_query=%", basliksiz=True)[:1]:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query).get("search_query")
        if q:
            elle = (q[0].strip(), z)
    soz, zaman = max(esselam, elle, key=lambda x: x[1])
    if soz and simdi - zaman < YT_SURE:
        return soz, zaman
    return None, 0.0


def _youtube_oynat(sorgu, ayar, sira=0, rastgele=False, yeni=False, icermeli=None):
    """YouTube'da 'sorgu' aramasında çıkan bir videoyu doğrudan açar; söylenecek sözü döndürür.
    sira: kaçıncı sonuç (0 = en üstteki), rastgele: ilk birkaç sonuçtan biri, yeni: daha önce açılmamış olan,
    icermeli: başlığında bu geçen ilk sonuç (ör. '141. Bölüm')."""
    import yetenekler as y
    sonuclar = y.youtube_sonuclari(sorgu)
    arama_adresi = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(sorgu)
    if not sonuclar:
        tarayici_ac(arama_adresi, ayar)
        YT.update(arama=sorgu, arama_zaman=time.time(), oynanan=[])
        return f"Videoyu seçemedim; YouTube'da {sorgu} aramasını açıyorum."
    if YT["arama"] != sorgu:
        YT["oynanan"] = []
    secilen = None
    if icermeli:
        secilen = next((s for s in sonuclar if harfsiz(icermeli) in harfsiz(s[1])), None)
    if secilen is None and (rastgele or yeni):
        adaylar = [s for s in sonuclar[:10] if s[0] not in YT["oynanan"]] or sonuclar[:10]
        secilen = random.choice(adaylar[:5]) if rastgele else adaylar[0]
    if secilen is None:
        if sira >= len(sonuclar):
            return f"Arama sonuçlarında {len(sonuclar)} video var; o kadar aşağıda video yok."
        secilen = sonuclar[sira]
    YT.update(arama=sorgu, arama_zaman=time.time(), gecmis_sira=None)
    YT["oynanan"].append(secilen[0])
    tarayici_ac(f"https://www.youtube.com/watch?v={secilen[0]}", ayar)
    return f"{okunur_baslik(secilen[1])}. Açıyorum." if secilen[1] else "Videoyu açıyorum."


def okunur_baslik(baslik):
    import yetenekler as y
    return y.baslik_sadelestir((baslik or "").removesuffix(" - YouTube")) or "Video"


def muzik_sozu_mu(k):
    return any(w.startswith(("şarkı", "türkü", "müzi", "ilahi", "klip", "parça", "dinle", "dinlet", "marş", "kaside"))
               or w in ("çal", "çalsana", "çalar", "çalın") for w in k)


SIRA_SOZU = (("ilk", 0), ("birinci", 0), ("en üstteki", 0), ("ikinci", 1), ("üçüncü", 2), ("dördüncü", 3),
             ("beşinci", 4), ("altıncı", 5))


def youtube_devam_anla(m, k, ayar):
    """YouTube'da az önce yapılana bağlı sözler:
    'ekrandaki ilk videoyu aç', 'ikinci şarkıyı çal'  -> son aramadaki o sıradaki video
    'başka bir şarkı çal', 'farklı bir video aç'      -> son aramadan başka bir video ya da geçmişte bir öncekisi
    'ondan önceki videoyu aç', 'geçmişimdeki ikinci videoyu aç' -> tarayıcı geçmişinde geriye doğru"""
    video = any(w.startswith(("video", "şarkı", "türkü", "sonuç", "çıkan", "klip", "parça", "ilahi")) for w in k)
    fiil = any(w in ACMA or w.startswith(("aç", "çal", "oynat", "izle", "tıkla", "başlat", "dinle", "koy", "bas"))
               for w in k) and not any(w.startswith(("açık", "kapat")) for w in k)
    sira = next((i for soz, i in SIRA_SOZU if re.search(rf"\b{soz}", m)), None)
    baska = any(w in ("başka", "farklı", "değişik", "diğer") for w in k)
    onceki = any(w.startswith("önceki") for w in k)
    if (baska or onceki) and any(w.startswith(("bölüm", "tane")) for w in k):
        video = True                        # "başka bir tane çal", "ondan önceki bölümü aç"
    if not (video and fiil):
        return None
    gecmis = any(w.startswith("geçmiş") for w in k)
    simdi = time.time()
    arama, arama_zaman = son_youtube_aramasi() if (sira is not None or baska) and not gecmis else (None, 0.0)
    gecmis_yakin = YT["gecmis_sira"] is not None and simdi - YT["gecmis_zaman"] < YT_SURE
    # geçmişte gezinme: "geçmişimdeki ikinci video", "ondan önceki video", geçmişten açtıktan sonra "başka video"
    if gecmis and sira is not None:
        hedef = sira
    elif (onceki and (gecmis or gecmis_yakin)) or (baska and gecmis_yakin and YT["gecmis_zaman"] > arama_zaman):
        hedef = (YT["gecmis_sira"] + 1) if gecmis_yakin else 1
    else:
        hedef = None
    if hedef is not None:
        videolar = youtube_videolari()
        if hedef >= len(videolar):
            return Cevap("Geçmişinizde daha eski bir YouTube videosu bulamadım.")
        url, baslik, _ = videolar[hedef]

        def ac():
            YT.update(gecmis_sira=hedef, gecmis_zaman=time.time())
            tarayici_ac(url, ayar)
        return Cevap(f"{okunur_baslik(baslik)}. Açıyorum.", ac)
    if arama and sira is not None:
        return Cevap("", lambda: _youtube_oynat(arama, ayar, sira=sira))
    if arama and baska:
        return Cevap("", lambda: _youtube_oynat(arama, ayar, rastgele=muzik_sozu_mu(k), yeni=True))
    if sira is not None and any(w.startswith("ekran") for w in k):
        return Cevap("Ekranda hangi aramanın olduğunu bilemedim. Mesela: YouTube'da Neşet Ertaş çal deyin.")
    return None


def _gecmisten_ac(bulunan, ayar, ek="Açıyorum."):
    """Geçmişte bulunan videoyu açar ve geçmişteki yerini hatırlar ("ondan önceki videoyu aç" için)."""
    url, baslik, _ = bulunan
    videolar = youtube_videolari()
    vid = _video_kimligi(url)
    sira = next((i for i, v in enumerate(videolar) if _video_kimligi(v[0]) == vid), 0)

    def ac():
        YT.update(gecmis_sira=sira, gecmis_zaman=time.time(), arama_zaman=0.0)
        tarayici_ac(url, ayar)
    return Cevap(f"{okunur_baslik(baslik)}. {ek}", ac)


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
        self.metin = None          # anlaşılan komut (ekranda gösterilir, "bir daha" için saklanır)


# Son konuşma (yalnızca esselam.py yazar; anla() sadece okur): "bir daha", "ne dedin", bilmecenin cevabı
ESZAMANLI = False     # True: rutin/çoklu komut adımları iş parçacığı açmadan sırayla yapılır (zamanlı komutlar)
SON = {"komut": None, "soz": None, "bilmece": None, "ogretim": None, "son_ogrenilen": None, "beklenen": None}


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
    # "beni sabah yedide kaldır" uyandırmaktır ("alarmı kaldır" ise iptal)
    if "beni" in k and not any(w.startswith("alarm") for w in k) and any(w.startswith("kaldır") for w in k):
        k = ["uyandır" if w.startswith("kaldır") else w for w in k]
        m = " ".join(k)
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
BU_SOZ = set("""bu şu o bunu şunu onu buna aktif etkin açık önümdeki öndeki şimdiki mevcut şuanki şu an üstteki en son
pencere penceresi penceresini pencereyi uygulamayı programı uygulama program uygulamasını""".split())
HEPSI_SOZ = ("bütün", "tüm", "hepsini", "hepsi", "tümünü", "tamamını", "her")
GECIS_KOK = ("değiş", "diğer", "başka", "öbür", "sonraki", "önceki", "geçiş", "sıradaki")


def _yeni_eklenti(y, yontem="Tus"):
    """Yeni pencere komutları için eklenti hazır değilse söylenecek cevap; hazırsa None."""
    try:
        if y.eklenti_yontemi_var(yontem):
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
    if kapat and (pencere or any(w in ("bunu", "şunu", "onu", "bu", "şu") for w in k)) and \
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
    yazi = any(w.startswith(("yazı", "sayfa", "harf")) for w in k) and \
        not any(w.startswith(("boyut", "bilgisayar", "ekrandaki", "bütün", "sistem", "tip")) for w in k)
    if any(w.startswith("yakınlaştır") for w in k) or (yazi and any(w.startswith("büyüt") for w in k)):
        return tus("ctrl+KP_Add")
    if any(w.startswith("uzaklaştır") for w in k) or (yazi and any(w.startswith("küçült") for w in k)):
        return tus("ctrl+KP_Subtract")
    if yazi and any(x in m for x in ("normal boyut", "eski boyut", "eski haline", "sıfırla")):
        return tus("ctrl+0")
    if len(k) <= 3:
        if any(w.startswith("kopyala") for w in k) and not any(w.startswith("oku") for w in k):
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



# ---------------------------------------------------------------- bağlam: "bir daha", "ne dedin", "cevabı ne"
TEKRAR_YAP = {"bir daha", "bir daha yap", "tekrar", "tekrar yap", "tekrarla", "yine", "yine yap", "aynısını yap",
              "bir kere daha", "bir kez daha", "biraz daha", "daha", "bir tane daha", "yap bir daha", "tekrar et"}
NE_DEDIN = {"ne dedin", "ne dediniz", "anlamadım", "duyamadım", "duymadım", "bir daha söyle", "tekrar söyle",
            "tekrar söyler misin", "yine söyle", "ne", "efendim", "tekrar eder misin", "bir daha söyler misin"}


def baglam_anla(m, k, ayar):
    bilmece = SON["bilmece"]
    if bilmece and time.time() - bilmece[1] > 300:
        bilmece = None                      # beş dakikadan eski bilmece unutulur
    if bilmece and len(k) <= 4 and any(x in m for x in ("cevab", "bilemedim", "bilmiyorum", "pes", "bulamadım",
                                                         "söyle bakalım")):
        c = Cevap(f"Cevabı: {bilmece[0]}")
        c.bilmece = ""
        return c
    if bilmece and len(k) <= 3 and m not in TEKRAR_YAP and m not in NE_DEDIN:
        dogru = harfsiz(kucult(bilmece[0])).split()
        if dogru and any(benzer(w, dogru[0], 0.8) or w.startswith(dogru[0][:4]) for w in harfsiz(m).split()):
            c = Cevap(f"Bildiniz! Cevap: {bilmece[0]}")
            c.bilmece = ""
            return c
    if m in NE_DEDIN:
        return Cevap(SON["soz"] or "Henüz bir şey söylemedim.")
    if m in TEKRAR_YAP:
        if SON["komut"]:
            c = anla(SON["komut"], ayar)
            c.metin = SON["komut"]
            return c
        return Cevap("Neyi tekrarlayayım? Henüz bir şey yapmadım.")
    return None


# ---------------------------------------------------------------- alışveriş listesi
LISTE = r"(?:alışveriş )?liste(?:m|me|ye|sine|mize|yi|mi|si|de|mde|sinde|den|mden|sinden)?"


def _ogeler(metin):
    parca = re.split(r",| ve | ile ", f" {metin} ")
    return [p.strip() for p in parca if p.strip() and p.strip() not in ("bir", "biraz", "de", "da")]


def liste_anla(m, k):
    if not any(w.startswith("liste") for w in k):
        return None
    import yetenekler as y
    r = re.search(rf"^(?:{LISTE} )?(.+?) (?:{LISTE} )?(?:ekle|yaz|kaydet|koy)\w*$", m)
    if r and ("liste" in m) and not r.group(1).startswith("liste"):
        ogeler = _ogeler(re.sub(rf"\b{LISTE}\b", " ", r.group(1)))
        if ogeler:
            yazi = ", ".join(ogeler)
            return Cevap(f"Alışveriş listesine ekledim: {yazi}.", lambda: y.liste_ekle(ogeler))
    r = re.search(rf"(?:{LISTE} )?(.+?) (?:{LISTE} )?(?:çıkar|sil|kaldır|at)\w*$", m)
    if r and any(w.startswith(("listeden", "listemden", "listesinden")) for w in k):
        oge = re.sub(rf"\b{LISTE}\b", " ", r.group(1)).strip()
        liste = y.liste_oku()
        bul = next((o for o in liste if benzer(o, oge, 0.8) or o in oge), None)
        if not bul:
            return Cevap(f"Listede {oge} yok.")
        return Cevap(f"{bul} listeden çıktı.", lambda: y.liste_cikar(bul))
    if any(x in m for x in ("temizle", "boşalt", "hepsini sil", "listeyi sil", "listemi sil")):
        return Cevap("Alışveriş listesinin hepsini sileyim mi? Evet ya da hayır deyin.",
                     onay=lambda: y.liste_yaz([]))
    if any(w.startswith(("oku", "söyle", "ne", "neler", "göster")) for w in k) or len(k) <= 2:
        liste = y.liste_oku()
        if not liste:
            return Cevap("Alışveriş listeniz boş. Eklemek için: Esselam, listeye ekmek ekle deyin.")
        return Cevap(f"Listenizde {len(liste)} şey var: " + ", ".join(liste) + ".")
    return None


# ---------------------------------------------------------------- dikte: "şunu yaz: ..."
DIKTE_ENGEL = ("tatil", "saati", "mevsim", "ayı", "geldi", "gelince", "günü", "aylar")


def dikte_anla(metin, m):
    r = re.match(r"^(?:esselam[\s,]*)?(şunu |bunu |aşağıdakini )?yaz(?:ar mısın|ar mısınız|sana|ın)?\b[\s:,.-]*(.*)$",
                 metin.strip(), re.I | re.S)
    if not r or not r.group(2).strip():
        return None
    yazi = r.group(2).strip()
    ilk = kucult(yazi.split()[0]).strip(".,!?")
    if not r.group(1) and (len(yazi.split()) < 2 or ilk.startswith(DIKTE_ENGEL)):
        return None
    if r.group(1) is None and re.match(r"^(takvim|ajanda|not|deftere|listeye)", kucult(yazi)):
        return None
    yazi = re.sub(r"\s*\b(yeni satır|alt satır|satır başı)\b\s*", "\n", yazi, flags=re.I)
    import yetenekler as y
    hata = _yeni_eklenti(y, "Yaz")
    if hata:
        return hata
    return Cevap("", lambda: y.yaz(yazi))


# ---------------------------------------------------------------- yeni yetenekler
AY_ADI = {a.lower(): i + 1 for i, a in enumerate("Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim "
                                                  "Kasım Aralık".split())}


def _tarih_soyle(t):
    return f"{t.day} {AYLAR[t.month - 1]} {t.year} {GUNLER[t.weekday()]}"


def _ay_bul(k):
    for i, w in enumerate(k):
        for ad, no in AY_ADI.items():
            if w.startswith(ad[:3]) and (w.startswith(ad) or len(w) <= len(ad) + 4):
                return i, no
    return None, None


def yeni_yetenekler(m, k, ayar, hitap):
    import yetenekler as y
    bugun = datetime.date.today()

    # --- ses düzeyi: "sesi yüzde 50 yap", "sesi yarıya indir", "sesi sonuna kadar aç"
    if any(w in ("ses", "sesi", "sesini") for w in k):
        yuzde = None
        r = re.search(r"\b(\d{1,3})\b", m)
        if "sonuna kadar" in m or "en yüksek" in m or "fulle" in m or "tam aç" in m:
            yuzde = 100
        elif "yarı" in m:
            yuzde = 50
        elif "en kısık" in m or "en düşük" in m or "en az" in m:
            yuzde = 10
        elif r and ("yüzde" in m or "yap" in k or "getir" in k or "ayarla" in m):
            yuzde = int(r.group(1))
        else:
            sayi = [x for x in y.sayilari_oku(k) if not isinstance(x, str)]
            if sayi and ("yüzde" in m or "yap" in k or "ayarla" in m):
                yuzde = int(sayi[0])
        if yuzde is not None and 0 <= yuzde <= 100:
            return Cevap(f"Sesi yüzde {yuzde} yaptım.", lambda: y.ses_duzeyi_ayarla(yuzde))

    # --- seçili yazıyı / panodakini oku
    if any(w.startswith(("oku", "seslendir")) for w in k) and len(k) <= 6 and \
            (any(w.startswith(("seç", "işaretle")) for w in k) or m in ("bunu oku", "şunu oku", "bunu sesli oku",
                                                                        "şunu sesli oku", "oku bakalım")):
        hata = _yeni_eklenti(y, "Secili")
        if hata:
            return hata

        def oku():
            metin = y.secili_yazi()
            return y.okunacak(metin) if metin.strip() else "Seçili bir yazı bulamadım. Önce okunacak yeri fareyle seçin."
        return Cevap("", oku)
    if any(w.startswith(("pano", "kopyala")) for w in k) and any(w.startswith("oku") for w in k):
        hata = _yeni_eklenti(y, "Pano")
        if hata:
            return hata
        return Cevap("", lambda: y.okunacak(y.pano_yazisi()) or "Panoda bir yazı yok.")

    # --- birim çevirme: "5 kilometre kaç mil", "100 fahrenhayt kaç derece"
    if "kaç" in k or any(w.startswith(("çevir", "eder")) for w in k):
        sonuc = y.birim_cevir(k)
        if sonuc:
            return Cevap(sonuc)

    # --- tarih hesabı
    r = re.search(r"(\w+(?: \w+)?) (gün|hafta|ay|yıl) (sonra|önce|sonrası|öncesi)", m)
    if r and any(x in m for x in ("hangi gün", "ne gün", "günlerden", "tarih", "ayın kaçı", "neye denk",
                                  "hangi tarih", "kaçı")):
        sayi = [x for x in y.sayilari_oku(r.group(1).split()) if not isinstance(x, str)]
        if sayi:
            n = int(sayi[-1]) * (-1 if r.group(3).startswith("önce") else 1)
            gun = {"gün": 1, "hafta": 7}.get(r.group(2))
            if gun:
                t = bugun + datetime.timedelta(days=n * gun)
            else:
                ay = bugun.month - 1 + n * (12 if r.group(2) == "yıl" else 1)
                yil, ay = bugun.year + ay // 12, ay % 12 + 1
                import calendar
                t = datetime.date(yil, ay, min(bugun.day, calendar.monthrange(yil, ay)[1]))
            return Cevap(f"{_tarih_soyle(t)}.")
    if any(x in m for x in ("kaç gün", "kaç hafta", "ne kadar var", "ne kadar kaldı")) or \
            ("hangi gün" in m and _ay_bul(k)[1]):
        hedef = None
        if any(w.startswith(("yılbaşı", "yeni yıl")) for w in k):
            hedef = datetime.date(bugun.year + 1, 1, 1)
        else:
            i, ay = _ay_bul(k)
            if ay:
                gun = [x for x in y.sayilari_oku(k[:i]) if not isinstance(x, str)]
                if gun and 1 <= gun[-1] <= 31:
                    try:
                        hedef = datetime.date(bugun.year, ay, int(gun[-1]))
                    except ValueError:
                        hedef = None
                    if hedef and hedef < bugun and not any(x in m for x in ("geçti", "geçen", "geçmiş")):
                        hedef = hedef.replace(year=bugun.year + 1)
        if hedef:
            fark = (hedef - bugun).days
            if "hangi gün" in m or "denk" in m:
                return Cevap(f"{_tarih_soyle(hedef)}.")
            if fark == 0:
                return Cevap("O gün bugün!")
            if fark < 0:
                return Cevap(f"{_tarih_soyle(hedef)} {-fark} gün önceydi.")
            hafta = f", yani {fark // 7} hafta {fark % 7} gün" if fark >= 14 and fark % 7 else \
                (f", yani tam {fark // 7} hafta" if fark >= 14 else "")
            return Cevap(f"{_tarih_soyle(hedef)} için {fark} gün var{hafta}.")
    r = re.search(r"\b(19\d\d|20\d\d)\b", m)
    if r and any(x in m for x in ("kaç yaşında", "yaşı kaç", "kaç yaş", "yaşındayım", "yaşında olur")):
        yas = bugun.year - int(r.group(1))
        return Cevap(f"{r.group(1)} doğumlu biri bu yıl {yas} yaşına girer; doğum günü geçmediyse {yas - 1} yaşındadır.")

    # --- kronometre
    if any(w.startswith("kronometre") for w in k):
        gecen = y.kronometre_gecen()
        if any(w.startswith(("başla", "çalıştır", "aç", "sıfırla", "kur")) for w in k):
            return Cevap("Kronometreyi başlattım. Durdurmak için: Esselam, kronometreyi durdur.", y.kronometre_baslat)
        if any(w.startswith(("durdur", "bitir", "kapat", "dur")) for w in k):
            if not y.KRONOMETRE["baslangic"]:
                return Cevap("Kronometre çalışmıyor." if not gecen else f"Kronometre {y.sure_metni(gecen)}da durmuştu.")
            return Cevap(f"Kronometreyi durdurdum: {y.sure_metni(gecen)}.", y.kronometre_durdur)
        if not gecen:
            return Cevap("Kronometre çalışmıyor. Başlatmak için: Esselam, kronometreyi başlat.")
        return Cevap(f"Kronometre {y.sure_metni(gecen)} gösteriyor.")

    # --- kıble, ay
    if any(w.startswith("kıble") for w in k):
        yer = y.konum(ayar)
        if not yer:
            return _konum_iste(hitap)
        return Cevap(y.kible_soyle(*yer))
    if ("ay" in k and any(x in m for x in ("evre", "hilal", "dolunay", "nasıl", "durumu", "hangi"))) or \
            "dolunay" in m or "ayın evresi" in m or "ay dede" in m:
        ad, isik = y.ay_evresi()
        return Cevap(f"Bu gece ay {ad} hâlinde, yüzeyinin yaklaşık yüzde {isik} kadarı aydınlık.")

    # --- haberler (okuma; "haberleri aç" siteyi açar)
    if (any(w.startswith("haber") for w in k) and not any(w in ("aç", "gir", "açar") for w in k) and
            any(x in m for x in ("oku", "söyle", "anlat", "neler", "ne var", "var mı", "son", "bugün"))) or \
            "gündem" in m or "manşet" in m or "son dakika" in m:
        try:
            basliklar = y.haber_basliklari(5)
        except OSError:
            return Cevap("Haberler için internete bağlanamadım.")
        if not basliklar:
            return Cevap("Şu an haber başlıklarını alamadım.")
        return Cevap("TRT Haber manşetleri: " + ". ".join(b.rstrip(".") for b in basliklar) + ".")

    # --- sözlük: "tevazu ne demek", "hasbelkader kelimesinin anlamı"
    r = re.search(r"^(.+?) (?:kelimesi(?:nin)? |sözcüğü(?:nün)? |ne )?(?:ne demek(?:tir)?|anlamı ne(?:dir)?|"
                  r"anlamı|manası ne|manası|ne anlama gelir)\b", m)
    if r:
        kelime = re.sub(r"\b(kelimesi|kelimesinin|sözcüğü|sözcüğünün|tdk|sözlükte)\b", "", r.group(1)).strip()
        if kelime and len(kelime.split()) <= 3:
            try:
                anlam = y.tdk_anlam(kelime)
            except (OSError, ValueError):
                return Cevap("Sözlüğe bakmak için internete bağlanamadım.")
            return Cevap(anlam or f"TDK sözlüğünde {kelime} diye bir kelime bulamadım.")

    # --- dosya bul / aç: "vize dosyasını aç", "Enerji Görünümü klasörünü bul"
    r = re.search(r"^(.+?) (?:adlı |isimli )?(dosya|belge|klasör|resim|fotoğraf)\w* (?:\w+ )?(aç|bul|göster)\w*", m)
    if r and r.group(1) not in ("indirilenler", "belgeler", "masaüstü", "resimler", "müzik", "videolar"):
        ad = re.sub(r"\b(belgelerde|belgelerimde|bilgisayarda|bilgisayardaki|benim|şu|bu)\b", "", r.group(1)).strip()
        if ad:
            yol = y.dosya_bul(ad)
            if not yol:
                return Cevap(f"Adında {ad} geçen bir dosya bulamadım.")
            return Cevap(f"{yol.name} açılıyor.", lambda: y.dosya_ac(yol))

    # --- bilgisayardaki müzikler
    if any(x in m for x in ("müziklerimi", "şarkılarımı", "bilgisayardaki müzik", "bilgisayardaki şarkı",
                            "müzik çal", "şarkı çal", "rastgele şarkı", "müzik dinlet")) and "youtube" not in m:
        dosyalar = y.muzik_listesi()
        if not dosyalar:
            return Cevap("Müzik klasörünüzde şarkı bulamadım. İsterseniz: Esselam, radyo aç deyin.")
        return Cevap(f"Müzik klasörünüzden {len(dosyalar)} şarkıyı karışık çalıyorum.", lambda: y.muzik_cal(dosyalar))

    # --- açık pencereler
    if any(x in m for x in ("hangi pencere", "hangi program", "hangi uygulama", "neler aç", "açık pencere",
                            "açık program", "açık uygulama", "kaç pencere", "kaç program", "kaç uygulama")) and \
            not any(w.startswith(("kapat", "değiş", "geç")) for w in k):
        try:
            acik = y.pencere_listesi()
        except y.EklentiYok:
            return _eklenti_gerek()
        adlar = list(dict.fromkeys(p["uygulama"] or p["baslik"] for p in acik if p.get("uygulama") != "Esselam"))
        if not adlar:
            return Cevap("Şu an açık bir pencere yok.")
        return Cevap(f"{len(adlar)} uygulama açık: " + ", ".join(adlar) + ".")

    # --- ekran kaydı (GNOME'un kendi kaydedicisi)
    # "ekran kaydı al", "ekran videosu çek"; ama "ekrandaki ilk videoyu aç" YouTube isteğidir
    if any(w in ("ekran", "ekranı", "ekranın") for w in k) and "görüntüsü" not in m and \
            (any(w.startswith(("kayd", "kayıt")) for w in k) or re.search(r"\bekran(?:ın)? video", m)):
        hata = _yeni_eklenti(y)
        if hata:
            return hata
        durdur = any(w.startswith(("durdur", "bitir", "kapat")) for w in k)
        return Cevap("" if durdur else "Ekran kaydını başlatıyorum. Bitirmek için yine aynı şeyi söyleyin.",
                     lambda: y.tus("ctrl+shift+alt+r"))

    # --- görme kolaylığı ve rahatsız etme
    kapat = any(w.startswith(("kapat", "kapa", "durdur", "iptal")) for w in k)
    if any(x in m for x in ("yazı boyutu", "yazı tipi", "bilgisayarın yazı", "ekrandaki yazı", "bütün yazı",
                            "sistem yazı", "harfleri büyüt", "harfleri küçült", "yazılar çok küçük",
                            "yazılar çok büyük")):
        yon = ("normal" if any(x in m for x in ("normal", "eski", "sıfırla")) else
               "kucult" if any(x in m for x in ("küçült", "çok büyük", "azalt")) else "buyut")
        return Cevap({"normal": "Yazı boyutunu normale döndürdüm.", "kucult": "Yazıları biraz küçülttüm.",
                      "buyut": "Yazıları biraz büyüttüm."}[yon], lambda: y.yazi_boyutu(yon))
    if any(w.startswith(("büyüteç", "büyüteci")) for w in k) or "ekran büyüteci" in m:
        return Cevap("Büyüteci kapattım." if kapat else "Büyüteci açtım. Kapatmak için: Esselam, büyüteci kapat.",
                     lambda: y.buyutec(not kapat))
    if "ekran okuyucu" in m or "orca" in k:
        return Cevap("Ekran okuyucuyu kapattım." if kapat else "Ekran okuyucuyu açıyorum.",
                     lambda: y.ekran_okuyucu(not kapat))
    if "rahatsız etme" in m or "bildirimleri" in m or "sessiz mod" in m:
        if kapat and "rahatsız etme" in m or any(x in m for x in ("bildirimleri aç", "bildirimleri göster")):
            return Cevap("Bildirimler yeniden açık.", lambda: y.rahatsiz_etme(False))
        return Cevap("Rahatsız etme modunu açtım; bildirimler ekrana gelmeyecek.", lambda: y.rahatsiz_etme(True))
    if "duvar kağıdı" in m or "duvar kâğıdı" in m or "arka plan resmi" in m or "masaüstü resmi" in m:
        return Cevap("Resimler klasörünüzden yeni bir duvar kâğıdı seçtim.",
                     lambda: y.duvar_kagidi_degistir() or None)

    # --- bilgisayar sıcaklığı
    if any(x in m for x in ("sıcaklığı", "ısındı mı", "kaç derece bilgisayar", "işlemci ısı", "fazla ısın")) and \
            "bilgisayar" in m or "işlemci sıcaklığı" in m:
        derece = y.bilgisayar_sicakligi()
        if derece is None:
            return Cevap("Bu bilgisayarın sıcaklığını okuyamadım.")
        durum = "gayet normal" if derece < 70 else "biraz sıcak" if derece < 85 else "çok sıcak, havalandırmasına bakın"
        return Cevap(f"İşlemci {round(derece)} derece, {durum}.")

    # --- bilmece, yemek önerisi
    if any(w.startswith("bilmece") for w in k):
        soru, cevap_ = random.choice(y.BILMECELER)
        c = Cevap(soru + " Bilemezseniz: cevabı ne, deyin.", devam_dinle=True)
        c.bilmece = (cevap_, time.time())
        return c
    if ("yemek" in m or "akşama" in m or "öğlene" in m) and any(x in m for x in ("ne pişir", "ne yesek", "ne yapsam",
                                                                               "ne yiyelim", "öner", "ne yapayım")):
        return Cevap(f"Bugün {random.choice(y.YEMEKLER)} olabilir. Afiyet olsun.")
    return None



# ---------------------------------------------------------------- öğrenme ve kendi komutları
RUTIN_KALIBI = re.compile(r"^(?:bana |sana )?(?:şunu |yeni bir komut |yeni komut |bir komut )?(?:öğren|öğret)\w*\s+"
                          r"(.+?)\s+(?:dediğimde|dediğim zaman|deyince|dersem|diyince|diyince|dediğim an)\s+(.+?)"
                          r"(?:\s+(?:şunları |bunları |hepsini )?(?:yapar mısın|yaparsın|yapacaksın)|\s+(?:şunları|bunları|hepsini) yap)?$")
RUTIN_KALIBI2 = re.compile(r"^(.+?)\s+(?:dediğimde|dediğim zaman|deyince|dersem|diyince)\s+(.+?)"
                           r"(?:\s+(?:şunları |bunları |hepsini )?(?:yapar mısın|yaparsın|yapacaksın)|\s+(?:şunları|bunları|hepsini) yap)?$")
OGRETIM_SOZ = ("yeni komut öğret", "komut öğret", "sana bir şey öğreteyim", "sana bir komut öğreteyim",
               "bir şey öğret", "yeni komut ekle", "kendi komutumu ekle", "yeni bir komut öğret", "öğren",
               "sana komut öğreteceğim", "sana bir şey öğreteceğim", "yeni komut")


def _adimlari_ayir(metin):
    parcalar = [p.strip(" ,") for p in re.split(BAGLAC + r"|,", metin) if p and p.strip(" ,")]
    return [p for p in parcalar if p not in ("yap", "et", "da", "de")]


def _rutin_hazirla(ad, adimlar_metni, ayar):
    """Öğretilen komutu denetler: (Cevap) — kaydetme eylemi ya da neden kaydedilemediği."""
    import ogrenme
    ad = sadelestir(ad)
    ad = re.sub(r"^(?:ben |eğer )", "", ad).strip()
    adimlar = _adimlari_ayir(sadelestir(adimlar_metni))
    if not ad or not adimlar:
        return Cevap("Komutun adını ve ne yapacağımı tam anlayamadım. Mesela şöyle deyin: Esselam, "
                     "film modu dediğimde sesi yüzde otuz yap ve rahatsız etme modunu aç.")
    if ad in ("esselam", "evet", "hayır", "tamam", "sus", "vazgeç", "iptal"):
        return Cevap(f"{ad} sözünü komut adı yapamam; başka bir ad seçer misiniz?")
    global _DENETLENIYOR
    _DENETLENIYOR = True                 # adımları denerken öğretim akışına yeniden girilmesin
    try:
        anlasilmayan = [a for a in adimlar if not anlasildi(anla(a, ayar)) or
                        anla(a, ayar).soz.startswith(("Tamam, öğrendim", "Tabii. Yeni komutun"))]
    finally:
        _DENETLENIYOR = False
    if anlasilmayan:
        return Cevap(f"Şu adımı anlayamadım: {anlasilmayan[0]}. Öğretmeyi bıraktım; o adımı başka türlü "
                     "söyleyerek yeniden deneyin.")
    liste = ", sonra ".join(adimlar)
    c = Cevap(f"Tamam, öğrendim. {ad.capitalize()} dediğinizde: {liste}.",
              lambda: (ogrenme.rutin_kaydet(ad, adimlar), SON.update(ogretim=None))[1])
    c.metin = None
    return c


_DENETLENIYOR = False


def ogretim_anla(m, k, ayar):
    """İki adımlı öğretim: 'yeni komut öğret' -> adı -> ne yapacağı."""
    if _DENETLENIYOR:
        return None
    durum = SON.get("ogretim")
    if not durum or time.time() - durum.get("zaman", 0) > 120:
        return None
    if m in ("vazgeç", "vazgeçtim", "iptal", "iptal et", "boş ver", "dur", "hayır"):
        return Cevap("Peki, öğretmeyi bıraktım.", lambda: SON.update(ogretim=None))
    if durum["asama"] == "ad":
        ad = re.sub(r"\b(komutun adı|adı|olsun|diye|de|deyin)\b", " ", m).strip()
        ad = re.sub(r"\s+", " ", ad)
        if not ad:
            return None
        c = Cevap(f"{ad.capitalize()} dediğinizde ne yapayım? Hepsini bir cümlede söyleyin. Mesela: sesi yüzde "
                  "otuz yap ve rahatsız etme modunu aç.",
                  lambda: SON.update(ogretim={"asama": "adimlar", "ad": ad, "zaman": time.time()}),
                  devam_dinle=True)
        return c
    if durum["asama"] == "adimlar":
        return _rutin_hazirla(durum["ad"], m, ayar)
    return None


def ogrenme_anla(m, k, ayar):
    """Öğrendiklerini sorma, unutma, yanlış öğreneni düzeltme, sesini tanıma."""
    import ogrenme
    if m in OGRETIM_SOZ or (any(w.startswith("öğret") for w in k) and "komut" in m and len(k) <= 5):
        return Cevap("Tabii. Yeni komutun adı ne olsun? Mesela: film modu.",
                     lambda: SON.update(ogretim={"asama": "ad", "zaman": time.time()}), devam_dinle=True)
    r = RUTIN_KALIBI.match(m)
    if r:
        return _rutin_hazirla(r.group(1), r.group(2), ayar)
    r = RUTIN_KALIBI2.match(m) if any(x in m for x in ("dediğimde", "dersem", "deyince", "dediğim zaman")) else None
    if r:                                   # "öğren" denmedi: yalnızca her şey anlaşılırsa öğretme sayılır
        c = _rutin_hazirla(r.group(1), r.group(2), ayar)
        if c.soz.startswith("Tamam, öğrendim"):
            return c
    if any(x in m for x in ("yanlış anladın", "yanlış anladınız", "onu demedim", "onu dememiştim", "yanlış öğrendin",
                            "yanlış oldu", "ben onu demedim")):
        son = SON.get("son_ogrenilen")
        if son:
            return Cevap(f"Özür dilerim. “{son}” sözünü bundan sonra öyle anlamayacağım.",
                         lambda: (ogrenme.unut(son), SON.update(son_ogrenilen=None))[1])
        return Cevap("Özür dilerim. Ne demek istediğinizi bir daha söyler misiniz?", devam_dinle=True)
    if any(x in m for x in ("neler öğrendin", "ne öğrendin", "öğrendiklerin", "öğrendiğin")) and \
            not any(x in m for x in ("unut", "sil")):
        ogr = ogrenme.ogrenilenler()
        rut = ogrenme.rutinler()
        if not ogr and not rut:
            return Cevap("Henüz bir şey öğrenmedim. Şunu mu dediniz diye sorduğumda evet derseniz ya da bana "
                         "yeni bir komut öğretirseniz hatırlarım.")
        parca = []
        if ogr:
            ornek = "; ".join(f"{d} deyince {k_}" for d, k_ in list(ogr.items())[-3:])
            parca.append(f"Sizin söyleyişinizden {len(ogr)} şey öğrendim. Mesela: {ornek}.")
        if rut:
            parca.append(f"Bana öğrettiğiniz komutlar: {', '.join(rut)}.")
        return Cevap(" ".join(parca))
    if any(w.startswith(("unut", "sil")) for w in k) and any(x in m for x in ("öğrendik", "öğrendiğin", "öğrendin")):
        return Cevap("Söyleyişinizden öğrendiğim her şeyi unutayım mı? Kendi komutlarınız kalır. Evet ya da hayır "
                     "deyin.", onay=lambda: ogrenme.unut())
    if any(x in m for x in ("kendi komutlarım", "öğrettiğim komutlar", "komutlarım neler", "rutinlerim")):
        rut = ogrenme.rutinler()
        if not rut:
            return Cevap("Henüz bana öğrettiğiniz bir komut yok. Mesela: Esselam, film modu dediğimde sesi yüzde "
                         "otuz yap ve rahatsız etme modunu aç, deyin.")
        return Cevap(f"{len(rut)} komutunuz var: " + "; ".join(f"{a}: {', '.join(v)}" for a, v in rut.items()) + ".")
    # "sesimi tanı" bir istektir; "sesimi tanıyorsun ama oğlumunkini tanımıyorsun" bir soru (sohbet cevaplar)
    if re.search(r"\b(?:sesimi tanı|sesimi öğren|sesime alış|beni tanı|sesime göre ayarla|telaffuzumu öğren|"
                 r"konuşmama alış)", m) and not re.search(r"\btanı(?:yo|mıyo|yamıyo|yamı|mı)", m):
        c = Cevap("", None)
        c.alistirma = True
        return c
    return None


def rutin_anla(m, k, ayar):
    """Kullanıcının öğrettiği komutları çalıştırır ya da siler."""
    import ogrenme
    rut = ogrenme.rutinler()
    if not rut:
        return None
    if any(w.startswith(("sil", "unut", "kaldır")) for w in k) and any(w.startswith("komut") for w in k):
        ad = re.sub(r"\b(komutunu|komutumu|komutu|sil|unut|kaldır|silsene|lütfen)\b", " ", m).strip()
        ad = re.sub(r"\s+", " ", ad)
        bul = next((a for a in rut if a == ad or benzer(a, ad, 0.85)), None)
        if bul:
            return Cevap(f"{bul.capitalize()} komutunu sileyim mi? Evet ya da hayır deyin.",
                         onay=lambda: ogrenme.rutin_sil(bul))
    ad = next((a for a in rut if a == m), None) or \
        next((a for a in rut if len(a) > 4 and benzer(a, m, 0.88)), None)
    if not ad:
        return None
    adimlar = rut[ad]
    cevaplar = [anla(a, ayar) for a in adimlar]

    def hepsini_yap():
        for i, c in enumerate(cevaplar):
            if i:
                time.sleep(0.8)
            try:
                if c.eylem:
                    c.eylem()
                if c.onay:                 # kullanıcının kendi tanımladığı adım: sormadan yap
                    c.onay()
            except Exception as hata:
                print("Rutin adımı yapılamadı:", hata)

    import threading
    bilgiler = [c.soz for c in cevaplar if c.soz and not c.eylem and not c.onay]
    c = Cevap(" ".join(bilgiler) or f"{ad.capitalize()}.",
              hepsini_yap if ESZAMANLI else lambda: threading.Thread(target=hepsini_yap, daemon=True).start())
    c.gizlen = any(x.gizlen for x in cevaplar)
    return c



# ---------------------------------------------------------------- tekrarlayan hatırlatmalar ve zamanlı komutlar
IPTAL_SOZ = ("iptal", "sil", "kaldır", "bırak", "durdur", "vazgeç", "kapat", "istemiyorum", "unut")


def _tekrar_listesi_soyle(liste):
    if not liste:
        return "Kurulu bir tekrarlayan hatırlatma ya da zamanlı komut yok."
    parca = [f"{t['aciklama']}: " + (f"{t['mesaj']} hatırlatması" if t["tur"] == "hatirlat" else t["komut"])
             for t in liste]
    return f"{len(liste)} zamanlanmış işiniz var: " + "; ".join(parca) + "."


def tekrar_anla(m, k, ayar, hitap):
    """'her gün saat 9da ilacımı hatırlat', 'her akşam 11de gece modunu çalıştır', listeleme ve iptal."""
    import zamanli
    hatirlat = any(w.startswith("hatırlat") for w in k)
    zamanla = any(w.startswith(("zamanla", "tekrarla")) for w in k)
    # --- listeleme
    if (any(x in m for x in ("hatırlatmalarım", "hatırlatıcılarım", "zamanlanmış", "zamanladığım",
                              "tekrarlayan hatırlatma", "zamanlı komut")) and
            not any(w.startswith(IPTAL_SOZ) for w in k)):
        return Cevap(_tekrar_listesi_soyle(zamanli.tekrarlar()))
    # --- iptal: "ilaç hatırlatmasını iptal et", "gece modu zamanlamasını sil", "bütün hatırlatmaları sil"
    if (any(w.startswith(("hatırlatma", "hatırlatıcı", "zamanlama", "zamanlı")) for w in k) or zamanla) and \
            any(w.startswith(IPTAL_SOZ) for w in k) and not any(w.startswith("namaz") or w.startswith("ezan") for w in k):
        liste = zamanli.tekrarlar()
        if not liste:
            return Cevap("Kurulu bir tekrarlayan hatırlatma ya da zamanlı komut yok.")
        if any(w in ("bütün", "tüm", "hepsini", "hepsi") for w in k):
            return Cevap(f"{len(liste)} zamanlanmış işin hepsini sileyim mi? Evet ya da hayır deyin.",
                         onay=lambda: [zamanli.tekrar_sil(t["id"]) for t in liste])
        sozcukler = [w for w in harfsiz(m).split() if len(w) >= 3 and not w.startswith(
            ("hatırlat", "zamanla", "zamanlı", "tekrar") + IPTAL_SOZ) and w not in ("her", "gün", "beni", "lütfen")]
        def puan(t):
            hedef = harfsiz(kucult(t["mesaj"] + " " + t["komut"] + " " + t["aciklama"])).split()
            return sum(1 for w in sozcukler if any(benzer(w[:5], h[:5], 0.8) for h in hedef))
        bul = max(liste, key=puan)
        if puan(bul) == 0 and len(liste) > 1:
            return Cevap(_tekrar_listesi_soyle(liste) + " Hangisini sileyim? Mesela: ilaç hatırlatmasını sil.",
                         devam_dinle=True)
        ne = f"{bul['mesaj']} hatırlatmasını" if bul["tur"] == "hatirlat" else f"{bul['komut']} zamanlamasını"
        return Cevap(f"{bul['aciklama']} {ne} sileyim mi? Evet ya da hayır deyin.",
                     onay=lambda: zamanli.tekrar_sil(bul["id"]))
    # --- yeni: tekrar sözü yoksa bu iş değil
    t = zamanli.tekrar_coz(m)
    if not t:
        return None
    is_metni = zamanli.zaman_sozlerini_at(m)
    if hatirlat:
        mesaj = ikinci_kisi(re.sub(r"\b(hatırlat\w*|unutma\w*|söyle|haber ver)\b", " ", is_metni)).strip()
        mesaj = re.sub(r"\s+", " ", mesaj)
        if not mesaj:
            return Cevap("Neyi hatırlatayım? Mesela: Esselam, her gün saat dokuzda ilacımı hatırlat.")
        soz = f"Tamam{hitap}. {t['aciklama'].capitalize()} size {mesaj} hatırlatacağım."
        if not t["saatli"] and "saat" not in t["aciklama"] and "dakika" not in t["aciklama"]:
            soz += " Başka bir saat isterseniz söyleyin, değiştiririm."
        return Cevap(soz, lambda: zamanli.tekrar_ekle("hatirlat", t["takvim"], t["aciklama"], mesaj=mesaj))
    # --- zamanlı komut: "her akşam 11de gece modunu çalıştır", "her sabah 8de haberleri oku"
    eylem_sozu = bool(re.search(r"\b(çalıştır|başlat|uygula|yap|oku|söyle|aç|kapat|kur|getir|göster|çal|gir|"
                                r"zamanla)\w*$", m))
    if not (eylem_sozu or zamanla or t["saatli"]):
        return None                      # "her gün hava nasıl" bir soru olabilir: zamanlama
    komut = re.sub(r"\s+(çalıştır|başlat|uygula|yap)\w*$", "", is_metni).strip()
    import ogrenme
    rut = ogrenme.rutinler()
    rutin = next((a for a in rut if komut == a or (komut.startswith(a[:-1]) and len(komut) - len(a) <= 3)), None)
    if rutin:
        komut = rutin
    else:
        komut = is_metni
        global _DENETLENIYOR
        _DENETLENIYOR = True
        try:
            deneme = anla(komut, ayar) if komut else None
        finally:
            _DENETLENIYOR = False
        if not komut or not deneme or not anlasildi(deneme) or deneme.onay and " mi de" in deneme.soz:
            ad = re.sub(r"\s+(çalıştır|başlat|uygula|yap)\w*$", "", is_metni).strip()
            ad = re.sub(r"(nu|nü|yu|yü|ı|i|u|ü)$", "", ad) if ad.endswith(("modunu", "modu")) else ad
            if ad:
                return Cevap(f"{ad} diye bir komut bilmiyorum. Önce öğretin, mesela: Esselam, {ad} dediğimde "
                             "sesi yüzde otuz yap. Sonra zamanlayabilirim.")
            return Cevap("Hangi komutu zamanlayayım? Mesela: Esselam, her akşam saat on birde film modunu "
                         "çalıştır.")
    return Cevap(f"Tamam{hitap}. {t['aciklama'].capitalize()} {komut} komutunu kendim yapacağım.",
                 lambda: zamanli.tekrar_ekle("komut", t["takvim"], t["aciklama"], komut=komut))


# ---------------------------------------------------------------- namaz vakti bildirimi
NAMAZ_VAKTI_SOZ = {"sabah": "İmsak", "imsak": "İmsak", "öğle": "Öğle", "ikindi": "İkindi", "akşam": "Akşam",
                   "yatsı": "Yatsı"}


def namaz_bildirim_anla(m, k, ayar):
    """'namaz vakitlerini hatırlat', 'ezandan on dakika önce haber ver', 'sabah ezanını da hatırlat',
    'namaz hatırlatmasını kapat'."""
    if not (any(w.startswith(("namaz", "ezan", "vakit")) for w in k) and
            any(w.startswith(("hatırlat", "haber", "bildir", "söyle", "uyar", "kapat", "iptal", "bırak", "durdur",
                              "istemiyorum", "sustur")) for w in k)):
        return None
    if any(x in m for x in ("ne zaman", "kaçta", "kaç dakika", "ne kadar")):
        return None                          # "öğle ezanı ne zaman" soru: yetenek_anla cevaplar
    import yetenekler
    import zamanli
    v = zamanli.namaz_ayari(ayar)
    kapat = any(w.startswith(("kapat", "iptal", "bırak", "durdur", "istemiyorum", "sustur")) for w in k) or \
        re.search(r"hatırlatma\b|hatırlatmasın\b|haber verme\b", m)
    secilen = [NAMAZ_VAKTI_SOZ[w2] for w in k for w2 in NAMAZ_VAKTI_SOZ if w.startswith(w2)]
    secilen = list(dict.fromkeys(secilen))
    if kapat:
        if secilen and v["acik"]:
            kalan = [x for x in v["vakitler"] if x not in secilen]
            if kalan:
                adlar = " ve ".join(zamanli.VAKIT_SOYLE[x] for x in secilen)
                return Cevap(f"Tamam, {adlar} vaktini artık hatırlatmayacağım.",
                             lambda: zamanli.namaz_ac(ayar, vakitler=kalan))
        if not v["acik"]:
            return Cevap("Namaz vakti hatırlatması zaten kapalı.")
        return Cevap("Namaz vakti hatırlatmasını kapattım.", lambda: zamanli.namaz_kapat(ayar))
    yer = yetenekler.konum(ayar)
    if not yer:
        return _konum_iste(f" {ayar['ad']}" if ayar.get("ad") else "")
    vakitler = list(v["vakitler"]) if v["acik"] else list(zamanli.VARSAYILAN_VAKITLER)
    if secilen:
        vakitler = list(dict.fromkeys(vakitler + secilen)) if (" da " in f" {m} " or " de " in f" {m} " or
                                                                v["acik"]) else secilen
    dakika = None
    r = re.search(r"(\d+|beş|on|on beş|yirmi|yarım saat)\s*(?:dakika)?\s*önce", m)
    if r:
        dakika = {"beş": 5, "on": 10, "on beş": 15, "yirmi": 20, "yarım saat": 30}.get(r.group(1)) or int(r.group(1))
    vakit_girince = False if re.search(r"\bsadece önce|\byalnızca önce", m) else None
    d = dakika if dakika is not None else v["dakika"]
    adlar = ", ".join(zamanli.VAKIT_SOYLE[x] for x in zamanli.VAKIT_KODU if x in vakitler)
    soz = (f"Tamam. {yer[0]} için {adlar} vakitlerinden {d} dakika önce haber vereceğim"
           + (", vakit girince de söyleyeceğim." if (vakit_girince is not False and v["vakit_girince"]) else "."))
    if "İmsak" not in vakitler:
        soz += " Sabah ezanını da isterseniz: sabah ezanını da hatırlat, deyin."
    if zamanli.ezan_dosyasi() is None:
        soz += " Müzik klasörünüze adında ezan geçen bir ses dosyası koyarsanız vakit girince onu çalarım."
    return Cevap(soz, lambda: zamanli.namaz_ac(ayar, vakitler=vakitler, dakika=dakika, vakit_girince=vakit_girince))



# ---------------------------------------------------------------- "dediğimi tekrarla"
def tekrarla_anla(metin, m):
    """'Dediğimi tekrarla: …', '… diye tekrarla', 'benden sonra tekrarla …', 'şunu söyle: …', '… de'."""
    ham = re.sub(r"^\W*(?:e[sş]+\s?sel[aâ]m\w*)[\s,.!]*", "", metin.strip(), flags=re.I)
    r = (re.match(r"^(?:dediğimi|söylediğimi|benden sonra|şunu)\s+(?:tekrarla\w*|tekrar et|söyle)[\s:,.-]+(.+)$",
                  ham, re.I) or
         re.match(r"^(.+?)[\s,]+(?:diye|deyip)\s+(?:tekrarla\w*|söyle\w*|tekrar et)\W*$", ham, re.I) or
         re.match(r"^(?:tekrarla\w*|tekrar et)[\s:,.-]+(.+)$", ham, re.I))
    if not r and re.search(r"\b(tekrarla\w*|diye söyle)\b", m) is None:
        return None
    if not r:
        r = re.match(r"^(.+?)[\s,]+(?:tekrarla\w*)\b.*$", ham, re.I)
    if not r:
        return None
    soz = re.sub(r"\s+", " ", r.group(1)).strip(" ,.:;-")
    soz = re.sub(r"[\s,]+(?:de|diye)$", "", soz, flags=re.I)
    if not soz or len(soz) > 300:
        return None
    c = Cevap(soz[0].upper() + soz[1:])
    c.metin = "dediğimi tekrarla"
    return c


# ---------------------------------------------------------------- gündelik sohbet (sohbet.py)
EGLENCE_SECIM = {"fıkra": "fıkra anlat", "fıkra olsun": "fıkra anlat", "bilmece": "bilmece sor",
                 "bilmece olsun": "bilmece sor", "bilmece sor": "bilmece sor", "müzik": "müziklerimi çal",
                 "müzik olsun": "müziklerimi çal", "şarkı": "müziklerimi çal", "radyo": "radyo aç",
                 "radyo olsun": "radyo aç", "haberler": "haberleri oku", "haber": "haberleri oku",
                 "evet": "fıkra anlat", "olur": "fıkra anlat", "anlat": "fıkra anlat", "sor": "bilmece sor"}


def sohbet_anla(m, k, ayar):
    import sohbet
    beklenen = SON.get("beklenen")
    konu = beklenen[0] if beklenen and time.time() - beklenen[1] < 90 else None
    if konu == "eglence":
        if m in EGLENCE_SECIM:
            return anla(EGLENCE_SECIM[m], ayar)
        if m in ("hayır", "istemem", "istemiyorum", "yok", "gerek yok", "boş ver"):
            return Cevap("Peki, ben buradayım. Esselam demeniz yeter.")
    sonuc = sohbet.anla(m, konu, ayar.get("ad", ""))
    if not sonuc:
        return None
    soz, yeni = sonuc
    c = Cevap(soz, devam_dinle=bool(yeni))
    c.beklenen = yeni
    return c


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
    cevap = kisayol_anla(m, k, ayar) or pencere_anla(m, k, ayar, y) or yeni_yetenekler(m, k, ayar, hitap)
    if cevap:
        return cevap

    # --- şehir: "şehrim Ankara", "ben Kayseri'deyim", "konumum İzmir"
    r = re.search(r"\b(?:şehrim|şehir olarak|konumum|yaşadığım şehir|memleketim)\s+(\w+)", m) or \
        re.fullmatch(r"(?:ben )?(\w{3,}?)(?:dayım|deyim|tayım|teyim|liyim|lıyım|luyum|lüyüm)", m)
    if r:
        return _sehir_ayarla(r.group(1), ayar, hitap)

    # --- hesap: "yirmi üç çarpı on dört kaç", "iki yüzün yüzde on beşi", "27'nin küp kökü", "12'nin karesi"
    ozel = y.ozel_hesap(k)
    if ozel == "eksi":
        return Cevap("Eksi sayıların karekökü gerçek sayı değildir.")
    if ozel is not None:
        return Cevap(f"Sonuç {'yaklaşık ' if ozel != int(ozel) else ''}{y._ondalik(ozel)}.")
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
                   or any(x in m for x in ("yağmur yağacak", "kar yağacak", "kaç derece", "şemsiye", "kar mı",
                                           "yağmur mu", "yağış", "yağacak mı", "kar yağar", "yağmur yağar"))):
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
    # "geçmişimdeki son videoyu aç" içindeki "geç" sonraki şarkıya geçmek değildir: kelimeye bak
    gecmis_sozu = any(w.startswith("geçmiş") for w in k)
    if (any(w.startswith(("sonraki", "sıradaki")) for w in k) or any(w in ("geç", "geçir", "atla") for w in k)) \
            and any(x in m for x in ("şarkı", "video", "parça")) and not gecmis_sozu:
        return Cevap("", lambda: y.medya("Next"))
    if "önceki" in m and any(x in m for x in ("şarkı", "video", "parça")) and not gecmis_sozu:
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
        # "9 9 nedir", "27nin küp köpüğü nedir": sayılı bir şey Vikipedi'de aranmaz, anlaşılamamış bir hesaptır
        sayilar = [x for x in y.sayilari_oku(konu.split()) if not isinstance(x, str)]
        yalniz_sayi = len(konu.split()) >= 2 and all(y._kelime_sayi(w) is not None for w in konu.split())
        if sayilar and (len(sayilar) >= 2 or yalniz_sayi or re.search(r"\b(kök|kare|küp|çarp|bölü|artı|eksi|üzeri|kere|toplam|"
                                                       r"fark|hesap|sayısı)", konu)):
            return Cevap("Bu hesabı anlayamadım. Mesela: dokuz çarpı dokuz, ya da yirmi yedinin küp kökü "
                         "diyebilirsiniz.", devam_dinle=True)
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
            return _zayif(Cevap("Vikipedi'ye göre: " + bulunan[1]))
        tekil = re.sub(r"(lar|ler)(ı|i|ın|in|a|e)?\b", "", konu).strip()    # "termal diyotlar" -> "termal diyot"
        if tekil and tekil != konu:
            try:
                bulunan = y.vikipedi(tekil)
            except OSError:
                bulunan = None
            if bulunan and bulunan[1]:
                konu_eski, konu = konu, tekil
                if ilgili(*bulunan):
                    return _zayif(Cevap("Vikipedi'ye göre: " + bulunan[1]))
                konu = konu_eski
        adres = "https://www.google.com/search?q=" + urllib.parse.quote(konu)
        c = Cevap(f"Vikipedi'de {konu} hakkında bir şey bulamadım{hitap}. İnternette aratayım mı? Evet ya da hayır "
                  "deyin.", onay=lambda: (tarayici_ac(adres, ayar), Cevap(f"{konu} için arama sonuçlarını açtım."))[1])
        c.arama = True                       # son çare: önce öbür duyuluş ve Bilge denensin
        return c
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
    # "kaldığımız yerden devam" ama "kaldır" değil ("bildirimi kaldır", "beni sabah kaldır")
    k_devam = [w for w in k if not w.startswith("kaldır")]
    devam = icinde(k_devam, DEVAM, 0.8) or any(w.startswith("kaldı") for w in k_devam)
    ara = icinde(k, ARAMA, 0.9)
    izle = icinde(k, IZLE, 0.9)

    cevap = tekrarla_anla(metin, m)
    if cevap:
        return cevap
    cevap = ogretim_anla(m, k, ayar) or baglam_anla(m, k, ayar) or sohbet_anla(m, k, ayar) or \
        ogrenme_anla(m, k, ayar) or \
        rutin_anla(m, k, ayar) or liste_anla(m, k) or dikte_anla(metin, m)
    if cevap:
        return cevap
    cevap = namaz_bildirim_anla(m, k, ayar) or tekrar_anla(m, k, ayar, hitap) or youtube_devam_anla(m, k, ayar)
    if cevap:
        return cevap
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
            # "Payitaht Abdülhamid 140. Bölüm" -> "Payitaht Abdülhamid 141. Bölüm"ü bulup doğrudan aç
            baslik = bulunan[1].removesuffix(" - YouTube")
            r = re.search(r"(\d+)\s*\.?\s*[Bb]ölüm", baslik)
            if r:
                n = int(r.group(1)) + 1
                yeni = baslik[:r.start()].strip(" -|:") + f" {n}. Bölüm"
                return Cevap(f"Son izlediğiniz {r.group(1)}. bölümdü. {n}. bölümü buluyorum.",
                             lambda: _youtube_oynat(yeni, ayar, icermeli=f"{n}. bölüm"))
        if bulunan:
            return _gecmisten_ac(bulunan, ayar)
        if konu:
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)
            return Cevap(f"Geçmişinizde {konu} bulamadım. YouTube'da arıyorum.",
                         lambda: tarayici_ac(adres, ayar))
        return Cevap("Tarayıcı geçmişinizde YouTube videosu bulamadım.")

    # --- YouTube: kaldığımız yerden devam
    if devam and (youtube or "izle" in m or "video" in m or len(k) >= 2):
        konu = konu_cikar(k, ["video", "videosu", "videoyu", "videoda", "videodan", "izlediğimiz", "izlediğim",
                              "bölüm", "dizi", "kaldım", "kaldık", "kaldı"])
        bulunan = youtube_gecmisi(konu) or youtube_gecmisi(konu, gevsek=True)
        if bulunan:
            return _gecmisten_ac(bulunan, ayar, "Kaldığınız yerden açıyorum.")
        if konu:
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)
            return Cevap(f"Geçmişte {konu} bulamadım. YouTube'da arıyorum.",
                         lambda: tarayici_ac(adres, ayar))

    # --- YouTube'da bir şey arama / izleme
    if youtube:
        konu = konu_cikar(k, ["video", "videosu", "videoyu", "videolar", "diye", "tane", "adlı", "isimli"])
        muzik = muzik_sozu_mu(k)
        oynat = muzik or izle or any(w.startswith(("oynat", "çal", "dinle")) for w in k)
        # Yorum: daha önce izlenen bir şey söylendiyse (ör. "Abdülhamit") aramak yerine geçmişten aç.
        # Şarkı isteğinde geçmişe bakılmaz: hep aynı şarkı çalmasın. Açıkça "ara" denirse YouTube'da arar.
        if konu and not ara and not muzik:
            bulunan = youtube_gecmisi(konu, gevsek=True)
            if bulunan:
                c = _gecmisten_ac(bulunan, ayar)
                c.soz = (f"Geçmişinizden açıyorum: {okunur_baslik(bulunan[1])}. "
                         "Aramamı isterseniz: Esselam, YouTube'da ara deyin.")
                return c
        if konu and (oynat or (ac and not ara)):
            # "YouTube'da Neşet Ertaş çal" -> ilk videoyu doğrudan aç; "bir şarkı çal" -> ilk birkaçından biri
            rastgele = muzik and any(w in ("bir", "birkaç", "rastgele", "herhangi") for w in k)
            return Cevap("", lambda: _youtube_oynat(konu, ayar, rastgele=rastgele))
        if konu and (ara or izle or ac):
            adres = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(konu)

            def arat():
                YT.update(arama=konu, arama_zaman=time.time(), oynanan=[])
                tarayici_ac(adres, ayar)
            return Cevap(f"YouTube'da {konu} arıyorum.", arat)
        return Cevap("YouTube'u açıyorum.", lambda: tarayici_ac("https://www.youtube.com", ayar))

    # --- sık kullanılan siteler: Instagram, WhatsApp Web, e-Devlet...
    for anahtar, (adlar, adres, soylenis) in SITELER.items():
        if icinde(k, adlar, 0.9) and not (ara and anahtar in ("haberler",)):
            soz = soylenis if soylenis.startswith("e-") else soylenis[0].upper() + soylenis[1:]
            return Cevap(f"{soz} açıyorum.", lambda a=adres: tarayici_ac(a, ayar))

    # --- Google'da arama
    if (google and (ara or len(k) > 2)) or (ara and len(k) >= 2):
        konu = konu_cikar(k, ["internette", "internet", "google'da", "googleda", "konuyu", "konusunu", "konuda",
                              "araştır", "araştırır", "araştırsana", "hakkında", "bilgi"])
        if konu:
            adres = "https://www.google.com/search?q=" + urllib.parse.quote(konu)
            return Cevap(f"{konu} için arama yapıyorum.", lambda: tarayici_ac(adres, ayar))
    if google and ac:
        return Cevap("Google'ı açıyorum.", lambda: tarayici_ac("https://www.google.com", ayar))

    # --- ses
    if any(w in ("ses", "sesi", "sesini", "sesler", "sesleri", "seslerini", "sesin") for w in k):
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
    if any(x in m for x in ("başka neler yapabilirsin", "başka ne yapabilirsin", "daha neler yapabilirsin",
                            "başka neler var")):
        return Cevap("Pencereleri ve sekmeleri yönetirim, söylediğinizi yazar, seçtiğiniz yazıyı okurum. Alışveriş "
                     "listesi tutar, kelime anlamı, kıble ve gün hesabı söylerim. Her gün ilacınızı, namaz vakitlerini "
                     "hatırlatırım. Bana kendi komutlarınızı öğretebilirsiniz. Ayrıntılar Ayarlar ve Hakkında'da.")
    if "neler yapabilirsin" in m or "ne yapabilirsin" in m or "yardım" in m:
        return Cevap("Uygulama ve site açarım; hava, namaz vakti, döviz ve haberleri söylerim; hatırlatma kurarım, "
                     "sohbet ederim. Mesela: Esselam, öğle ezanı ne zaman? Devamı için: başka neler yapabilirsin, deyin.",
                     devam_dinle=True)

    # --- yalnızca bir uygulama adı ya da "Minecraft oynayalım / oyun oynamak istiyorum"
    kalan = [w for w in k if w not in DOLGU and not w.startswith(("oyna", "istiyo", "açalım", "lazım"))]
    if 0 < len(kalan) <= 3 and not kapatma_sozu(k):
        # "Minecraft art" gibi: son kelime yanlış duyulmuş "aç" olabilir
        ac_gibi = len(kalan) > 1 and kalan[-1] in ("art", "at", "aş", "ac", "aç", "açı", "ağaç", "haç", "taç",
                                                    "araç", "acı", "as", "az", "ah", "ak")
        u = uygulama_bul(" ".join(kalan), 0.9) or (ac_gibi and uygulama_bul(" ".join(kalan[:-1]), 0.9))
        if u:
            isim = u.get_display_name()
            return Cevap(f"{isim} açılıyor.", lambda: u.launch([], None))

    # --- akıllı mod (yerel yapay zekâ varsa)
    cevap = akilli_cevap(metin, ad)
    if cevap:
        return Cevap(cevap)
    if SON["bilmece"] and time.time() - SON["bilmece"][1] < 300 and len(k) <= 3:
        return Cevap("Bilemediniz. Bir daha tahmin edin ya da: cevabı ne, deyin.", devam_dinle=True)
    import sohbet
    if len(k) >= 2 and re.search(r"\b(m[ıiuü]s[ıiuü]n|m[ıiuü]|ne|neler|nedir|kaç\w*|kim\w*|nasıl|nerede|hangi\w*|"
                                 r"niye|neden|söyle\w*|anlat\w*|bilgi|puan durumu|maç\w*|skor\w*|lig\w*|"
                                 r"sonuç\w*|fiyatı|tarifi|kaç oldu)\b", m):
        konu = re.sub(r"\b(bana|söyler misin|söyle|anlatır mısın|anlat|bilgi verir misin|esselam|lütfen)\b", " ", m)
        konu = re.sub(r"\s+", " ", konu).strip()
        adres = "https://www.google.com/search?q=" + urllib.parse.quote(konu)
        c = Cevap(f"Bunu kendim bilmiyorum{hitap}. İnternette aratayım mı? Evet ya da hayır deyin.",
                  onay=lambda: (tarayici_ac(adres, ayar), Cevap(f"{konu} için arama sonuçlarını açtım."))[1])
        c.arama = True                   # son çare: önce benzer komut ve Bilge denensin
        return c
    return Cevap(random.choice(sohbet.ANLAMADIM), devam_dinle=True)


def _zayif(cevap):
    """Genel bir cevap (Vikipedi özeti): öbür duyuluş daha belirli bir şey anladıysa o yeğlenir."""
    cevap.zayif = True
    return cevap


def anlasildi(cevap):
    """Cevap gerçekten bir şey anlamış mı (yoksa 'anlayamadım / bulamadım' mı)?"""
    soz = cevap.soz or ""
    if soz.startswith(("Bunu henüz anlayamadım", "Bunu henüz bilmiyorum", "Anlayamadım, kusura", "Sizi duyamadım",
                       "Bu hesabı anlayamadım")) \
            or "adında bir uygulama bulamadım" in soz \
            or "penceresi bulamadım" in soz or "hakkında bir bilgi bulamadım" in soz:
        return False
    return True


_KALIPLAR = (0.0, [])
RISKLI = ("kapat", "sil", "iptal", "temizle", "çık", "kapan", "boşalt", "yeniden başlat")


def _kalip_listesi():
    """Yakın komut aramak için bilinen komut cümleleri (60 sn önbellek)."""
    global _KALIPLAR
    if time.time() - _KALIPLAR[0] > 60:
        liste = sorted({k for k in komut_kaliplari() if len(k) >= 6 and k != "[unk]" and " " in k})
        _KALIPLAR = (time.time(), liste)
    return _KALIPLAR[1]


def yakin_komut(metin, atla=()):
    """Anlaşılamayan cümleye en çok benzeyen bilinen komut ve benzerlik oranı.
    Öğrenilmiş söyleyişler ve kullanıcının kendi komutları da aday olur; reddedilenler atlanır."""
    import ogrenme
    m = sadelestir(metin)
    if len(m) < 5 or len(m.split()) > 6:
        return None, 0.0
    ogrenilen = ogrenme.ogrenilenler()
    adaylar = _kalip_listesi() + list(ogrenilen) + list(ogrenme.rutinler())
    for bulunan in difflib.get_close_matches(m, adaylar, n=4, cutoff=0.72):
        komut = ogrenilen.get(bulunan, bulunan)
        if bulunan == m or komut == m or (m, komut) in atla:
            continue
        return komut, difflib.SequenceMatcher(None, m, bulunan).ratio()
    return None, 0.0


def _ogrenilmis(aday):
    """Bu söyleyiş daha önce öğrenildiyse karşılığı olan komut."""
    import ogrenme
    return ogrenme.ogrenilenler().get(sadelestir(aday))


def anla_en_iyi(adaylar, ayar):
    """Aynı cümlenin iki ayrı duyuluşundan (Whisper ve hafif model) anlaşılanı seçer.

    1) Kullanıcının daha önce "evet" dediği bir söyleyişse öğrenilen komutu yapar.
    2) Hafif modelin duyduğu bilinen bir komut kalıbıyla birebir aynıysa ona öncelik verilir
       ("masaüstünü getir" gibi kısa komutlarda o daha isabetlidir); yoksa Whisper'ınki önce denenir.
    3) İkisi de anlaşılamazsa en yakın bilinen komuta bakılır: çok yakınsa yapılır, biraz yakınsa
       "Şunu mu dediniz?" diye sorulur; "evet" denirse öğrenilir, "hayır" denirse bir daha önerilmez.
    """
    import ogrenme
    adaylar = [a for a in adaylar if a and a.strip()]
    if not adaylar:
        return Cevap("Sizi duyamadım, tekrar söyler misiniz?", devam_dinle=True)
    for aday in adaylar:
        komut = _ogrenilmis(aday)
        if komut:
            cevap = anla_coklu(komut, ayar)
            if anlasildi(cevap):
                cevap.metin = komut
                cevap.ogrenilen = sadelestir(aday)
                return cevap
    if len(adaylar) > 1 and sadelestir(adaylar[1]) in set(komut_kaliplari()):
        adaylar = [adaylar[1], adaylar[0]]
    ilk = None
    zayif = None
    for aday in adaylar:
        cevap = anla_coklu(aday, ayar)
        if anlasildi(cevap) and getattr(cevap, "zayif", False):
            # Vikipedi özeti gibi genel bir cevap: öbür duyuluş bir hesap/komut olarak anlaşılıyorsa o doğrudur
            # ("27nin küp köpüğü nedir" değil "27nin küp kökü nedir")
            cevap.metin = cevap.metin or aday
            zayif = zayif or cevap
            continue
        if anlasildi(cevap) and not getattr(cevap, "arama", False):
            cevap.metin = cevap.metin or aday
            return cevap
        if getattr(cevap, "arama", False):
            cevap.metin = cevap.metin or aday
            ilk = cevap                      # internette aratma önerisi en son çare
        else:
            ilk = ilk or cevap
    if zayif:
        return zayif
    reddedilen = ogrenme.reddedilenler()
    for aday in adaylar:
        kalip, oran = yakin_komut(aday, reddedilen)
        if not kalip:
            continue
        cevap = anla_coklu(kalip, ayar)
        if not anlasildi(cevap):
            continue
        cevap.metin = kalip
        if cevap.onay or (oran >= 0.88 and not any(r in kalip for r in RISKLI)):
            return cevap
        duyulanlar = list(adaylar)

        def evet(c=cevap, k=kalip, d=duyulanlar):
            for x in d:
                ogrenme.ogren(x, k)
            return c

        def hayir(k=kalip, d=duyulanlar):
            for x in d:
                ogrenme.reddet(x, k)
        soru = Cevap(f"“{kalip}” mi dediniz? Evet ya da hayır deyin.", onay=evet)
        soru.red = hayir
        soru.metin = kalip
        return soru
    bilge_soru, danisildi = _bilgeye_sor(adaylar, ayar, reddedilen)
    if bilge_soru:
        return bilge_soru
    if danisildi and ilk is not None and not getattr(ilk, "arama", False) and \
            (ilk.soz or "").startswith(("Bunu henüz", "Anlayamadım")):
        # Bilge'ye danışıldığı duyulsun: kullanıcı Bilge'nin çalışıp çalışmadığını bilsin
        ilk.soz = random.choice(("Bilge'ye de danıştım ama ne demek istediğinizi çıkaramadık. "
                                 "Başka türlü söyler misiniz?",
                                 "Bilge'yle birlikte düşündük, anlayamadık. Bir daha, başka türlü söyler misiniz?"))
        ilk.devam_dinle = True
    return ilk


BILGE_BILDIR = None       # esselam.py doldurur: Bilge'ye danışılırken camda yazı göstermek için


def _gunluk(satir):
    try:
        import esselam
        esselam.gunluk(satir)
    except Exception:
        pass


BILGE_ESIK = 0.72          # anlamca benzerlik bu kadar yüksekse "şunu mu demek istediniz?" diye sorulur
                          # (Bilge-embedding-1B ile ölçüldü: doğru eşleşmeler 0,68–0,94; alakasızlar çoğunlukla <0,71)


# Bilge için örnek cümleler: insanların doğal söyleyişi -> Esselam'ın bildiği komut. Bilge bunlara benzetince
# karşılığındaki komut önerilir (yalnızca kelime benzerliğine kapılmasın diye).
BILGE_ORNEKLERI = {
    "ekranı aydınlat": "parlaklığı artır", "ekran çok karanlık": "parlaklığı artır",
    "ekranı daha parlak yap": "parlaklığı artır", "ekran göremiyorum çok karanlık": "parlaklığı artır",
    "ekranı karart": "parlaklığı azalt", "ekran gözümü alıyor": "parlaklığı azalt", "ekran çok parlak": "parlaklığı azalt",
    "ortalık çok sessiz": "müziklerimi çal", "biraz müzik olsun": "müziklerimi çal",
    "şarkı dinlemek istiyorum": "müziklerimi çal",
    "kafam şişti": "sesi kıs", "çok gürültü var": "sesi kıs", "ses çok yüksek": "sesi kıs",
    "hiçbir şey duyamıyorum": "sesi aç", "ses çok az": "sesi aç", "sesi duyulmuyor": "sesi aç",
    "dışarısı soğuk mu": "hava nasıl", "yağmur var mı": "hava nasıl", "şemsiye alayım mı": "hava nasıl",
    "üşür müyüm": "hava nasıl", "dışarıda hava nasıl": "hava nasıl",
    "internette bir şey arayacağım": "google aç", "bir şey aramam lazım": "google aç",
    "film izlemek istiyorum": "youtube aç", "video izleyelim": "youtube aç",
    "e-postalarıma bak": "gmail aç", "mektuplarıma bak": "gmail aç",
    "devlet işlerimi halledeceğim": "e-devlet aç",
    "namaz kılacağım": "namaz vakitleri", "vakit girdi mi": "namaz vakitleri",
    "kıbleye dönmek istiyorum": "kıble ne tarafta", "kıble ne yöne": "kıble ne tarafta",
    "yazıları okuyamıyorum": "yazı boyutunu büyüt", "harfler çok ufak": "yazı boyutunu büyüt",
    "oyun oynamak istiyorum": "oyunlara gir",
    "biraz gülelim": "fıkra anlat", "beni güldür": "fıkra anlat",
    "bana bir şey sor": "bilmece sor",
    "dünyada neler oluyor": "haberleri oku", "ne haberler var": "haberleri oku",
    "dolar ne oldu": "dolar kaç lira", "döviz ne durumda": "dolar kaç lira", "altın ne oldu": "altın ne kadar",
    "bugün programım ne": "bugün ne işim var", "bugün ne yapacağım": "bugün ne işim var",
    "internet gitti mi": "internet var mı", "internet çekmiyor": "internet var mı",
    "bilgisayar ısındı mı": "bilgisayarın sıcaklığı kaç", "fan çok çalışıyor": "bilgisayarın sıcaklığı kaç",
    "yer kaldı mı": "diskte ne kadar yer var", "disk doldu mu": "diskte ne kadar yer var",
    "uykum geldi yatacağım": "iyi geceler",
}


def bilge_kalip_listesi():
    """Bilge'ye tanıtılacak komutlar: aynı komutun söyleyiş çeşitleri ayıklanır (tanıtma süresi kısalsın)."""
    try:
        uygulamalar = {kucult(a) for a in uygulama_adlari()}
    except Exception:
        uygulamalar = set()
    secilen = []
    for k in _kalip_listesi():
        if re.search(r"\b(dakika|saat) (içinde|sonra)\b", k) and k != "bilgisayarı on dakika sonra kapat":
            continue
        uyg = next((a for a in uygulamalar if k.startswith(a)), None)
        if uyg and k not in (f"{uyg} aç", f"{uyg} kapat"):
            continue
        secilen.append(k)
    return secilen + [o for o in BILGE_ORNEKLERI if o not in secilen]


def _bilgeye_sor(adaylar, ayar, reddedilen):
    """Esselam kendi kurallarıyla anlayamadığında (zorlanınca) Bilge'den anlamca en yakın komutu ister.
    Bilge kurulu ve ayarlardan açık değilse hiçbir şey yapmaz. Her zaman "şunu mu dediniz?" diye sorar.
    Dönüş: (soru ya da None, Bilge'ye gerçekten danışıldı mı)"""
    danisildi = False
    try:
        import bilge
        if not bilge.acik(ayar):
            return None, False
        kaliplar = bilge_kalip_listesi()
        if not bilge.komutlar_hazir_mi(kaliplar):
            bilge.arka_planda_hazirla(kaliplar)      # ilk sefer: arka planda hazırlansın, bu sefer bekletme
            return None, False
        import ogrenme
        for aday in adaylar:
            m = sadelestir(aday)
            if len(m.split()) < 2 or m in TEKRAR_YAP or m in NE_DEDIN:
                continue                     # tek kelime ("evet", "hayır") Bilge'ye gitmesin
            if BILGE_BILDIR:
                BILGE_BILDIR()
            yakinlar = bilge.en_yakin(m, kaliplar)
            danisildi = True
            _gunluk(f"Bilge'ye danışıldı: {m!r} → " + ", ".join(f"{k} ({b:.2f})" for k, b in yakinlar))
            for kalip, benzerlik in yakinlar:
                kalip = BILGE_ORNEKLERI.get(kalip, kalip)      # örnek cümle ise karşılığı olan komut
                if benzerlik < BILGE_ESIK or (m, kalip) in reddedilen:
                    continue
                cevap = anla_coklu(kalip, ayar)
                if not anlasildi(cevap):
                    continue
                cevap.metin = kalip
                if cevap.onay:
                    return cevap, True
                duyulanlar = list(adaylar)

                def evet(c=cevap, k=kalip, d=duyulanlar):
                    for x in d:
                        ogrenme.ogren(x, k)
                    return c

                def hayir(k=kalip, d=duyulanlar):
                    for x in d:
                        ogrenme.reddet(x, k)
                soru = Cevap(f"“{kalip}” mi demek istediniz? Evet ya da hayır deyin.", onay=evet)
                soru.red = hayir
                soru.metin = kalip
                return soru, True
    except Exception as hata:
        print("Bilge'ye sorulamadı:", hata)
        _gunluk(f"Bilge'ye sorulamadı: {hata!r}")
    return None, danisildi


BAGLAC = r"\b(?:ve sonra|ondan sonra|sonra da|daha sonra|sonra|ardından|ayrıca|ve)\b"


def anla_coklu(metin, ayar):
    """'google gir sonra youtube gir' gibi art arda komutları sırayla yapar.

    Bölünen parçaların hepsi anlaşılırsa sırayla yapılır; anlaşılmazsa cümle bütün olarak yorumlanır
    (ör. 'Tom ve Jerry'yi YouTube'da aç' bölünmemeli).
    """
    m = sadelestir(metin)
    parcalar = [p.strip() for p in re.split(BAGLAC, m) if p.strip()]
    ogretim = (SON.get("ogretim") and time.time() - SON["ogretim"].get("zaman", 0) < 120) or \
        re.search(r"\b(dediğimde|dediğim zaman|deyince|dersem|diyince|öğren\w*)\b", m)
    if len(parcalar) < 2 or ogretim or re.search(r"\b(dakika|saat|gün|hafta|yarın|yarından|öğleden)\w* sonra", m):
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
    return Cevap(soz, hepsini_yap if ESZAMANLI else lambda: threading.Thread(target=hepsini_yap, daemon=True).start(),
                 gizlen=any(c.gizlen for c in cevaplar))
