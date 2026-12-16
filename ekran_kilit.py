"""
Ekran Kilit - Yüzün kamerada görünmüyorken bilgisayarda hareket (fare/klavye)
olursa Windows ekranını kilitler.

Arayüz için:  arayuz.pyw dosyasını çalıştır.

Komut satırı:
    python ekran_kilit.py kayit --ad Ali    # Kişi ekle / yeniden kaydet (varsayılan ad: Ben)
    python ekran_kilit.py                # Korumayı başlat
    python ekran_kilit.py --goster       # Kamera penceresiyle başlat (ayar/test için)

Seçenekler (verilmezse ayarlar.json'daki değerler kullanılır):
    --sure 10       Yüzün kaybolduktan kaç saniye sonra koruma devreye girsin
    --benzerlik 50  Seni tanıması için gereken en az benzerlik (100 üzerinden)
    --herhangi-yuz  Tanıma yapma, kamerada herhangi bir yüz varsa yeterli say
    --kamera 0      Kamera numarası
"""
import argparse
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes

import cv2
import numpy as np

KLASOR = os.path.dirname(os.path.abspath(__file__))
VERI = os.path.join(KLASOR, "veri")
MODEL = os.path.join(VERI, "yuz_modeli.yml")  # eski tek kişilik model (otomatik taşınır)
KISI_KLASOR = os.path.join(VERI, "kisiler")
KISI_DOSYA = os.path.join(VERI, "kisiler.json")
AYAR_DOSYA = os.path.join(KLASOR, "ayarlar.json")
LOG = os.path.join(KLASOR, "ekran_kilit.log")
YUZ_BOYUT = (200, 200)

VARSAYILAN_AYAR = {"sure": 10, "min_benzerlik": 50, "herhangi_yuz": False, "kamera": 0,
                   "kenar_isigi": True, "durum_yazisi": True}

# LBPH "uzaklık" değerini (düşük = iyi) 100 üzerinden benzerliğe çevirir.
# uzaklık 20 -> %100, 70 -> %50, 120 -> %0
BENZERLIK_TABAN = 120


def benzerlik(uzaklik):
    return max(0.0, min(100.0, BENZERLIK_TABAN - uzaklik))


# ---------------------------------------------------------------- ayarlar
def ayar_yukle():
    ayar = dict(VARSAYILAN_AYAR)
    try:
        with open(AYAR_DOSYA, encoding="utf-8") as f:
            dosya = json.load(f)
        if "esik" in dosya and "min_benzerlik" not in dosya:  # eski ayar dosyası
            dosya["min_benzerlik"] = round(benzerlik(float(dosya["esik"])))
        ayar.update({k: v for k, v in dosya.items() if k in ayar})
    except (OSError, ValueError):
        pass
    return ayar


