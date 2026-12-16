# Ekran Kilit

Kamerada kayıtlı bir yüz görünmüyorken bilgisayara dokunulursa (fare veya klavye) Windows ekranını otomatik olarak kilitleyen masaüstü uygulaması.

Bilgisayarının başından kalktığında biri fareye ya da klavyeye dokunursa ekran hemen kilitlenir. Sen başındayken hiçbir şey olmaz.

## Özellikler

- **Yüz tanıma:** Sadece kayıtlı kişileri tanır, yabancı bir yüz ekranı açık tutmaz.
- **Birden fazla kişi:** Kendini ve güvendiğin kişileri ekleyebilir, istediğin zaman silebilirsin.
- **Benzerlik puanı:** Tanınan kişi ve 100 üzerinden benzerlik oranı canlı olarak gösterilir.
- **Ekran kenarı ışığı:** Yüzün okunurken ekranın kenarları hafif yeşil, koruma aktifken hafif kırmızı parlar. Tıklamaları engellemez; Ayarlar'dan kapatılabilir.
- **Ekranda durum yazısı:** Yüz kaybolunca ekranın alt ortasında kırmızı "Korumaya Geçiliyor...", koruma devreye girince "Koruma Açık" yazar. Yazı boyutu ekranla orantılıdır; Ayarlar'dan kapatılabilir.
- **Masaüstü arayüzü:** Kamera önizlemesi, durum kartı, olay kaydı ve ayarlar.
- **Sistem tepsisi:** Pencere kapatılınca arka planda çalışmaya devam eder.
- **Windows açılışında başlatma** (isteğe bağlı).
- Ekran kilitliyken kamera kapatılır, kilit açılınca koruma kendiliğinden devam eder.

## Gereksinimler

- Windows 10 / 11
- Python 3.10 veya üstü
- Bir web kamerası

## Kurulum

```bash
git clone https://github.com/<kullanici-adi>/EkranKilit.git
cd EkranKilit
pip install -r requirements.txt
```

## Kullanım

1. `baslat.bat` dosyasına ya da `arayuz.pyw` dosyasına çift tıkla.
2. **Kişiler** sekmesinde **+ Yeni Kişi Ekle**'ye bas, adını yaz ve kameraya bak. Başını hafifçe oynat; 60 örnek toplanınca kayıt biter.
3. **Korumayı Başlat**'a bas.

Uygulama her açılışta koruma **kapalı** başlar.

| Dosya | Ne yapar |
|---|---|
| `baslat.bat` | Arayüzü açar |
| `baslat_gizli.bat` | Pencere açmadan sistem tepsisinde başlatır |
| `durdur.bat` | Çalışan uygulamayı kapatır |

### Ayarlar

- **Bekleme süresi:** Yüz kaybolduktan kaç saniye sonra korumanın devreye gireceği (varsayılan 10 sn).
- **Gereken benzerlik:** Bir yüzün tanınması için gereken en az benzerlik (varsayılan %50). Seni tanımıyorsa azalt, yabancıyı tanıyorsa artır.
- **Herhangi bir yüz yeterli:** Tanıma yapmaz; kamerada herhangi bir yüz varsa yeterli sayar.
- **Kamera:** Birden fazla kamera varsa hangisinin kullanılacağı.

### Komut satırı

```bash
python ekran_kilit.py kayit --ad Ali   # kişi ekle / yeniden kaydet
python ekran_kilit.py --goster         # korumayı kamera penceresiyle başlat
python ekran_kilit.py                  # korumayı arka planda başlat (Ctrl+C ile durur)
```

## Gizlilik

Tüm veriler yalnızca bilgisayarında saklanır, hiçbir yere gönderilmez:

- `veri/` — kayıtlı kişilerin yüz modelleri
- `ayarlar.json` — ayarlar
- `ekran_kilit.log` — olay kaydı

Bu dosyalar `.gitignore` içindedir ve depoya yüklenmez. Yüz modelleri biyometrik veridir; başkalarıyla paylaşma.

## Sınırlamalar

- Yüz tanıma OpenCV'nin LBPH yöntemini kullanır. Basit ve hızlıdır, ancak fotoğrafla kandırılabilir. Bu uygulama Windows Hello veya parola gibi gerçek bir kimlik doğrulamanın yerine geçmez, sadece ek bir önlemdir.
- Karanlık ortamda kamera yüzü göremez. Bu durumda bekleme süresi dolduktan sonra bilgisayara dokunulursa ekran kilitlenir.
- Kamera başka bir uygulama tarafından kullanılırken koruma ekranı kilitlemez.
