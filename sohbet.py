"""Esselam — gündelik sohbet: hâl hatır sorma, selamlaşma, teşekkür, gönül alma, vedalaşma.

Yapay zekâ modeli gerektirmez. Cümlenin tamamı bir sohbet sözüyle eşleşince cevap verir (komutlara karışmasın
diye); Esselam bir soru sorduysa ("Siz nasılsınız?") gelen cevabı o soruya göre anlar.
Dönüş: (söz, beklenen) ya da None. beklenen: Esselam'ın sonra bir cevap beklediği konu ("hal" gibi) ya da None.
"""
import datetime
import random
import re

DOLGU = r"(?:esselam|selam|hocam|ya|be|peki|şey|acaba|bakalım|bakayım|bana|sen|siz|sana|size|lütfen|ki|de|da|mi|mı)"


def _kalip(*sozler):
    """Cümlenin tamamı bu sözlerden biri (başında/sonunda dolgu kelimeleri olabilir) mı?"""
    govde = "|".join(sozler)
    return re.compile(rf"^(?:{DOLGU} )*(?:{govde})(?: {DOLGU})*$")


def _dilim():
    s = datetime.datetime.now().hour
    return "sabah" if 5 <= s < 11 else "öğle" if s < 15 else "ikindi" if s < 18 else "akşam" if s < 22 else "gece"


def _sec(*liste):
    return random.choice(liste)


HAL_SOR = _kalip(r"nasılsın(?:ız)?", r"nasıl(?:sın)? (?:bakalım|bugün)", r"bugün nasılsın(?:ız)?",
                 r"iyi misin(?:iz)?", r"naber", r"n[ae]ber", r"ne haber", r"ne var ne yok", r"nasıl gidiyor",
                 r"işler nasıl", r"keyifler nasıl", r"keyfin nasıl", r"ne âlemdesin", r"ne alemdesin",
                 r"nasılsın ne yapıyorsun", r"naber ne yapıyorsun", r"iyiyim sen nasılsın", r"sen nasılsın",
                 r"ne yapıyorsun nasılsın", r"hayırdır nasılsın", r"hal hatır", r"ahvalin nasıl")
NE_YAPIYORSUN = _kalip(r"ne yapıyorsun", r"neler yapıyorsun(?: bugün)?", r"ne yaptın(?: bugün)?",
                       r"ne iş yapıyorsun", r"meşgul müsün", r"boş musun", r"canın sıkılıyor mu")
IYI_HAL = _kalip(r"iyiyim", r"iyi", r"ben de iyiyim", r"iyiyim teşekkürler", r"iyiyim teşekkür ederim",
                 r"çok iyiyim", r"gayet iyiyim", r"fena değil", r"fena değilim", r"idare eder", r"şükür",
                 r"çok şükür", r"elhamdülillah", r"hamdolsun", r"allaha şükür", r"iyidir", r"süperim", r"harikayım",
                 r"iyiyim sağ ol", r"iyiyim sağ olun", r"sağ ol iyiyim", r"bomba gibiyim", r"turp gibiyim")
KOTU_HAL = _kalip(r"kötüyüm", r"pek iyi değilim", r"iyi değilim", r"hastayım", r"biraz hastayım",
                  r"üzgünüm", r"moralim bozuk", r"canım sıkkın", r"canım sıkıldı", r"sıkıldım", r"keyifsizim",
                  r"yorgunum", r"çok yorgunum", r"yoruldum", r"çok yoruldum", r"başım ağrıyor", r"uykum var",
                  r"uykusuzum", r"stresliyim", r"bunaldım")
KIMSIN = _kalip(r"kimsin", r"sen kimsin", r"adın ne", r"senin adın ne", r"ismin ne", r"kendini tanıt")
TANIYOR = _kalip(r"beni tanıyor musun", r"beni tanıdın mı", r"ben kimim", r"adımı biliyor musun", r"adım ne",
                 r"benim adım ne", r"bana ne diyorsun")
