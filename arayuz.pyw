"""Ekran Kilit - masaüstü arayüzü.

Çift tıklayarak aç ya da:  pythonw arayuz.pyw [--gizli]
--gizli : pencereyi göstermeden sistem tepsisinde açılır.
Koruma her açılışta kapalı gelir; "Korumayı Başlat" ile ya da tepsiden açılır.
"""
import os
import queue
from tkinter import messagebox
import sys
import time
import winreg

import customtkinter as ctk
import cv2
import pystray
from PIL import Image, ImageDraw, ImageTk

import ekran_kilit as ek
from kenar_isigi import KIRMIZI as KENAR_KIRMIZI, YESIL as KENAR_YESIL, KenarIsigi

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ---------------------------------------------------------------- renkler
ZEMIN = "#0f1115"
KART = "#181b22"
KART_KENAR = "#262a33"
YAZI = "#e5e7eb"
SOLUK = "#8b93a1"
MAVI = "#3b82f6"
MAVI_KOYU = "#2563eb"
KIRMIZI = "#ef4444"
KIRMIZI_KOYU = "#dc2626"

DURUMLAR = {
    "kapali": ("#374151", "KORUMA KAPALI", "Başlatmak için aşağıdaki butona bas"),
    "baslatiliyor": ("#374151", "BAŞLATILIYOR", "Kamera açılıyor..."),
    "guvende": ("#15803d", "GÜVENDE", "Yüzün görünüyor"),
    "aktif": ("#c2410c", "KORUMA AKTİF", "Biri dokunursa ekran kilitlenecek"),
    "kilitli": ("#b91c1c", "EKRAN KİLİTLİ", "Açıldığında koruma devam edecek"),
    "kamera_yok": ("#a16207", "KAMERA YOK", "Başka bir uygulama kamerayı kullanıyor olabilir"),
    "kayit": ("#1d4ed8", "YÜZ KAYDI", "Kameraya bak, başını hafifçe oynat"),
}

ONIZLEME = (448, 336)
RUN_ANAHTARI = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_DEGER = "EkranKilit"


# ---------------------------------------------------------------- yardımcılar
def kilit_ikonu(renk, boyut=64):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.arc((16, 4, 48, 40), 180, 360, fill=renk, width=7)
    d.rectangle((16, 21, 22, 30), fill=renk)
    d.rectangle((42, 21, 48, 30), fill=renk)
    d.rounded_rectangle((8, 28, 56, 60), radius=8, fill=renk)
    d.ellipse((27, 36, 37, 46), fill=(15, 17, 21, 255))
    d.rectangle((30, 43, 34, 53), fill=(15, 17, 21, 255))
    return img.resize((boyut, boyut), Image.LANCZOS) if boyut != 64 else img


def acilis_komutu():
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pyw}" "{os.path.abspath(__file__)}" --gizli'


def acilista_mi():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_ANAHTARI) as k:
            winreg.QueryValueEx(k, RUN_DEGER)
        return True
    except OSError:
        return False


def acilis_ayarla(acik):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_ANAHTARI, 0, winreg.KEY_SET_VALUE) as k:
        if acik:
            winreg.SetValueEx(k, RUN_DEGER, 0, winreg.REG_SZ, acilis_komutu())
        else:
            try:
                winreg.DeleteValue(k, RUN_DEGER)
            except FileNotFoundError:
                pass


def kart(ust, **kw):
    return ctk.CTkFrame(ust, fg_color=KART, corner_radius=14,
                        border_width=1, border_color=KART_KENAR, **kw)


