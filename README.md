<p align="center"><img src="simgeler/esselam-256.png" width="160" alt="Esselam simgesi"></p>

# Esselam — Pardus için Türkçe sesli asistan

> **Bu program Süleyman ŞİŞMAN tarafından insanlık yararına, Pardus için oluşturulmuştur.**

Esselam; Pardus (GNOME) için hafif, **internetsiz çalışan**, ücretsiz ve özgür bir Türkçe sesli asistandır.
"**Esselam**" diye seslenmeniz yeter: uygulama ve site açar, oyunları açıp kapatır, takviminize toplantı yazar,
alarm ve hatırlatma kurar, namaz vakitlerini, hava durumunu, döviz ve altın fiyatını söyler, hesap yapar,
YouTube'da kaldığınız videoyu bulur, pencereleri yönetir. Ekranda Selçuklu yıldızı biçiminde cam bir pencere olarak durur.

- Sesiniz bilgisayardan dışarı gönderilmez; ses tanıma ve konuşma tamamen bilgisayarınızda yapılır.
- Eski bilgisayarlarda da çalışacak şekilde hafiftir: kimse konuşmazken işlemciyi neredeyse hiç kullanmaz.
- Yönetici (sudo) şifresi istemez.

## Kurulum

Terminali açıp şu iki satırı çalıştırın:

```bash
wget https://github.com/sismans/esselam/releases/latest/download/esselam-kurulum.sh
bash esselam-kurulum.sh
```