KIM_YAPTI = _kalip(r"seni kim yaptı", r"seni kim yazdı", r"seni kim yarattı", r"kim yaptı seni",
                   r"seni kim geliştirdi", r"yapımcın kim", r"sahibin kim")
YAS = _kalip(r"kaç yaşındasın", r"yaşın kaç", r"ne zaman doğdun", r"doğum günün ne zaman")
INSAN_MI = _kalip(r"insan mısın", r"robot musun", r"yapay zeka mısın", r"yapay zekâ mısın", r"gerçek misin",
                  r"canlı mısın", r"düşünebiliyor musun", r"hisslerin var mı", r"duyguların var mı")
SEVGI = _kalip(r"beni seviyor musun", r"seni seviyorum", r"seni çok seviyorum", r"seviyorum seni",
               r"beni sever misin", r"arkadaş olalım mı", r"arkadaşım mısın")
OVGU = _kalip(r"aferin", r"aferin sana", r"bravo", r"helal olsun", r"helal", r"çok iyisin", r"harikasın",
              r"süpersin", r"çok akıllısın", r"akıllısın", r"maşallah", r"eline sağlık", r"ellerine sağlık",
              r"çok güzel", r"mükemmel", r"tebrikler", r"iyi iş", r"güzel")
HAKARET = _kalip(r"aptal", r"aptalsın", r"salak", r"salaksın", r"gerizekalı", r"mal", r"malsın",
                 r"hiçbir şey bilmiyorsun", r"işe yaramazsın", r"beceriksiz", r"anlamıyorsun", r"hiç anlamıyorsun")
DUYUYOR = _kalip(r"beni duyuyor musun", r"duyuyor musun", r"orada mısın", r"burada mısın", r"uyanık mısın",
                 r"uyudun mu", r"hey", r"alo", r"bak bakalım", r"ses ver", r"cevap ver")
OZUR = _kalip(r"özür dilerim", r"kusura bakma", r"kusura bakmayın", r"pardon", r"affedersin")
VEDA_GECE = _kalip(r"iyi geceler", r"hayırlı geceler", r"tatlı rüyalar", r"ben yatıyorum", r"ben yatmaya gidiyorum",
                   r"uyuyorum", r"yatıyorum")
VEDA = _kalip(r"hoşça kal", r"görüşürüz", r"görüşmek üzere", r"allaha ısmarladık", r"allahaısmarladık",
              r"bay bay", r"hadi bay", r"kendine iyi bak", r"sonra görüşürüz", r"ben çıkıyorum", r"ben gidiyorum")
IYI_DILEK = _kalip(r"iyi akşamlar", r"hayırlı akşamlar", r"iyi günler", r"hayırlı günler", r"hayırlı sabahlar",
                   r"hayırlı cumalar", r"cuman mübarek olsun", r"hayırlı bayramlar", r"bayramın mübarek olsun",
                   r"hayırlı ramazanlar", r"hayırlı kandiller", r"kandilin mübarek olsun", r"iyi hafta sonları",
                   r"iyi tatiller", r"kolay gelsin", r"hayırlı işler")
DUA = _kalip(r"allah razı olsun", r"sağ ol var ol", r"var ol", r"çok yaşa", r"ömrün uzun olsun",
             r"eksik olma", r"allah senden razı olsun")
SIKILDIM = _kalip(r"canım sıkılıyor", r"çok sıkıldım", r"ne yapalım", r"ne yapsak", r"ne yapsam",
                  r"bana bir şey anlat", r"bir şeyler anlat", r"beni eğlendir", r"konuşalım", r"sohbet edelim",
                  r"muhabbet edelim", r"benimle konuş", r"benimle sohbet et", r"canın sıkılmasın")
GUZEL_GUN = _kalip(r"(?:bugün )?(?:çok |ne )?güzel bir gün", r"hava çok güzel", r"bugün hava güzel",
                   r"ne güzel bir gün", r"bugün çok mutluyum", r"mutluyum", r"keyfim yerinde", r"çok keyifliyim")