def ayar_kaydet(ayar):
    try:
        with open(AYAR_DOSYA, "w", encoding="utf-8") as f:
            json.dump(ayar, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


# ---------------------------------------------------------------- Windows
user32 = ctypes.windll.user32
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.SwitchDesktop.argtypes = [wintypes.HANDLE]
user32.CloseDesktop.argtypes = [wintypes.HANDLE]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def son_giris_zamani():
    """Son fare/klavye hareketinin sistem tick değeri."""
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(lii)
    user32.GetLastInputInfo(ctypes.byref(lii))
    return lii.dwTime


kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def _on_plan_islem():
    """Öndeki pencerenin program adı (küçük harf), bulunamazsa boş."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        boyut = wintypes.DWORD(260)
        tampon = ctypes.create_unicode_buffer(260)
        if kernel32.QueryFullProcessImageNameW(h, 0, tampon, ctypes.byref(boyut)):
            return os.path.basename(tampon.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def ekran_kilitli_mi():
    h = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    sonuc = user32.SwitchDesktop(h)
    user32.CloseDesktop(h)
    if not sonuc:
        return True
    # Windows 10/11 kilit ekranı (LockApp) her zaman ayrı masaüstünde açılmaz
    return _on_plan_islem() in ("lockapp.exe", "logonui.exe")


def kilitle():
    user32.LockWorkStation()


def log_yaz(mesaj):
    satir = time.strftime("%Y-%m-%d %H:%M:%S  ") + mesaj
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(satir + "\n")
    except OSError:
        pass
    return satir


# ---------------------------------------------------------------- görüntü
def kamera_ac(no):
    cam = cv2.VideoCapture(int(no), cv2.CAP_DSHOW)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cam


DEDEKTOR = cv2.CascadeClassifier(
    os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
)


def yuzleri_bul(gri):
    return DEDEKTOR.detectMultiScale(gri, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))


def yuz_hazirla(gri, x, y, w, h):
    return cv2.equalizeHist(cv2.resize(gri[y:y + h, x:x + w], YUZ_BOYUT))


# ---------------------------------------------------------------- kişiler
# Her kişinin kendi modeli vardır (veri/kisiler/kisi_<id>.yml); böylece bir kişiyi
# silmek diğerlerini etkilemez. Liste veri/kisiler.json içinde tutulur.
_kisi_kilidi = threading.Lock()


def kisi_model_yolu(kisi_id):
    return os.path.join(KISI_KLASOR, f"kisi_{int(kisi_id)}.yml")


def kisileri_kaydet(kisiler):
    os.makedirs(VERI, exist_ok=True)
    with open(KISI_DOSYA, "w", encoding="utf-8") as f:
        json.dump(kisiler, f, ensure_ascii=False, indent=2)


def kisileri_yukle():
    """Kayıtlı kişileri döndürür: [{"id", "ad", "ornek"}]. Modeli olmayanları atlar."""
    with _kisi_kilidi:
        if not os.path.exists(KISI_DOSYA):
            kisiler = []
            if os.path.exists(MODEL):  # eski tek kişilik kaydı ilk kişi olarak taşı
                os.makedirs(KISI_KLASOR, exist_ok=True)
                os.replace(MODEL, kisi_model_yolu(1))
                t = cv2.face.LBPHFaceRecognizer_create()
                t.read(kisi_model_yolu(1))
                kisiler = [{"id": 1, "ad": "Ben", "ornek": len(t.getHistograms())}]
            kisileri_kaydet(kisiler)
            return kisiler
        try:
            with open(KISI_DOSYA, encoding="utf-8") as f:
                kisiler = json.load(f)
        except (OSError, ValueError):
            return []
        return [k for k in kisiler if os.path.exists(kisi_model_yolu(k["id"]))]


def kisi_sil(kisi_id):
    with _kisi_kilidi:
        try:
            os.remove(kisi_model_yolu(kisi_id))
        except FileNotFoundError:
            pass
    kisileri_kaydet([k for k in kisileri_yukle() if k["id"] != kisi_id])


def tanicilari_yukle():
    """[(ad, tanıyıcı)] listesi."""
    sonuc = []
    for k in kisileri_yukle():
        t = cv2.face.LBPHFaceRecognizer_create()
        t.read(kisi_model_yolu(k["id"]))
        sonuc.append((k["ad"], t))
    return sonuc


def model_var_mi():
    return bool(kisileri_yukle())


_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def ascii_ad(ad):
    """Kamera görüntüsüne yazılabilsin diye Türkçe harfleri sadeleştirir."""
    return ad.translate(_TR).encode("ascii", "replace").decode()


def _bos_cb(tip, deger):
    pass


def ayna(kare):
    """Görüntüyü ayna gibi çevirir (kullanıcı kendini tanıdık şekilde görür)."""
    return cv2.flip(kare, 1)


def cerceve_ciz(gorsel, x, y, w, h, yazi, renk):
    """Ayna görüntü üzerine çerçeve ve okunaklı etiket çizer.
    x, y, w, h orijinal (çevrilmemiş) görüntüdeki koordinatlardır."""
    x = gorsel.shape[1] - x - w  # aynadaki konum
    cv2.rectangle(gorsel, (x, y), (x + w, y + h), renk, 3)
    if not yazi:
        return
    font, olcek, kalinlik = cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2
    (tw, th), taban = cv2.getTextSize(yazi, font, olcek, kalinlik)
    ey = y - 10 if y - th - 16 > 0 else y + h + th + 16  # üstte yer yoksa alta yaz
    ex = max(2, min(x - 2, gorsel.shape[1] - tw - 16))  # sağ kenardan taşmasın
    cv2.rectangle(gorsel, (ex, ey - th - 8), (ex + tw + 14, ey + taban + 2), renk, -1)
    cv2.putText(gorsel, yazi, (ex + 7, ey - 2), font, olcek, (255, 255, 255), kalinlik, cv2.LINE_AA)


# ---------------------------------------------------------------- koruma motoru
class Motor(threading.Thread):
    """Arka planda kamerayı izler, gerekirse ekranı kilitler.

    olay_cb(tip, deger) şu olayları alır:
      "log" (satır), "kilitlendi" (saat), "durdu" (motor nesnesi)
    `ayar` sözlüğü paylaşılır; süre/eşik değişiklikleri anında uygulanır.
    """

    def __init__(self, ayar, olay_cb=None, ciz=True):
        super().__init__(daemon=True)
        self.ayar = ayar
        self.olay_cb = olay_cb or _bos_cb
        self.ciz = ciz
        self._dur = threading.Event()
        self._kilit = threading.Lock()
        self._kare = None
        self.kare_no = 0
        self.durum = {"durum": "baslatiliyor", "yok_sure": 0.0, "yuz_sayisi": 0,
                      "benzerlik": None, "kisi": None}

    def durdur(self):
        self._dur.set()

    def son_kare(self):
        with self._kilit:
            return self._kare

    def _log(self, mesaj):
        self.olay_cb("log", log_yaz(mesaj))

    def run(self):
        try:
            self._calis()
        except Exception as e:  # noqa: BLE001
            self._log(f"HATA: {e}")
        finally:
            self.durum["durum"] = "kapali"
            self.olay_cb("durdu", self)

    def _calis(self):
        tanicilar = []
        if not self.ayar["herhangi_yuz"]:
            tanicilar = tanicilari_yukle()
            if not tanicilar:
                self._log("UYARI: Kayıtlı kişi yok, herhangi bir yüz yeterli sayılacak. "
                          "Önce bir kişi ekle.")

        cam = kamera_ac(self.ayar["kamera"])
        son_goruldu = time.time()
        onceki_giris = son_giris_zamani()
        kilitliydi = False
        kamera_uyari = False
        mod = (f"yüz tanıma, {len(tanicilar)} kişi: " + ", ".join(a for a, _ in tanicilar)
               if tanicilar else "herhangi yüz")
        self._log(f"Koruma başladı ({mod})")

        try:
            while not self._dur.is_set():
                # Ekran kilitliyken kamerayı bırak, açılınca yeniden başla
                if ekran_kilitli_mi():
                    if not kilitliydi:
                        cam.release()
                        kilitliydi = True
                        self.durum["durum"] = "kilitli"
                    self._dur.wait(1)
                    continue
                if kilitliydi:
                    kilitliydi = False
                    cam = kamera_ac(self.ayar["kamera"])
                    son_goruldu = time.time()  # şifreyle açan sahibi sayılır
                    onceki_giris = son_giris_zamani()
                    self._log("Ekran açıldı, koruma devam ediyor.")

                ok, kare = cam.read()
                if not ok:
                    if not kamera_uyari:
                        self._log("UYARI: Kameradan görüntü alınamıyor "
                                  "(başka uygulama kullanıyor olabilir).")
                        kamera_uyari = True
                    self.durum["durum"] = "kamera_yok"
                    cam.release()
                    self._dur.wait(2)
                    cam = kamera_ac(self.ayar["kamera"])
                    son_goruldu = time.time()
                    onceki_giris = son_giris_zamani()
                    continue
                if kamera_uyari:
                    self._log("Kamera tekrar çalışıyor.")
                    kamera_uyari = False

                min_b = float(self.ayar["min_benzerlik"])
                sure = float(self.ayar["sure"])
                gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
                yuzler = yuzleri_bul(gri)
                sahip_var = False
                en_iyi = None       # (ad, benzerlik) — en yüksek benzerlik
                gorsel = ayna(kare) if self.ciz else kare
                for (x, y, w, h) in yuzler:
                    if not tanicilar:
                        eslesti, yazi = True, "YUZ"
                    else:
                        yuz = yuz_hazirla(gri, x, y, w, h)
                        ad, b = max(((a, benzerlik(t.predict(yuz)[1])) for a, t in tanicilar),
                                    key=lambda s: s[1])
                        eslesti = b >= min_b
                        if en_iyi is None or b > en_iyi[1]:
                            en_iyi = (ad, b)
                        yazi = f"{ascii_ad(ad).upper() if eslesti else 'YABANCI'}  %{b:.0f}"
                    sahip_var = sahip_var or eslesti
                    if self.ciz:
                        renk = (60, 170, 40) if eslesti else (50, 50, 220)
                        cerceve_ciz(gorsel, x, y, w, h, yazi, renk)
                kare = gorsel

                simdi = time.time()
                if sahip_var:
                    son_goruldu = simdi
                giris = son_giris_zamani()
                hareket = giris != onceki_giris
                onceki_giris = giris
                yok_sure = simdi - son_goruldu

                self.durum.update(
                    durum="aktif" if yok_sure > sure else "guvende",
                    yok_sure=yok_sure,
                    yuz_sayisi=len(yuzler),
                    benzerlik=en_iyi[1] if en_iyi else None,
                    kisi=en_iyi[0] if en_iyi else None,
                )
                with self._kilit:
                    self._kare = kare
                    self.kare_no += 1

                if yok_sure > sure and hareket:
                    self._log(f"Yüz {yok_sure:.0f} sn'dir yok ve hareket algılandı "
                              "-> EKRAN KİLİTLENDİ")
                    kilitle()
                    self.olay_cb("kilitlendi", time.strftime("%H:%M:%S"))
                    self._dur.wait(1)
                    continue

                self._dur.wait(0.2)
        finally:
            cam.release()
            self._log("Koruma durduruldu.")


# ---------------------------------------------------------------- yüz kaydı
class YuzKayit(threading.Thread):
    """Kameradan yüz örnekleri toplar ve tanıma modelini eğitir.

    kisi_id verilmezse `ad` ile yeni kişi oluşturulur; verilirse o kişinin kaydı
    baştan alınır.
    olay_cb("kayit_bitti", (basarili, mesaj)) ile biter.
    """

    HEDEF = 60
    ZAMAN_ASIMI = 60

    def __init__(self, kamera, olay_cb=None, kisi_id=None, ad="Ben"):
        super().__init__(daemon=True)
        self.kamera = kamera
        self.kisi_id = kisi_id
        self.ad = ad
        self.hedef = self.HEDEF
        self.olay_cb = olay_cb or _bos_cb
        self._dur = threading.Event()
        self._kilit = threading.Lock()
        self._kare = None
        self.kare_no = 0
        self.ornek_sayisi = 0

    def durdur(self):
        self._dur.set()

    def son_kare(self):
        with self._kilit:
            return self._kare

    def run(self):
        basarili, mesaj = False, ""
        try:
            mesaj = self._kaydet()
            basarili = True
        except Exception as e:  # noqa: BLE001
            mesaj = str(e)
        self.olay_cb("kayit_bitti", (basarili, log_yaz(mesaj)))

    def _kaydet(self):
        os.makedirs(VERI, exist_ok=True)
        cam = kamera_ac(self.kamera)
        if not cam.isOpened():
            raise RuntimeError("Kamera açılamadı.")
        ornekler = []
        try:
            son = 0.0
            baslangic = time.time()
            while len(ornekler) < self.hedef and not self._dur.is_set():
                if time.time() - baslangic > self.ZAMAN_ASIMI:
                    break
                ok, kare = cam.read()
                if not ok:
                    self._dur.wait(0.05)
                    continue
                gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
                yuzler = yuzleri_bul(gri)
                if len(yuzler) == 1 and time.time() - son > 0.15:
                    x, y, w, h = yuzler[0]
                    ornekler.append(yuz_hazirla(gri, x, y, w, h))
                    self.ornek_sayisi = len(ornekler)
                    son = time.time()
                kare = ayna(kare)
                for (x, y, w, h) in yuzler:
                    renk = (235, 140, 40) if len(yuzler) == 1 else (50, 50, 220)
                    cerceve_ciz(kare, x, y, w, h, None, renk)
                with self._kilit:
                    self._kare = kare
                    self.kare_no += 1
        finally:
            cam.release()

        if self._dur.is_set():
            raise RuntimeError("Yüz kaydı iptal edildi.")
        if len(ornekler) < 15:
            raise RuntimeError("Yeterli yüz örneği alınamadı. Işığı artırıp tekrar dene "
                               "(kamerada tek bir yüz olmalı).")
        kisiler = kisileri_yukle()
        if self.kisi_id is None:
            self.kisi_id = max((k["id"] for k in kisiler), default=0) + 1
            kisiler.append({"id": self.kisi_id, "ad": self.ad, "ornek": 0})
        kisi = next((k for k in kisiler if k["id"] == self.kisi_id), None)
        if kisi is None:  # kayıt sırasında silinmişse yeniden oluştur
            kisi = {"id": self.kisi_id, "ad": self.ad, "ornek": 0}
            kisiler.append(kisi)

        yol = kisi_model_yolu(self.kisi_id)
        os.makedirs(KISI_KLASOR, exist_ok=True)
        etiketler = np.full(len(ornekler), self.kisi_id, dtype=np.int32)
        tanici = cv2.face.LBPHFaceRecognizer_create()
        tanici.train(ornekler, etiketler)
        tanici.write(yol)
        kisi["ornek"] = len(ornekler)
        kisileri_kaydet(kisiler)
        return f"{kisi['ad']} kaydedildi ({len(ornekler)} örnek)."


# ---------------------------------------------------------------- komut satırı
def _yazdir(tip, deger):
    if tip == "log":
        print(deger)
    elif tip == "kayit_bitti":
        print(deger[1])


def main():
    p = argparse.ArgumentParser(description="Yüz yokken hareket olursa ekranı kilitler.")
    p.add_argument("komut", nargs="?", default="koru", choices=["koru", "kayit"])
    p.add_argument("--sure", type=float, help="Yüz kaybolduktan sonra bekleme (sn)")
    p.add_argument("--benzerlik", dest="min_benzerlik", type=float,
                   help="Tanınmak için gereken en az benzerlik (100 üzerinden)")
    p.add_argument("--herhangi-yuz", action="store_true", default=None,
                   help="Tanıma yapma, her yüz yeter")
    p.add_argument("--goster", action="store_true", help="Kamera penceresini göster")
    p.add_argument("--kamera", type=int)
    p.add_argument("--ad", default="Ben", help="kayit için kişi adı")
    args = p.parse_args()

    ayar = ayar_yukle()
    for k in ("sure", "min_benzerlik", "herhangi_yuz", "kamera"):
        if getattr(args, k) is not None:
            ayar[k] = getattr(args, k)

    if args.komut == "kayit":
        print("Kameraya bak. Başını hafifçe sağa-sola, yukarı-aşağı oynat. (Çıkmak için Q)")
        mevcut = next((k for k in kisileri_yukle() if k["ad"] == args.ad), None)
        is_ = YuzKayit(ayar["kamera"], _yazdir, kisi_id=mevcut and mevcut["id"], ad=args.ad)
        pencere = "Yuz Kaydi"
    else:
        is_ = Motor(ayar, _yazdir, ciz=args.goster)
        pencere = "Ekran Kilit (Q: cikis)" if args.goster else None
        if pencere is None:
            print("Koruma çalışıyor. Durdurmak için Ctrl+C.")

    is_.start()
    try:
        while is_.is_alive():
            if pencere:
                kare = is_.son_kare()
                if kare is not None:
                    cv2.imshow(pencere, kare)
                if cv2.waitKey(50) & 0xFF in (ord("q"), ord("Q")):
                    is_.durdur()
            else:
                time.sleep(0.5)
    except KeyboardInterrupt:
        is_.durdur()
    is_.join(timeout=3)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