Ya da [Sürümler (Releases)](https://github.com/sismans/esselam/releases/latest) sayfasından `esselam-kurulum.sh`
dosyasını indirip çift tıklayın / terminalde `bash esselam-kurulum.sh` yazın.

- Kurulum masaüstüne ve uygulamalar menüsüne Esselam kısayolu koyar.
- Kurulumda kütüphaneler, ilk açılışta ses tanıma modelleri ve konuşma sesi (toplam yaklaşık 360 MB) internetten **bir kez** indirilir. Sonrasında internet gerekmez (hava, döviz, Vikipedi gibi bilgiler hariç).
- Pencereleri yönetebilmesi için küçük bir GNOME eklentisi kurulur: **kurulumdan sonra bir kez oturumu kapatıp açın.**
- Kaldırmak için: `bash esselam-kurulum.sh --kaldir`
- Kaynak koddan kurmak için bu depoyu indirip `bash kur.sh`; tek dosyalık paketi üretmek için `bash paketle.sh` (çıktı: `dist/`).

## İlk tanışma
İlk açılışta Esselam kendini tanıtır ve **"Size nasıl hitap edeyim?"** diye sorar.
Adınızı söyleyin. Ardından "Bey mi, Hanım mı, yoksa sadece adınız mı?" diye sorar.
Sesle anlaşılmazsa cama dokunup adınızı yazabilirsiniz. Hitap şekli sonradan Ayarlar'dan değiştirilebilir.

## Kullanım
Esselam sadece **"Esselam"** diye başlayan cümleleri dinler. Diğer konuşmaları yok sayar, ekrana da yazmaz.

| Ne yaparsınız | Ne olur |
|---|---|
| "**Esselam**" deyip durmak | "Aleykümselam, buyurun" der ve sonraki cümlenizi bekler |
| "**Esselam, …**" deyip devam etmek | Komutu hemen yapar |
| Cama dokunmak | Cam kırılır, birleşir ve asistan dinlemeye başlar |
| Camı sürüklemek | Yıldız ekranda taşınır |

### Örnek komutlar
- "Esselam, Google'a gir, sonra YouTube'a gir" (art arda komutlar)
- "Esselam, Minecraft'ı aç" / "Minecraft oynayalım" / "oyunlara gir": kurulu uygulamalar adıyla, açıklamasıyla
  ("Minecraft Başlatıcı" → TLauncher) ve söylenişiyle ("ti lançır") bulunur
- "Esselam, açık oyunu kapat" / "oyunları kapat" / "oyunlardan çık" / "PlayStation 3 emülatöründen çık" / "Chrome'u kapat":
  oyun ve emülatörler (RPCS3, PCSX2, DuckStation, Ryujinx, Xenia, RetroArch, Minecraft, Wine oyunları…)
  önce nazikçe, 5 saniyede kapanmazsa zorla kapatılır; uygulamaların pencereleri nazikçe kapatılır
- "Esselam, Abdülhamit'te kaldığımız yerden devam et": tarayıcı geçmişinizdeki son Abdülhamit videosunu açar
- "Esselam, bu bilgisayarı on dakika içinde kapat" / "…yarım saat sonra yeniden başlat"
- "Esselam, iptal et": kurulu kapatmayı iptal eder
- "Esselam, bilgisayarı kapat": önce "Emin misiniz?" diye sorar, "evet" derseniz kapatır
- "Esselam, nasılsın", "…saat kaç", "…sesi kıs", "…hesap makinesini aç"
- "Esselam, YouTube'da Neşet Ertaş çal": ilk çıkan videoyu doğrudan açar; "…bir şarkı çal" derseniz ilk
  birkaç sonuçtan birini seçer; "…YouTube'da … ara" derseniz arama sayfasını açar
- "Esselam, ilk videoyu aç", "…ekrandaki ikinci videoyu aç": son YouTube aramasındaki o videoyu açar
- "Esselam, başka bir şarkı çal": aynı aramadan daha önce açılmamış bir video
- "Esselam, YouTube geçmişimdeki son videoyu aç", ardından "…ondan önceki videoyu aç": geçmişte geriye gider;
  "…geçmişimdeki üçüncü videoyu aç" da olur
- "Esselam, Google'da … ara"
- Siteler: "Esselam, Instagram'a gir", "…WhatsApp'ı aç", "…Facebook'u aç", "…e-Devlet'i aç",
  "…maillerimi aç", "…haberleri aç", "…haritayı aç" (ayrıca X/Twitter, TikTok, Spotify, Netflix, Telegram,
  LinkedIn, Vikipedi, Google Çeviri, EBA)

### Ajanda, alarm, hatırlatma
Esselam, Pardus'un kendi **Takvim** uygulamasını kullanır. Kaydettikleri Takvim'de görünür; Takvim'e
eklenenleri de okur. Bilgisayara Google hesabı eklenirse (Ayarlar → Çevrimiçi Hesaplar → Google,
Takvim açık) kayıtlar o takvime yazılır ve telefonla eşitlenir.

| Söyleyin | Ne olur |
|---|---|
| "Esselam, bugün ne işim var?" / "…bu hafta…" / "…yarın toplantım var mı?" / "…haftaya ne işim var?" | Takvimdekileri okur |
| "Esselam, haftaya salı saat üçte Ahmet Bey'le toplantım var" | Takvime kaydeder, 15 dakika önce hatırlatır |
| "Esselam, yarın saat onda doktor randevumu kaydet" | Takvime kaydeder |
| "Esselam, geri al" | Az önceki kaydı siler |
| "Esselam, üç saat sonra alarm kur" / "…yarın sabah yedide beni uyandır" | Alarm kurar |
| "Esselam, yirmi dakika sonra çayı hatırlat" / "…yarın akşam altıda annemi aramayı hatırlat" | Zamanı gelince bildirim, zil ve sesli hatırlatma |
| "Esselam, alarm var mı?" / "…alarmları iptal et" | Alarmları söyler / iptal eder |

Alarmlar Esselam kapalıyken de çalar. Bilgisayar yeniden başlarsa Esselam açıldığında alarmları yeniden kurar.
Anlaşılan zaman ifadeleri: bugün, yarın, yarından sonra, haftaya, haftaya salı, cuma günü, ayın beşinde,
12 aralıkta, saat üçte, on dört otuzda, yedi buçukta, dokuzu çeyrek geçe, sabah / öğleden sonra / akşam / gece,
yarım saat sonra, bir buçuk saat sonra, iki gün sonra.

### Pencereler, sekmeler, sayfalar
| Söyleyin | Ne olur |
|---|---|
| "Esselam, Chrome'u öne getir", "…YouTube'a geç", "…terminali aktifleştir" | O pencereyi öne getirir |
| "…pencereleri değiştir", "…diğer pencereye geç", "…önceki pencereye geç" | Alt+Tab gibi pencereler arasında geçer |
| "…pencereyi kapat", "…aktif pencereyi kapat", "…bunu kapat" | Önünüzdeki pencereyi kapatır |
| "…bütün pencereleri kapat" | Önce sorar, "evet" derseniz hepsini kapatır (kaydedilmemiş iş varsa uygulama sorar) |
| "…pencereyi büyüt / küçült / ortala", "…pencereyi sola / sağa yasla", "…tam ekran yap" | Pencere boyutu ve yeri |
| "…pencereleri göster", "…uygulamaları göster", "…masaüstünü göster" | GNOME genel bakışı, uygulama listesi, masaüstü |
| "…sekmeyi değiştir", "…önceki sekmeye geç", "…üçüncü sekmeye geç", "…son sekmeye geç" | İnternet sekmeleri arasında geçer |
| "…yeni sekme aç", "…sekmeyi kapat", "…kapattığım sekmeyi geri aç" | Sekme açar, kapatır, geri getirir |
| "…sayfayı yenile", "…geri git", "…ileri git" | Sayfada gezinme |
| "…aşağı kaydır", "…yukarı kaydır", "…en üste çık", "…en aşağı in" | Sayfayı kaydırır |
| "…yakınlaştır", "…uzaklaştır", "…yazıları büyüt" | Yazı boyutu |
| "…kopyala", "…yapıştır", "…hepsini seç", "…dosyayı kaydet", "…yazdır" | Önünüzdeki pencerede kısayol tuşuna basar |
| "…şunu yaz: yarın sabah ararım" | **Dikte:** söylediğinizi önünüzdeki pencereye yazar ("yeni satır" de anlaşılır) |
| "…seçili yazıyı oku", "…bunu oku", "…kopyaladığımı oku" | Fareyle seçtiğiniz yazıyı sesli okur |
| "…hangi programlar açık?", "…ekran kaydını başlat" | Açık uygulamaları sayar; GNOME ekran kaydını başlatır/bitirir |

"Chrome'u aç" dendiğinde Chrome zaten açıksa yeni pencere açmaz, öne getirir. Wayland'de başka uygulamaların
pencerelerini yalnızca GNOME yönetebildiği için kurulum küçük bir GNOME eklentisi (`gnome-eklentisi/esselam@esselam`)
kurar. **Kurulumdan ya da güncellemeden sonra bir kez oturumu kapatıp açın.**

### Günlük yardım
| Söyleyin | Ne olur | İnternet |
|---|---|---|
| "Esselam, şehrim Ankara" | Şehrinizi kaydeder (bir kez) | bir kez |
| "…hava nasıl?", "…yarın hava nasıl?", "…yağmur yağacak mı?" | Hava durumunu söyler | gerekir |
| "…namaz vakitleri", "…öğle ezanı ne zaman?", "…iftara ne kadar var?", "…yarın imsak kaçta?" | Diyanet yöntemiyle hesaplar | gerekmez |
| "…dolar kaç lira?", "…yüz euro kaç lira?" | Döviz kuru | gerekir |
| "…yirmi üç çarpı on dört kaç?", "…iki yüzün yüzde on beşi", "…yirmi yedinin küp kökü", "…yüz kırk dörtün karekökü", "…on ikinin karesi", "…iki üzeri on", "…iki virgül beş çarpı dört" | Hesap yapar | gerekmez |
| "…Mimar Sinan kimdir?", "…fotosentez nedir?" | Vikipedi'den kısa bilgi okur | gerekir |
| "…durdur", "…devam et", "…sonraki şarkı" | Çalan müziği / YouTube videosunu kontrol eder | gerekmez |
| "…şarjım kaç?", "…ekran görüntüsü al" | Pil durumu, ekran görüntüsü (Resimler'e) | gerekmez |
| "…karanlık moda geç", "…gece ışığını aç", "…parlaklığı azalt" | Görünüm ayarları | gerekmez |
| "…wifi kapat", "…bluetooth aç" | Kablosuz bağlantılar | gerekmez |
| "…indirilenler klasörünü aç", "…belgelerimi aç" | Klasör açar | gerekmez |
| "…not al yarın ekmek alınacak", "…notlarımı oku" | Belgeler/Esselam Notları.txt | gerekmez |
| "…beş dakikalık zamanlayıcı kur" | Geri sayım | gerekmez |
| "…günaydın" | Tarih, bugünkü işler, hava özeti | hava için |
| "…bir atasözü söyle", "…fıkra anlat", "…zar at", "…yazı tura at", "…1 ile 10 arasında sayı tut" | Eğlence | gerekmez |
| "…diskte ne kadar yer var?", "…bellek ne durumda?", "…bilgisayar ne zamandır açık?" | Bilgisayar bilgisi | gerekmez |
| "…internet var mı?" | Bağlantıyı dener | |
| "…listeye süt ve ekmek ekle", "…alışveriş listemi oku", "…listeden sütü çıkar" | Alışveriş listesi (Belgeler/Esselam Alışveriş Listesi.txt) | gerekmez |
| "…tevazu ne demek?", "…hasbelkader kelimesinin anlamı" | TDK Güncel Türkçe Sözlük | gerekir |
| "…haberleri oku", "…gündemde ne var?" | TRT Haber manşetleri | gerekir |
| "…5 kilometre kaç mil?", "…100 Fahrenhayt kaç derece?", "…yarım kilo kaç gram?" | Birim çevirme | gerekmez |
| "…yılbaşına kaç gün var?", "…40 gün sonra hangi gün?", "…23 Nisan hangi güne denk geliyor?" | Gün hesabı | gerekmez |
| "…kıble ne tarafta?", "…ay hangi evrede?" | Şehrinize göre kıble açısı, ayın hâli | gerekmez |
| "…kronometreyi başlat / durdur", "…kronometre kaç oldu?" | Kronometre | gerekmez |
| "…sesi yüzde elli yap", "…sesi yarıya indir" | Ses düzeyi | gerekmez |
| "…Enerji Görünümü klasörünü aç", "…vize dosyasını aç" | Belgeler, Masaüstü, İndirilenler… içinde arar ve açar | gerekmez |
| "…müziklerimi çal", "…radyo aç", "…Kur'an-ı Kerim'i aç" | Müzik klasörünü karışık çalar; TRT Dinle; Diyanet Mushaf | radyo/Mushaf için |
| "…yazı boyutunu büyüt", "…büyüteci aç", "…ekran okuyucuyu aç" | Görme kolaylığı | gerekmez |
| "…rahatsız etme modunu aç", "…duvar kâğıdını değiştir", "…bilgisayarın sıcaklığı kaç?" | | gerekmez |
| "…bilmece sor", "…akşama ne pişirsem?" | Bilmece (cevabını sonra sorabilirsiniz), yemek önerisi | gerekmez |
| "…çöp kutusunu aç", "…ekranı kilitle", "…oturumu kapat" (önce sorar), "…bilgisayarı uyut" | | gerekmez |

### Bilge ile daha iyi anlama (isteğe bağlı)
[Bilge](https://bilge.gov.tr), TÜBİTAK BİLGEM'in Türkçe yapay zekâsıdır. Kurarsanız Esselam, kendi bilmediği
söyleyişleri anlamca en yakın komuta bağlar: "biraz sessizlik istiyorum" dediğinizde "sesi kapat mı demek
istediniz?" diye sorar; "evet" derseniz yapar ve öğrenir. Bilge konuşmaz, yalnızca anlamaya yardım eder.
Bilgisayar açılınca başlamaz, Esselam açılırken yüklenmez; yalnızca Esselam zorlandığında devreye girer.

**Nasıl kurulur (bilmeyen biri için):** Esselam'da **Ayarlar → Bilge yapay zekâsı**'na dokunun ve penceredeki
dört adımı izleyin:
1. **Hesap aç** düğmesine basın; açılan sayfada e-postanızla ücretsiz hesap açın (varsa giriş yapın).
2. **Bilge sayfasını aç** düğmesine basın; sayfadaki formu doldurup lisansı kabul edin.
3. **Anahtar al** düğmesine basın; ad olarak "esselam" yazıp anahtarı oluşturun ve kopyalayın.
4. Anahtarı Esselam'daki kutuya yapıştırıp **Kur**'a basın. Yaklaşık 3 GB iner; bitince "Bilge hazır" der.

Anahtar yalnızca indirirken kullanılır, saklanmaz. Bilge çalışırken yaklaşık 3 GB bellek kullanır (8 GB ve
üstü bellek önerilir). Aynı pencereden kapatılır ya da kaldırılır.
Built with Bilge — https://bilge.gov.tr/license

### Tekrarlayan hatırlatmalar, zamanlı komutlar, namaz vakti bildirimi
Esselam kapalıyken de, bilgisayar yeniden başlasa da çalışır (kullanıcının kendi zamanlayıcılarıyla; yönetici
şifresi gerekmez).

| Söyleyin | Ne olur |
|---|---|
| "Esselam, her gün saat dokuzda ilacımı hatırlat" | Her gün 09.00'da zil çalar ve söyler |
| "…hafta içi her gün sabah sekizde ilacımı hatırlat", "…her cuma çöpü hatırlat", "…pazartesi ve perşembe akşam yedide annemi aramayı hatırlat" | Belli günlerde |
| "…her ayın birinde kirayı hatırlat" | Her ayın o günü |
| "…iki saatte bir su içmeyi hatırlat", "…yarım saatte bir gözlerimi dinlendirmeyi hatırlat" | Aralıklı (yalnızca 08.00–22.00 arası) |
| "…her akşam saat on birde film modunu çalıştır", "…hafta içi sabah sekizde haberleri oku" | Zamanlı komut: kendi komutlarınız ya da herhangi bir Esselam komutu |
| "…hatırlatmalarım neler?", "…ilaç hatırlatmasını iptal et", "…bütün hatırlatmaları sil" | Listeler, siler (önce sorar) |
| "…namaz vakitlerini hatırlat" | Öğle, ikindi, akşam ve yatsıdan 10 dakika önce haber verir, vakit girince de söyler |
| "…sabah ezanını da hatırlat", "…ezandan on beş dakika önce haber ver", "…yatsıyı hatırlatma", "…namaz hatırlatmasını kapat" | Namaz bildirimini ayarlar |

Müzik klasörünüze adında "ezan" geçen bir ses dosyası koyarsanız vakit girince onu çalar. Hepsi
Ayarlar → Öğrenme ve komutlarım → Zamanlanmış sekmesinden de görülür, silinir, ayarlanır.

### Sohbet eder
"Esselam, nasılsın, ne yapıyorsun?" derseniz hâlinizi sorar; "iyiyim" ya da "biraz hastayım" derseniz ona göre
cevap verir. "Canım sıkıldı", "orada mısın?", "seni kim yaptı?", "iyi geceler", "hayırlı cumalar", "Allah razı
olsun", "aferin"… gibi gündelik sözlere de cevap verir.

### Sizi öğrenir, sohbeti hatırlar
- **Düzeltmelerden öğrenir:** yarım yamalak duyduğu bir cümleyi bildiği komutlara benzetir; çok benziyorsa
  yapar, biraz benziyorsa **"Şunu mu dediniz?"** diye sorar. "Evet" derseniz o söyleyişinizi öğrenir ve bir
  dahakine sormadan yapar; "hayır" derseniz o öneriyi bir daha yapmaz. Kapatma ve silme işlerinde her zaman sorar.
- "…yanlış anladın": son öğrendiğini unutur. "…neler öğrendin?", "…öğrendiklerini unut".
- **Sesimi tanı:** "Esselam, sesimi tanı" deyin (ya da Ayarlar → Öğrenme ve komutlarım). Camda sırayla sık
  kullanılan komutlar çıkar, siz okursunuz; yanlış duyduklarını sizin söyleyişinize göre öğrenir (~2 dakika).
- **Kendi komutlarınız:** "Esselam, film modu dediğimde sesi yüzde otuz yap ve rahatsız etme modunu aç sonra
  masaüstünü göster" deyin; artık "Esselam, film modu" demeniz yeter. Adım adım da öğretebilirsiniz:
  "…yeni komut öğret" → adını söyleyin → ne yapacağını söyleyin. "…kendi komutlarım neler?",
  "…film modu komutunu sil". Ayarlar → Öğrenme ve komutlarım'dan da eklenir, düzenlenir.
- "…bir daha" / "…tekrar": son komutu yeniden yapar. "…ne dedin?": son cevabı tekrarlar. "…onu kapat".
- Sesli cevap vermeyen işlerde camda "✓ anladığı komut" yazar.

### Film ya da video izlerken
- "Esselam" dediğinizde çalan filmin/müziğin sesini kısar, iş bitince eski düzeyine getirir
  (yalnızca çalan uygulamanın sesi; bilgisayarın genel sesi değişmez).
- Film çalarken yalnızca cümlenin başında açıkça söylenen "Esselam" ile uyanır; filmdeki "selam"lara kanmaz.
  Anlamadığı bir şey olursa "anlayamadım" diye filmi bölmez, sessizce geri çekilir.
- Uzun bir cevabı okurken **cama dokunun** ya da **"sus artık" / "yeter" / "tamam tamam"** deyin, hemen susar.
- Ayarlar → Öğrenme ve komutlarım'dan kapatılabilir.

### Simge
Simge `simge_tasarim.py` ile çizilir; kurulan simge `simgeler/esselam-*.png` dosyalarıdır.

### Yıldızın köşeleri (saat yönünde, en üstten başlayarak)
🎤 Dinle · 1. kısayol (e-Devlet) · 2. kısayol (Millet Kütüphanesi) · 3. kısayol (Diyanet) · ✕ Kapat · – Küçült · ⚙ Ayarlar · ⓘ Hakkında

Üç kısayol düğmesi **Ayarlar → Kısayol tuşları** bölümünden değiştirilebilir: hazır listeden (YouTube, Google,
WhatsApp Web, Gmail, EBA, Vikipedi, Hesap Makinesi…) seçin, **bilgisayardaki herhangi bir uygulamayı** seçin
ya da kendi sitenizin adresini yazın. Düğmenin **simgesi** de değiştirilebilir: hazır çizimler (cami, kitap,
oyun kolu, müzik, mektup, ev, gazete, kalp…), **Otomatik** (sitenin ya da uygulamanın kendi simgesi; site
simgesi yalnız ayar kaydedilirken o siteden bir kez indirilir) ya da kendi resim dosyanız.

### Ayarlar
- Bilgisayar açılınca başla
- Sesli cevap ver
- **Ses**: erkek sesi **Fahrettin**. Dokununca örnek bir cümle okur.
- Hitap şekli
- Kısayol tuşları

## Eski bilgisayarlar için
- Kimse konuşmazken Esselam sesi yazıya çevirmez, yalnızca ses seviyesine bakar; işlemciyi neredeyse hiç kullanmaz.
- Konuşma duyunca çalışır, cümle bitince yine durur.
- Konuşma sesi 5 dakika kullanılmazsa bellekten atılır, gerektiğinde yeniden yüklenir.
- Kurulum yaklaşık 76 MB kütüphane, 37 MB ses tanıma modeli, 190 MB Whisper modeli ve 63 MB konuşma sesinden oluşur.

## Gelişmiş anlama
Esselam iki aşamada dinler:
1. Küçük ses modeli (Vosk) sürekli ama yalnızca biri konuşurken çalışır ve "Esselam" sözünü bekler.
2. "Esselam" denince cümle bir de Whisper (whisper.cpp, small, ~190 MB) ile çözülür (birkaç saniye; bilinen komut birebir duyulduysa hiç beklemez).
   Whisper'ın duyduğu kelimelerin en az yarısı gerçek Türkçe kelimeyse ona, değilse küçük modelin duyduğuna güvenilir;
   biri anlaşılamazsa diğeri denenir. Bilinen kısa komutlarda ("masaüstünü getir") küçük model önceliklidir.

Ayarlar → Gelişmiş anlama ile kapatılabilir (çok eski bilgisayarlarda).
Ayrıca Esselam yorum yapar: YouTube'da daha önce izlediğiniz bir şey söylenirse (ör. "Abdülhamit")
aramak yerine geçmişinizdeki son videoyu açar; aramak için "ara" demeniz yeterli. Şarkı isteklerinde
("…çal", "…dinle") geçmişe bakılmaz, hep aynı şarkı çalmasın diye YouTube'da yeniden aranır.

## Akıllı mod (isteğe bağlı)
Bilgisayarda [Ollama](https://ollama.com) kuruluysa ve bir model indirilmişse, asistanın anlamadığı sorular bu yerel yapay zekâya sorulur.

## Parçalar
| Dosya | Görevi |
|---|---|
| `esselam.py` | Ana program, tanışma, onay soruları |
| `yildiz.py` | Selçuklu yıldızı cam arayüz, kırılma efekti, logo |
| `ses.py` | "Esselam" ile uyanma, mikrofon dinleme (Vosk + Whisper), konuşma (Piper) |
| `komutlar.py` | Söyleneni anlayıp işi yapan kısım; yeni komutlar ve siteler buraya eklenir |
| `ajanda.py` | Takvim (Pardus Takvim), alarm, hatırlatma ve Türkçe zaman ifadeleri |
| `yetenekler.py` | Hesap, hava, namaz vakitleri, döviz, Vikipedi, müzik kontrolü, sistem ayarları, notlar |
| `simge_tasarim.py` | Simge tasarımları |
| `ayarlar.py` | Ayarlar, ses seçenekleri, otomatik başlatma, model indirme |

## Lisans
Esselam, GNU Genel Kamu Lisansı sürüm 3 (GPL-3.0) ile yayımlanan özgür yazılımdır: kullanabilir, inceleyebilir,
değiştirebilir ve paylaşabilirsiniz. Lisans metni: [LICENSE](LICENSE).

### Bilge
Built with Bilge — https://bilge.gov.tr/license
(Bilge ile geliştirilmiştir.)

- Bilge-embedding-1B, © 2026 TÜBİTAK BİLGEM; TÜBİTAK Bilge Topluluk Lisansı (bilge-community-1.0) ve
  [kullanım koşulları](https://bilge.gov.tr/terms-of-use/) ile kullanılır. Esselam modeli kendisi dağıtmaz:
  her kullanıcı lisansı Hugging Face'te kendisi kabul edip modeli kendi bilgisayarına indirir.
- Bilge bir yapay zekâ modelidir, insan değildir. Önerileri yanlış, eksik ya da güncel olmayabilir; siyasi ve
  tarihî konularda kesin bilgi sayılmaz, uzman görüşünün yerini tutmaz. Esselam'da Bilge yalnızca
  "… mi demek istediniz?" diye komut önerir; siz "evet" demeden hiçbir şey yapılmaz.
- Esselam bağımsız bir projedir; TÜBİTAK ya da TÜBİTAK BİLGEM tarafından onaylanmış, desteklenmiş veya
  denetlenmiş değildir. "Bilge" adı yalnızca kullanılan modeli belirtmek için geçer.
- Kullanım kısıtlamaları (yasa dışı, nefret söylemi, iftira, zararlı yazılım üretmeme vb.) lisansta yazılıdır.

### Kullanılan özgür yazılımlar ve modeller
| Parça | Lisans |
|---|---|
| Vosk ve Türkçe Vosk modeli (vosk-model-small-tr-0.3) | Apache 2.0 |
| whisper.cpp, pywhispercpp ve Whisper modeli (OpenAI) | MIT |
| Piper (piper-tts) ve içindeki espeak-ng | GPL-3.0 ya da üstü |
| Konuşma sesi: Piper Türkçe sesi "fahrettin" (tr_TR-fahrettin-medium) | Veri kümesi CC0 (aşağıdaki nota bakın) |
| ONNX Runtime | MIT |
| GTK, Cairo, PyGObject | LGPL |
| Bilge için: PyTorch | BSD-3-Clause |
| Bilge için: transformers, sentence-transformers, huggingface_hub | Apache 2.0 |

Bu parçalar Esselam'la birlikte dağıtılmaz; kurulumda ya da ilk açılışta kendi kaynaklarından indirilir.

Ses hakkında not: "fahrettin" sesinin veri kümesi CC0 (kamu malı) lisanslıdır; ses, İngilizce "lessac" sesinden
ince ayarla eğitilmiştir. Ses, 2025 sonunda Piper'ın kendi deposundan katkı verenlerin isteğiyle kaldırıldı;
Esselam onu Hugging Face'teki bir yansısından ([speaches-ai](https://huggingface.co/speaches-ai/piper-tr_TR-fahrettin-medium))
indirir.

### İnternetten alınan bilgiler
Bunlara yalnızca siz sorunca bağlanılır.

- Hava durumu ve şehir konumu: [Weather data by Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0; konum verisi GeoNames).
  Ücretsiz kullanım yalnızca ticari olmayan amaçlar içindir; Esselam ücretsiz ve reklamsızdır.
- Döviz kurları: [Rates By Exchange Rate API](https://www.exchangerate-api.com)
- Kısa bilgiler: [Vikipedi](https://tr.wikipedia.org) (CC BY-SA 4.0); cevaplar "Vikipedi'ye göre" diye başlar.
- Kelime anlamları: Türk Dil Kurumu Güncel Türkçe Sözlük ([sozluk.gov.tr](https://sozluk.gov.tr)), © Türk Dil Kurumu.
- Altın fiyatları: [haremaltin.com](https://www.haremaltin.com) (bilgi amaçlıdır, yatırım tavsiyesi değildir).
- Haber başlıkları: [TRT Haber](https://www.trthaber.com) manşet RSS akışı; haberlerin hakları TRT'ye aittir.
- YouTube'da video seçmek: YouTube'un herkese açık arama sayfası; videolar tarayıcınızda YouTube'da açılır.
- Namaz vakitleri internetsiz, Diyanet yöntemiyle bilgisayarda hesaplanır.