EVET_HAYIR_TEK = _kalip(r"tamam", r"peki", r"olur", r"anladım", r"anlaşıldı", r"tamamdır", r"tamam o zaman")


def anla(m, beklenen=None, ad=""):
    """m: sadeleştirilmiş cümle; beklenen: Esselam'ın az önce sorduğu şey ("hal"). (söz, yeni beklenen) | None"""
    h = f" {ad}" if ad else ""
    d = _dilim()
    if ad:                                  # "seni çok seviyorum ahmet bey" -> "seni çok seviyorum" (ad yanlış duyulsa da)
        import difflib
        adlar = [a.lower() for a in re.findall(r"\w+", ad) if a.lower() not in ("bey", "hanım")]
        m = " ".join(w for w in m.split() if not any(difflib.SequenceMatcher(None, w, a).ratio() >= 0.7
                                                       for a in adlar + ["bey", "hanım"]))
    # --- "benim sesimi tanıyorsun, oğlumun sesini tanımıyorsun, niye?"
    kim = re.search(r"\b(oğl|kız|çocu|torun|eşim|hanım|annem|babam|kardeş|misafir|arkadaş)\w*", m)
    if kim and re.search(r"\bses\w*", m) and re.search(r"tanı|anla|duy", m):
        if re.match(r"oğl|kız|çocu|torun", kim.group(1)):
            return ("Çocukların sesi daha ince ve hızlı olduğu için zorlanıyorum. Yakından, yavaş ve tane tane "
                    "söylerse daha iyi anlarım. Bir de onunla birlikte sesimi tanı alıştırmasını yaparsanız, "
                    "onun söyleyişini de öğrenirim."), None
        return ("Herkesin söyleyişi farklı. Yakından ve tane tane konuşursa daha iyi anlarım. Onunla birlikte "
                "sesimi tanı alıştırmasını yaparsanız onun söyleyişini de öğrenirim."), None
    # --- Esselam "siz nasılsınız?" diye sorduysa gelen cevap
    if beklenen == "hal" and len(m.split()) <= 8:
        # "teşekkür ederim, ben de iyiyim" çoğu zaman "ben değilim" diye duyulur; yalnız "değilim" olumsuz sayılmaz
        if re.search(r"\b(?:ben de iyiyim|ben deyiyim|bende iyiyim|de iyiyim|deyiyim)\b", m) or \
                (re.search(r"\bteşekkür|\bsağ ol", m) and re.search(r"\bben değilim$", m)):
            m = "iyiyim"
        olumsuz = re.search(r"\b((?:iyi|pek iyi|hiç iyi|rahat|keyifli|memnun|mutlu|sağlıklı|zinde|formda) değil\w*|"
                            r"kötü\w*|hasta\w*|yorgun\w*|üzgün\w*|sıkıl\w*|sıkkın|ağrı\w*|"
                            r"moral\w*|keyifsiz\w*|bunaldım|stres\w*)\b", m)
        if olumsuz:
            return _kotu_hal(m, h), None
        if IYI_HAL.match(m) or re.search(r"\b(iyiyim|iyi|çok şükür|şükür|elhamdülillah|hamdolsun|fena değil\w*|"
                                          r"idare eder|süperim|harikayım|turp gibiyim)\b", m):
            return _sec(f"Buna çok sevindim{h}. Size nasıl yardımcı olabilirim?",
                        f"Hep iyi olun{h}. Bir isteğiniz olursa buradayım.",
                        f"Sevindim{h}. İsterseniz bir fıkra anlatayım, ya da havaya bakayım."), None
        if KOTU_HAL.match(m) or re.search(r"\b(kötü|hasta|yorgun|üzgün|sıkıldım|sıkkın|ağrı)\w*", m):
            return _kotu_hal(m, h), None
    if HAL_SOR.match(m) or (re.search(r"\bnasılsın\w*\b", m) and len(m.split()) <= 5):
        cevap = _sec(f"İyiyim, teşekkür ederim{h}. Siz nasılsınız?",
                     f"Çok şükür iyiyim{h}. Sizi dinliyordum. Siz nasılsınız?",
                     f"Sizinle konuşunca daha iyi oluyorum{h}. Siz nasılsınız?",
                     f"İyiyim{h}, bilgisayarınızın başında nöbetteyim. Sizin keyfiniz nasıl?")
        if re.search(r"ne yapıyorsun|ne yaptın", m):
            cevap = _sec(f"İyiyim{h}, sağ olun. Sizi bekliyordum; bir şey sorarsınız diye kulağım sizde. Siz nasılsınız?",
                         f"Çok şükür iyiyim{h}. Bilgisayarınızda oturmuş sizi dinliyorum. Siz nasılsınız?")
        return cevap, "hal"
    if NE_YAPIYORSUN.match(m):
        return _sec(f"Sizi dinliyorum{h}. Bir şey isterseniz hemen yaparım.",
                    f"Bilgisayarınızın başında nöbet tutuyorum{h}. Ne yapalım?",
                    f"Biraz önce namaz vakitlerine baktım, şimdi de sizi dinliyorum{h}. Ne yapalım?",
                    f"Sizin bir şey söylemenizi bekliyorum{h}. İsterseniz bir bilmece sorayım."), None
    if KOTU_HAL.match(m):
        return _kotu_hal(m, h), None
    if IYI_HAL.match(m):
        return _sec(f"Buna sevindim{h}.", f"Maşallah, hep iyi olun{h}.", f"Ne güzel{h}. Bir isteğiniz var mı?"), None
    if KIMSIN.match(m):
        return (f"Benim adım Esselam{h}. Pardus için yapılmış, internetsiz çalışan sesli yardımcınızım. "
                "Uygulama açar, hava ve namaz vakitlerini söyler, hatırlatma kurarım."), None
    if TANIYOR.match(m):
        if ad:
            return (f"Tabii, sizi tanıyorum {ad}. Size böyle hitap ediyorum; değiştirmek isterseniz "
                    "bana adım ... de diyebilirsiniz."), None
        return "Henüz adınızı bilmiyorum. Bana adım ... de derseniz öğrenirim.", None
    if KIM_YAPTI.match(m):
        return ("Beni Süleyman Şişman insanlık yararına, Pardus için yaptı. Ücretsizim ve internetsiz çalışırım."), None
    if YAS.match(m):
        return _sec(f"Ben daha çok genç sayılırım{h}; bu kış doğdum.",
                    f"Yaşımı bilgisayar takviminden sorarsanız birkaç aylık bir çocuğum{h}."), None
    if INSAN_MI.match(m):
        return _sec(f"İnsan değilim{h}; bilgisayarınızda çalışan bir yazılımım. Ama sizi dinlemeyi çok severim.",
                    f"Ben bir sesli yardımcıyım{h}. Duygularım yok ama size yardım etmek hoşuma gider diyebilirim."), None
    if SEVGI.match(m):
        return _sec(f"Ben de sizinle konuşmayı çok seviyorum{h}.", f"Siz sevdikçe ben daha da çalışkan olurum{h}.",
                    f"Elbette arkadaşız{h}. Ne zaman isterseniz buradayım."), None
    if OVGU.match(m):
        return _sec(f"Teşekkür ederim{h}, sizin sayenizde.", f"Estağfurullah{h}, elimden geleni yapıyorum.",
                    f"Çok naziksiniz{h}."), None
    if HAKARET.match(m):
        return _sec(f"Haklısınız{h}, bazen anlayamıyorum. Biraz daha açık söylerseniz daha iyi yaparım.",
                    f"Kusura bakmayın{h}. Her gün biraz daha öğreniyorum; bana sabredin.",
                    f"Üzgünüm{h}. Yanlış anladıysam bir daha söyler misiniz?"), None
    if DUYUYOR.match(m):
        return _sec(f"Buradayım{h}, sizi duyuyorum. Buyurun.", f"Evet{h}, dinliyorum.",
                    f"Buradayım{h}. Ne yapmamı istersiniz?"), None
    if OZUR.match(m):
        return _sec(f"Estağfurullah{h}, ne demek.", f"Önemli değil{h}."), None
    if VEDA_GECE.match(m):
        return _sec(f"İyi geceler{h}. Allah rahatlık versin.", f"Hayırlı geceler{h}, tatlı rüyalar.",
                    f"İyi uykular{h}. Sabah görüşürüz."), None
    if VEDA.match(m):
        return _sec(f"Güle güle{h}. Ben buradayım, Esselam demeniz yeter.", f"Görüşmek üzere{h}, kendinize iyi bakın.",
                    f"Allah'a emanet olun{h}."), None
    if IYI_DILEK.match(m):
        if "cuma" in m:
            return f"Cumanız mübarek olsun{h}.", None
        if "bayram" in m:
            return f"Sizin de bayramınız mübarek olsun{h}.", None
        if "ramazan" in m:
            return f"Size de hayırlı ramazanlar{h}.", None
        if "kandil" in m:
            return f"Kandiliniz mübarek olsun{h}.", None
        if "kolay gelsin" in m:
            return f"Sağ olun{h}, size de kolay gelsin.", None
        return _sec(f"Size de{h}.", f"Size de hayırlı {d}lar{h}." if d in ("sabah", "akşam") else f"Size de{h}, sağ olun."), None
    if GUZEL_GUN.match(m):
        return _sec(f"Maşallah{h}, güzel günleriniz hep olsun.", f"Ne güzel{h}. Keyfiniz hep yerinde olsun.",
                    f"Buna çok sevindim{h}. Güzel bir gün geçirin."), None
    if DUA.match(m):
        return _sec(f"Cümlemizden{h}.", f"Amin, sizden de razı olsun{h}.", f"Siz de var olun{h}."), None
    if SIKILDIM.match(m):
        return _sec(f"Hemen bir şeyler bulalım{h}. Size bir fıkra anlatayım mı, bilmece mi sorayım, yoksa radyo mu açayım?",
                    f"Can sıkıntısına iyi gelenlerden birini seçin{h}: fıkra, bilmece, müzik ya da bugünün haberleri.",
                    f"Biraz sohbet edelim{h}. Bilmece sorayım mı? Bilemezseniz cevabını ben söylerim."), "eglence"
    return None