# ---------------------------------------------------------------- uygulama
class Uygulama(ctk.CTk):
    def __init__(self, gizli=False):
        super().__init__(fg_color=ZEMIN)
        self.title("Ekran Kilit")
        self.geometry("1000x770")
        self.minsize(940, 740)
        self._ikon = ImageTk.PhotoImage(kilit_ikonu(MAVI))
        self.iconphoto(True, self._ikon)

        self.ayar = ek.ayar_yukle()
        self.olaylar = queue.Queue()
        self.motor = None
        self.kayit = None
        self._durunca = None
        self._kayit_sonra_baslat = False
        self._kilit_sayisi = 0
        self._son_kilit = None
        self._gosterilen_kare = None
        self._yer_tutucu = None
        self._durum_onbellek = None
        self._tepsi_rengi = None
        self._tepsi_bildirildi = False
        self._kenar = KenarIsigi()

        self._arayuz_kur()
        self._tepsi_kur()
        self.protocol("WM_DELETE_WINDOW", self._pencere_kapat)
        self.after(60, self._dongu)

        # Koruma her zaman kapalı başlar; kullanıcı butonla ya da tepsiden açar.
        if gizli:
            self.withdraw()

    # ------------------------------------------------------------ arayüz
    def _arayuz_kur(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0, minsize=390)
        self.grid_rowconfigure(1, weight=1)

        # Başlık
        ust = ctk.CTkFrame(self, fg_color="transparent")
        ust.grid(row=0, column=0, columnspan=2, sticky="ew", padx=24, pady=(14, 10))
        self._baslik_ikon = ctk.CTkImage(kilit_ikonu(MAVI), size=(30, 30))
        ctk.CTkLabel(ust, text="", image=self._baslik_ikon).pack(side="left")
        metin = ctk.CTkFrame(ust, fg_color="transparent")
        metin.pack(side="left", padx=12)
        ctk.CTkLabel(metin, text="Ekran Kilit", text_color=YAZI,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(metin, text="Sen yokken biri bilgisayarına dokunursa ekranı kilitler",
                     text_color=SOLUK, font=ctk.CTkFont(size=13)).pack(anchor="w")

        # Sol: kamera + kayıtlar
        sol = ctk.CTkFrame(self, fg_color="transparent")
        sol.grid(row=1, column=0, sticky="nsew", padx=(24, 12), pady=(0, 18))
        sol.grid_columnconfigure(0, weight=1)
        sol.grid_rowconfigure(1, weight=1)

        kamera_kart = kart(sol)
        kamera_kart.grid(row=0, column=0, sticky="ew")
        kb = ctk.CTkFrame(kamera_kart, fg_color="transparent")
        kb.pack(fill="x", padx=18, pady=(14, 8))
        ctk.CTkLabel(kb, text="Kamera", text_color=YAZI,
                     font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        self.goster_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(kb, text="Görüntüyü göster", variable=self.goster_var,
                      text_color=SOLUK, progress_color=MAVI).pack(side="right")

        self._bos_resim = ctk.CTkImage(Image.new("RGB", ONIZLEME, "#0b0d11"), size=ONIZLEME)
        self.onizleme = ctk.CTkLabel(kamera_kart, text="", image=self._bos_resim,
                                     compound="center", text_color=SOLUK,
                                     font=ctk.CTkFont(size=14))
        self.onizleme.pack(padx=18, pady=(0, 10))
        self.skor = ctk.CTkLabel(kamera_kart, text="", text_color=YAZI,
                                 font=ctk.CTkFont(size=18, weight="bold"))
        self.skor.pack()
        self.skor_ipucu = ctk.CTkLabel(
            kamera_kart, text_color=SOLUK, font=ctk.CTkFont(size=12),
            text="Yeşil çerçeve: kayıtlı kişi   •   Kırmızı çerçeve: tanınmayan kişi")
        self.skor_ipucu.pack(pady=(0, 14))

        log_kart = kart(sol)
        log_kart.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        ctk.CTkLabel(log_kart, text="Olay Kaydı", text_color=YAZI,
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=18, pady=(14, 6))
        self.log_kutu = ctk.CTkTextbox(log_kart, fg_color="#0b0d11", text_color="#c7cdd6",
                                       font=ctk.CTkFont(family="Consolas", size=12),
                                       corner_radius=10, height=90)
        self.log_kutu.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        self.log_kutu.configure(state="disabled")
        self._eski_loglari_yukle()

        # Sağ: durum + kontroller + ayarlar
        sag = ctk.CTkFrame(self, fg_color="transparent")
        sag.grid(row=1, column=1, sticky="nsew", padx=(12, 24), pady=(0, 18))

        self.durum_kart = ctk.CTkFrame(sag, corner_radius=16, fg_color=DURUMLAR["kapali"][0])
        self.durum_kart.pack(fill="x")
        self.durum_baslik = ctk.CTkLabel(self.durum_kart, text="", text_color="white",
                                         font=ctk.CTkFont(size=26, weight="bold"))
        self.durum_baslik.pack(anchor="w", padx=22, pady=(20, 0))
        self.durum_alt = ctk.CTkLabel(self.durum_kart, text="", text_color="#f3f4f6",
                                      font=ctk.CTkFont(size=13), wraplength=300, justify="left")
        self.durum_alt.pack(anchor="w", padx=22)
        self.durum_cubuk = ctk.CTkProgressBar(self.durum_kart, height=8, corner_radius=4,
                                              fg_color="#1f2229",
                                              progress_color="white")
        self.durum_cubuk.pack(fill="x", padx=22, pady=(14, 4))
        self.durum_cubuk.set(0)
        self.durum_sayac = ctk.CTkLabel(self.durum_kart, text="", text_color="#f3f4f6",
                                        font=ctk.CTkFont(size=12))
        self.durum_sayac.pack(anchor="w", padx=22, pady=(0, 16))

        self.baslat_btn = ctk.CTkButton(sag, text="Korumayı Başlat", height=50, corner_radius=12,
                                        font=ctk.CTkFont(size=16, weight="bold"),
                                        fg_color=MAVI_KOYU, hover_color="#1d4ed8",
                                        command=self._baslat_durdur)
        self.baslat_btn.pack(fill="x", pady=(14, 6))
        self.bilgi = ctk.CTkLabel(sag, text="", text_color=SOLUK, justify="left",
                                  font=ctk.CTkFont(size=12))
        self.bilgi.pack(anchor="w", padx=4)

        # Sekmeler: Kişiler / Ayarlar
        sekmeler = ctk.CTkTabview(sag, fg_color=KART, border_width=1, border_color=KART_KENAR,
                                  corner_radius=14, segmented_button_fg_color=KART_KENAR,
                                  segmented_button_selected_color=MAVI_KOYU,
                                  segmented_button_selected_hover_color="#1d4ed8",
                                  segmented_button_unselected_color=KART_KENAR,
                                  segmented_button_unselected_hover_color="#30353f",
                                  text_color=YAZI)
        sekmeler.pack(fill="both", expand=True, pady=(6, 0))
        kisi_sekme = sekmeler.add("Kişiler")
        ayar_kart = sekmeler.add("Ayarlar")
        sekmeler.set("Kişiler")
        self.sekmeler = sekmeler

        # --- Kişiler sekmesi
        self.yeni_kisi_btn = ctk.CTkButton(kisi_sekme, text="+  Yeni Kişi Ekle", height=40,
                                           corner_radius=10, font=ctk.CTkFont(size=14, weight="bold"),
                                           fg_color="transparent", border_width=2,
                                           border_color=MAVI, hover_color="#172036",
                                           text_color=YAZI, command=self._yeni_kisi)
        self.yeni_kisi_btn.pack(fill="x", padx=8, pady=(4, 8))
        self.kisi_liste = ctk.CTkScrollableFrame(kisi_sekme, fg_color="transparent")
        self.kisi_liste.pack(fill="both", expand=True, padx=2)
        ctk.CTkLabel(kisi_sekme, text_color=SOLUK, font=ctk.CTkFont(size=11), justify="left",
                     text="Yenile: kişinin kaydını baştan alır").pack(anchor="w", padx=8, pady=(4, 2))
        self._kisi_butonlari = []
        self._kisiler = []
        self._kisi_listesini_yenile()

        # --- Ayarlar sekmesi
        self._kaydirici(ayar_kart, "Bekleme süresi", "sure", 3, 60, lambda v: f"{v:.0f} sn",
                        "Yüzün kaybolduktan sonra korumanın devreye girmesi")
        self._kaydirici(ayar_kart, "Gereken benzerlik", "min_benzerlik", 20, 90,
                        lambda v: f"%{v:.0f}",
                        "Kayıtlı kişiyi tanımıyorsa azalt, yabancıyı tanıyorsa artır")

        self.kenar_var = ctk.BooleanVar(value=bool(self.ayar["kenar_isigi"]))
        self.kenar_var = ctk.BooleanVar(value=bool(self.ayar["kenar_isigi"]))
        ctk.CTkSwitch(ayar_kart, text="Ekran kenarı ışığı (yeşil / kırmızı)",
                      variable=self.kenar_var, text_color=YAZI, progress_color=MAVI,
                      command=self._kenar_degisti).pack(anchor="w", padx=18, pady=(10, 0))

        self.yazi_var = ctk.BooleanVar(value=bool(self.ayar["durum_yazisi"]))
        ctk.CTkSwitch(ayar_kart, text="Ekranın altında durum yazısı",
                      variable=self.yazi_var, text_color=YAZI, progress_color=MAVI,
                      command=self._yazi_degisti).pack(anchor="w", padx=18, pady=(8, 0))

        self.herhangi_var = ctk.BooleanVar(value=bool(self.ayar["herhangi_yuz"]))
        ctk.CTkSwitch(ayar_kart, text="Herhangi bir yüz yeterli (tanıma yapma)",
                      variable=self.herhangi_var, text_color=YAZI, progress_color=MAVI,
                      command=self._herhangi_degisti).pack(anchor="w", padx=18, pady=(8, 0))

        self.acilis_var = ctk.BooleanVar(value=acilista_mi())
        ctk.CTkSwitch(ayar_kart, text="Windows açılışında başlat",
                      variable=self.acilis_var, text_color=YAZI, progress_color=MAVI,
                      command=self._acilis_degisti).pack(anchor="w", padx=18, pady=(8, 0))

        ks = ctk.CTkFrame(ayar_kart, fg_color="transparent")
        ks.pack(fill="x", padx=18, pady=(8, 6))
        ctk.CTkLabel(ks, text="Kamera", text_color=YAZI).pack(side="left")
        self.kamera_menu = ctk.CTkOptionMenu(ks, values=["0", "1", "2", "3"], width=80,
                                             fg_color=KART_KENAR, button_color=KART_KENAR,
                                             command=self._kamera_degisti)
        self.kamera_menu.set(str(self.ayar["kamera"]))
        self.kamera_menu.pack(side="right")

    # ------------------------------------------------------------ kişiler
    def _kisi_listesini_yenile(self):
        for c in self.kisi_liste.winfo_children():
            c.destroy()
        self._kisi_butonlari = []
        self._kisiler = ek.kisileri_yukle()
        if not self._kisiler:
            ctk.CTkLabel(self.kisi_liste, text="Henüz kimse kayıtlı değil.\n"
                                               "“Yeni Kişi Ekle” ile kendi yüzünü kaydet.",
                         text_color=SOLUK, justify="center").pack(pady=24)
            return
        for k in self._kisiler:
            satir = ctk.CTkFrame(self.kisi_liste, fg_color="#20242c", corner_radius=10)
            satir.pack(fill="x", pady=3, padx=2)
            satir.grid_columnconfigure((0, 1), weight=1, uniform="b")
            # Üst satır: ad ve örnek sayısı
            ctk.CTkLabel(satir, text=k["ad"], text_color=YAZI, anchor="w",
                         font=ctk.CTkFont(size=14, weight="bold")).grid(
                row=0, column=0, sticky="w", padx=12, pady=(8, 0))
            ctk.CTkLabel(satir, text=f"{k.get('ornek', 0)} örnek", text_color=SOLUK, anchor="e",
                         font=ctk.CTkFont(size=11)).grid(row=0, column=1, sticky="e", padx=12, pady=(8, 0))
            # Alt satır: butonlar
            kucuk = dict(height=30, width=10, corner_radius=8, font=ctk.CTkFont(size=12),
                         text_color_disabled=SOLUK)
            yenile = ctk.CTkButton(satir, text="Yenile", fg_color=KART_KENAR,
                                   hover_color="#30353f", text_color=YAZI,
                                   command=lambda k=k: self._kisi_yenile(k), **kucuk)
            yenile.grid(row=1, column=0, sticky="ew", padx=(10, 3), pady=(6, 10))
            sil = ctk.CTkButton(satir, text="Sil", fg_color="#3a1d1f",
                                hover_color=KIRMIZI_KOYU, text_color="#fca5a5",
                                command=lambda k=k: self._kisi_sil(k), **kucuk)
            sil.grid(row=1, column=1, sticky="ew", padx=(3, 10), pady=(6, 10))
            self._kisi_butonlari += [sil, yenile]

    def _yeni_kisi(self):
        if self.kayit:
            self.kayit.durdur()
            return
        diyalog = ctk.CTkInputDialog(title="Yeni Kişi", text="Eklenecek kişinin adı:",
                                     fg_color=KART, button_fg_color=MAVI_KOYU,
                                     entry_fg_color="#0b0d11", entry_border_color=KART_KENAR)
        ad = (diyalog.get_input() or "").strip()[:30]
        if not ad:
            return
        if any(k["ad"].lower() == ad.lower() for k in self._kisiler):
            messagebox.showinfo("Yeni Kişi", f"“{ad}” zaten kayıtlı. Kaydını baştan almak için "
                                "listede “Yenile”ye bas.", parent=self)
            return
        self._kayit_tikla(None, ad)

    def _kisi_yenile(self, k):
        if messagebox.askyesno("Kaydı yenile",
                               f"{k['ad']} adlı kişinin kaydı baştan alınacak.\n"
                               "Devam edilsin mi?", parent=self):
            self._kayit_tikla(k["id"], k["ad"])

    def _kisi_sil(self, k):
        if not messagebox.askyesno("Kişiyi sil",
                                   f"{k['ad']} adlı kişinin yüz kaydı silinsin mi?\n"
                                   "Bu işlem geri alınamaz.", icon="warning", parent=self):
            return
        ek.kisi_sil(k["id"])
        self._log_ekle(ek.log_yaz(f"{k['ad']} adlı kişinin kaydı silindi."))
        self._kisi_listesini_yenile()
        self._yeniden_baslat()  # koruma açıksa yeni listeyle devam etsin

    def _kaydirici(self, ust, baslik, anahtar, bas, son, bicim, ipucu):
        f = ctk.CTkFrame(ust, fg_color="transparent")
        f.pack(fill="x", padx=12, pady=(6, 0))
        f.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(f, text=baslik, text_color=YAZI).grid(row=0, column=0, sticky="w")
        deger = ctk.CTkLabel(f, text=bicim(self.ayar[anahtar]), text_color=MAVI,
                             font=ctk.CTkFont(weight="bold"))
        deger.grid(row=0, column=1, sticky="e")

        def degisti(v):
            v = round(v)
            self.ayar[anahtar] = v
            deger.configure(text=bicim(v))
            ek.ayar_kaydet(self.ayar)

        s = ctk.CTkSlider(f, from_=bas, to=son, number_of_steps=son - bas,
                          button_color=MAVI, progress_color=MAVI, command=degisti)
        s.set(self.ayar[anahtar])
        s.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        ctk.CTkLabel(f, text=ipucu, text_color=SOLUK, font=ctk.CTkFont(size=11)).grid(
            row=2, column=0, columnspan=2, sticky="w")

    def _eski_loglari_yukle(self):
        try:
            with open(ek.LOG, encoding="utf-8") as f:
                satirlar = f.readlines()[-30:]
        except OSError:
            return
        for s in satirlar:
            self._log_ekle(s.rstrip("\n"))

    def _log_ekle(self, satir):
        self.log_kutu.configure(state="normal")
        self.log_kutu.insert("end", satir + "\n")
        self.log_kutu.see("end")
        self.log_kutu.configure(state="disabled")

    # ------------------------------------------------------------ tepsi
    def _tepsi_kur(self):
        def koy(eylem):
            return lambda: self.olaylar.put(("tepsi", eylem))

        menu = pystray.Menu(
            pystray.MenuItem("Göster", koy("goster"), default=True),
            pystray.MenuItem(lambda _: "Korumayı Durdur" if self.motor else "Korumayı Başlat",
                             koy("baslat_durdur")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Çıkış", koy("cikis")),
        )
        self.tepsi = pystray.Icon("EkranKilit", kilit_ikonu(DURUMLAR["kapali"][0]),
                                  "Ekran Kilit", menu)
        self.tepsi.run_detached()

    # ------------------------------------------------------------ eylemler
    def _cb(self, tip, deger):
        self.olaylar.put((tip, deger))

    def korumayi_baslat(self):
        if self.motor or self.kayit:
            return
        self.motor = ek.Motor(self.ayar, self._cb, ciz=True)
        self.motor.start()

    def korumayi_durdur(self, sonra=None):
        if self.motor:
            self._durunca = sonra
            self.motor.durdur()
        elif sonra:
            sonra()

    def _yeniden_baslat(self):
        if self.motor:
            self.korumayi_durdur(sonra=self.korumayi_baslat)

    def _baslat_durdur(self):
        if self.motor:
            self.korumayi_durdur()
        else:
            self.korumayi_baslat()

    def _kayit_tikla(self, kisi_id, ad):
        if self.kayit:
            return
        baslat = lambda: self._kayit_baslat(kisi_id, ad)  # noqa: E731
        if self.motor:
            self._kayit_sonra_baslat = True
            self.korumayi_durdur(sonra=baslat)
        else:
            baslat()

    def _kayit_baslat(self, kisi_id, ad):
        self.goster_var.set(True)
        self._log_ekle(ek.log_yaz(f"{ad}: yüz kaydı başladı."))
        self.kayit = ek.YuzKayit(self.ayar["kamera"], self._cb, kisi_id=kisi_id, ad=ad)
        self.kayit.start()

    def _kenar_degisti(self):
        self.ayar["kenar_isigi"] = bool(self.kenar_var.get())
        ek.ayar_kaydet(self.ayar)

    def _yazi_degisti(self):
        self.ayar["durum_yazisi"] = bool(self.yazi_var.get())
        ek.ayar_kaydet(self.ayar)

    def _herhangi_degisti(self):
        self.ayar["herhangi_yuz"] = bool(self.herhangi_var.get())
        ek.ayar_kaydet(self.ayar)
        self._yeniden_baslat()

    def _kamera_degisti(self, secim):
        self.ayar["kamera"] = int(secim)
        ek.ayar_kaydet(self.ayar)
        self._yeniden_baslat()

    def _acilis_degisti(self):
        try:
            acilis_ayarla(bool(self.acilis_var.get()))
            self._log_ekle(ek.log_yaz(
                "Windows açılışında başlatma " + ("açıldı." if self.acilis_var.get() else "kapatıldı.")))
        except OSError as e:
            self.acilis_var.set(acilista_mi())
            self._log_ekle(ek.log_yaz(f"Açılış ayarı değiştirilemedi: {e}"))

    def _pencere_kapat(self):
        if self.motor:
            self.withdraw()
            if not self._tepsi_bildirildi:
                self._tepsi_bildirildi = True
                try:
                    self.tepsi.notify("Koruma arka planda çalışmaya devam ediyor. "
                                      "Açmak için tepsideki kilit simgesine tıkla.", "Ekran Kilit")
                except Exception:  # noqa: BLE001
                    pass
        else:
            self._cik()

    def _goster(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _cik(self):
        self._kenar.kapat()
        for is_ in (self.motor, self.kayit):
            if is_:
                is_.durdur()
                is_.join(timeout=3)
        try:
            self.tepsi.stop()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()

    # ------------------------------------------------------------ döngü
    def _dongu(self):
        try:
            while True:
                tip, deger = self.olaylar.get_nowait()
                self._olay(tip, deger)
        except queue.Empty:
            pass
        self._ekrani_guncelle()
        self.after(60, self._dongu)

    def _olay(self, tip, deger):
        if tip == "log":
            self._log_ekle(deger)
        elif tip == "kilitlendi":
            self._kilit_sayisi += 1
            self._son_kilit = deger
        elif tip == "durdu":
            if deger is self.motor:
                self.motor = None
                sonra, self._durunca = self._durunca, None
                if sonra:
                    sonra()
        elif tip == "kayit_bitti":
            basarili, mesaj = deger
            self.kayit = None
            self._log_ekle(mesaj)
            self._kisi_listesini_yenile()
            if self._kayit_sonra_baslat:
                self._kayit_sonra_baslat = False
                self.korumayi_baslat()
        elif tip == "tepsi":
            if deger == "goster":
                self._goster()
            elif deger == "baslat_durdur":
                self._baslat_durdur()
            elif deger == "cikis":
                self._cik()

    def _ekrani_guncelle(self):
        kaynak = self.kayit or self.motor

        # Kamera önizlemesi
        kare = kaynak.son_kare() if (kaynak and self.goster_var.get()) else None
        if kare is None:
            if not kaynak:
                yazi = "Koruma kapalı — kamera kullanılmıyor"
            elif not self.goster_var.get():
                yazi = "Görüntü gizli (koruma çalışıyor)"
            else:
                yazi = "Kamera açılıyor..."
            if self._yer_tutucu != yazi:
                self.onizleme.configure(image=self._bos_resim, text=yazi)
                self._yer_tutucu = yazi
                self._gosterilen_kare = None
        elif (id(kaynak), kaynak.kare_no) != self._gosterilen_kare:
            self._gosterilen_kare = (id(kaynak), kaynak.kare_no)
            self._yer_tutucu = None
            rgb = cv2.cvtColor(kare, cv2.COLOR_BGR2RGB)  # motor zaten aynalayıp yazıyı çizdi
            resim = ctk.CTkImage(Image.fromarray(rgb), size=ONIZLEME)
            self.onizleme.configure(image=resim, text="")
            self.onizleme._son_resim = resim  # referansı tut

        # Benzerlik (100 üzerinden, büyük ve okunur)
        skor, skor_renk = "", YAZI
        if self.motor and not self.kayit:
            b = self.motor.durum.get("benzerlik")
            kisi = self.motor.durum.get("kisi")
            gereken = float(self.ayar["min_benzerlik"])
            if self.ayar["herhangi_yuz"] or not self._kisiler:
                skor = "Tanıma kapalı — herhangi bir yüz yeterli"
            elif b is None:
                skor, skor_renk = "Yüz bulunamadı", SOLUK
            elif b >= gereken:
                skor = f"Tanındı: {kisi}  •  Benzerlik %{b:.0f}  (gereken %{gereken:.0f})"
                skor_renk = "#4ade80"
            else:
                skor = f"Tanınmadı  •  En yakın: {kisi} %{b:.0f}  (gereken %{gereken:.0f})"
                skor_renk = "#f87171"
        if (skor, skor_renk) != (self.skor.cget("text"), self.skor.cget("text_color")):
            self.skor.configure(text=skor, text_color=skor_renk)
            self.skor_ipucu.configure(
                text="Benzerlik gerekenden yüksekse tanır — 100'e ne kadar yakınsa o kadar emin"
                if "%" in skor else
                "Yeşil çerçeve: kayıtlı kişi   •   Kırmızı çerçeve: tanınmayan kişi")

        # Ekran üstü gösterge: kenar ışığı (yeşil/kırmızı) ve alt ortada durum yazısı
        kenar_renk, ekran_yazi = None, None
        if self.motor and not self.kayit:
            d = self.motor.durum
            if d["durum"] == "aktif":
                kenar_renk, ekran_yazi = KENAR_KIRMIZI, "Koruma Açık"
            elif d["durum"] == "guvende":
                if d["yok_sure"] < 1:
                    kenar_renk = KENAR_YESIL
                else:
                    ekran_yazi = "Korumaya Geçiliyor..."
        if not self.ayar["kenar_isigi"]:
            kenar_renk = None
        if not self.ayar["durum_yazisi"]:
            ekran_yazi = None
        try:
            self._kenar.goster(kenar_renk, ekran_yazi)
        except OSError:
            # pencere oluşturulamazsa sessizce kapat
            self.ayar["kenar_isigi"] = self.ayar["durum_yazisi"] = False

        # Durum kartı
        if self.kayit:
            anahtar = "kayit"
            n = self.kayit.ornek_sayisi
            oran = n / self.kayit.hedef
            sayac = f"{self.kayit.ad}  •  Örnek: {n} / {self.kayit.hedef}"
            alt = DURUMLAR[anahtar][2]
        elif self.motor:
            d = self.motor.durum
            anahtar = d["durum"]
            sure = float(self.ayar["sure"])
            yok = d["yok_sure"]
            alt = DURUMLAR.get(anahtar, DURUMLAR["kapali"])[2]
            if anahtar in ("guvende", "aktif"):
                oran = min(yok / sure, 1.0)
                sayac = f"Yüz görünmüyor: {yok:.0f} sn / {sure:.0f} sn"
                if anahtar == "guvende" and yok >= 1:
                    alt = f"{sure - yok:.0f} sn sonra koruma devreye girer"
            else:
                oran, sayac = 0.0, ""
        else:
            anahtar, oran, sayac = "kapali", 0.0, ""
            alt = DURUMLAR["kapali"][2]

        renk, baslik, _ = DURUMLAR.get(anahtar, DURUMLAR["kapali"])
        yeni = (renk, baslik, alt, round(oran, 2), sayac)
        if yeni != self._durum_onbellek:
            self._durum_onbellek = yeni
            self.durum_kart.configure(fg_color=renk)
            self.durum_baslik.configure(text=baslik)
            self.durum_alt.configure(text=alt)
            self.durum_cubuk.set(oran)
            self.durum_sayac.configure(text=sayac)
            if renk != self._tepsi_rengi:
                self._tepsi_rengi = renk
                self.tepsi.icon = kilit_ikonu(renk)
                self.tepsi.title = f"Ekran Kilit — {baslik.capitalize()}"

        # Butonlar
        if self.motor:
            self.baslat_btn.configure(text="Korumayı Durdur", fg_color=KIRMIZI_KOYU,
                                      hover_color="#b91c1c",
                                      state="disabled" if self._durunca else "normal")
        else:
            self.baslat_btn.configure(text="Korumayı Başlat", fg_color=MAVI_KOYU,
                                      hover_color="#1d4ed8",
                                      state="disabled" if self.kayit else "normal")
        # Kişi butonları: kayıt sürerken kilitli, "Yeni Kişi" butonu iptale dönüşür
        btn = (bool(self.kayit), len(self._kisi_butonlari))
        if btn != getattr(self, "_btn_onbellek", None):
            self._btn_onbellek = btn
            durum = "disabled" if self.kayit else "normal"
            for b in self._kisi_butonlari:
                b.configure(state=durum)
            if self.kayit:
                self.yeni_kisi_btn.configure(text="Kaydı İptal Et", border_color=KIRMIZI)
            else:
                self.yeni_kisi_btn.configure(text="+  Yeni Kişi Ekle", border_color=MAVI)

        # Bilgi satırı
        if self._kisiler:
            model = f"{len(self._kisiler)} kişi kayıtlı: " + ", ".join(k["ad"] for k in self._kisiler)
            if len(model) > 48:
                model = model[:46] + "…"
        else:
            model = "Kayıtlı kişi yok — Kişiler sekmesinden ekle"
        kilit = f"Bu oturumda {self._kilit_sayisi} kez kilitlendi"
        if self._son_kilit:
            kilit += f" (son: {self._son_kilit})"
        bilgi = f"{model}\n{kilit}"
        if self.bilgi.cget("text") != bilgi:
            self.bilgi.configure(text=bilgi)


def main():
    uygulama = Uygulama(gizli="--gizli" in sys.argv)
    uygulama.mainloop()


if __name__ == "__main__":
    main()
