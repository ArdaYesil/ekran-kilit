"""Ekranın kenarlarında hafif, renkli bir parıltı gösterir.

Tıklamalar pencerenin içinden geçer, odak almaz, görev çubuğunda görünmez.
Kenardan içeri doğru yumuşakça kaybolan (piksel bazında saydam) bir ışık çizer.
"""
import ctypes
from ctypes import wintypes

import numpy as np

# Ayrı DLL nesneleri: ekran_kilit.py'deki argtypes tanımlarıyla çakışmasın
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_WS_POPUP = 0x80000000
_WS_EX = (0x00080000    # LAYERED
          | 0x00000020  # TRANSPARENT (tıklamalar geçer)
          | 0x00000008  # TOPMOST
          | 0x00000080  # TOOLWINDOW (görev çubuğunda yok)
          | 0x08000000)  # NOACTIVATE
_ULW_ALPHA = 2
_SW_HIDE, _SW_SHOWNOACTIVATE = 0, 4
_SWP = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
_HWND_TOPMOST = wintypes.HWND(-1)


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


_user32.CreateWindowExW.restype = wintypes.HWND
_user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
_user32.UpdateLayeredWindow.restype = wintypes.BOOL
_user32.UpdateLayeredWindow.argtypes = [
    wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
    wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.DWORD,
    ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD]
_user32.GetDC.restype = wintypes.HDC
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.DestroyWindow.argtypes = [wintypes.HWND]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.UINT]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP
_gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(_BITMAPINFO), wintypes.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [wintypes.HDC]

KIRMIZI = (239, 68, 68)
YESIL = (34, 197, 94)


class KenarIsigi:
    """goster((r, g, b)) ile ışığı yakar / rengini değiştirir, gizle() ile söndürür."""

    def __init__(self, kalinlik_orani=0.035, en_fazla_alfa=110):
        self.kalinlik_orani = kalinlik_orani  # ekranın kısa kenarına göre ışık genişliği
        self.en_fazla_alfa = en_fazla_alfa    # 0-255; düşük = daha hafif
        self.hwnd = None
        self.renk = None
        self._bitmapler = {}  # renk -> (memdc, hbitmap, eski_nesne)

    def _olustur(self):
        self.gen = _user32.GetSystemMetrics(0)
        self.yuk = _user32.GetSystemMetrics(1)
        # Hazır "Static" sınıfı yeterli: içeriği UpdateLayeredWindow ile çiziyoruz
        self.hwnd = _user32.CreateWindowExW(_WS_EX, "Static", "EkranKilitKenarIsigi", _WS_POPUP,
                                            0, 0, self.gen, self.yuk, None, None, None, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

    def _bitmap(self, renk):
        if renk in self._bitmapler:
            return self._bitmapler[renk][0]
        g, y = self.gen, self.yuk
        kalinlik = max(12, int(min(g, y) * self.kalinlik_orani))
        dx = np.minimum(np.arange(g), g - 1 - np.arange(g))
        dy = np.minimum(np.arange(y), y - 1 - np.arange(y))
        mesafe = np.minimum(dy[:, None], dx[None, :]).astype(np.float32)
        alfa = (np.clip(1.0 - mesafe / kalinlik, 0.0, 1.0) ** 2) * self.en_fazla_alfa
        r, gr, b = renk
        bgra = np.empty((y, g, 4), np.uint8)  # Windows "önceden çarpılmış" BGRA ister
        bgra[..., 0] = alfa * b / 255
        bgra[..., 1] = alfa * gr / 255
        bgra[..., 2] = alfa * r / 255
        bgra[..., 3] = alfa

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = g
        bmi.bmiHeader.biHeight = -y  # yukarıdan aşağı
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        ekran = _user32.GetDC(None)
        mem = _gdi32.CreateCompatibleDC(ekran)
        _user32.ReleaseDC(None, ekran)
        bitler = ctypes.c_void_p()
        hbm = _gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bitler), None, 0)
        ctypes.memmove(bitler, np.ascontiguousarray(bgra).ctypes.data, g * y * 4)
        eski = _gdi32.SelectObject(mem, hbm)
        self._bitmapler[renk] = (mem, hbm, eski)
        return mem

    def goster(self, renk):
        if renk is None:
            self.gizle()
            return
        if renk == self.renk:
            return
        if self.hwnd is None:
            self._olustur()
        mem = self._bitmap(renk)
        ekran = _user32.GetDC(None)
        _user32.UpdateLayeredWindow(
            self.hwnd, ekran, ctypes.byref(wintypes.POINT(0, 0)),
            ctypes.byref(wintypes.SIZE(self.gen, self.yuk)), mem,
            ctypes.byref(wintypes.POINT(0, 0)), 0,
            ctypes.byref(_BLENDFUNCTION(0, 0, 255, 1)), _ULW_ALPHA)
        _user32.ReleaseDC(None, ekran)
        _user32.ShowWindow(self.hwnd, _SW_SHOWNOACTIVATE)
        _user32.SetWindowPos(self.hwnd, _HWND_TOPMOST, 0, 0, 0, 0, _SWP)
        self.renk = renk

    def gizle(self):
        if self.hwnd is not None and self.renk is not None:
            _user32.ShowWindow(self.hwnd, _SW_HIDE)
        self.renk = None

    def kapat(self):
        self.gizle()
        for mem, hbm, eski in self._bitmapler.values():
            _gdi32.SelectObject(mem, eski)
            _gdi32.DeleteObject(hbm)
            _gdi32.DeleteDC(mem)
        self._bitmapler.clear()
        if self.hwnd is not None:
            _user32.DestroyWindow(self.hwnd)
            self.hwnd = None