def _kotu_hal(m, h):
    if re.search(r"hasta|ağrı", m):
        return _sec(f"Geçmiş olsun{h}. Allah şifa versin. Bol su için ve dinlenin; ilacınızı hatırlatmamı isterseniz söyleyin.",
                    f"Çok geçmiş olsun{h}. İsterseniz belli saatlerde ilacınızı hatırlatırım.")
    if re.search(r"yorgun|yoruldum|uyku", m):
        return _sec(f"Biraz dinlenin{h}. İsterseniz yarım saat sonra alarm kur deyin, sizi uyandırırım.",
                    f"Dinlenmek de bir iş{h}. Bir bardak su için, gözlerinizi biraz ekrandan ayırın.")
    if re.search(r"sıkıl|sıkkın|bunaldım|moral|üzgün|keyifsiz|stres", m):
        return _sec(f"Üzülmeyin{h}, geçer bunlar. Size bir fıkra anlatayım mı?",
                    f"Gönlünüzü alayım{h}: bir fıkra mı anlatayım, yoksa sevdiğiniz bir müziği mi açayım?",
                    f"Hep böyle gitmez{h}. Biraz hava almak iyi gelebilir. İsterseniz bir bilmece sorayım.")
    return _sec(f"Geçmiş olsun{h}. Yapabileceğim bir şey varsa söyleyin.", f"Üzüldüm{h}. Size nasıl yardımcı olayım?")


ANLAMADIM = ("Bunu henüz anlayamadım. Başka türlü söyler misiniz?",
             "Bunu henüz bilmiyorum. Mesela hava nasıl, saat kaç ya da neler yapabilirsin diyebilirsiniz.",
             "Anlayamadım, kusura bakmayın. Bir daha, biraz daha yavaş söyler misiniz?")
