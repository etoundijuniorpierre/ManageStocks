"""La fenêtre : une vraie fenêtre Windows qui affiche une page locale avec WebView2.

WebView2 (le moteur d'Edge) fait partie de Windows 11 ; s'il manque, installation.py s'en occupe.
La page et le programme se parlent par messages : aucun port réseau n'est ouvert. Tout
passe par les fonctions de Windows, appelées avec ctypes ; les numéros de méthodes ci-dessous
sont ceux des interfaces publiques de WebView2 (WebView2.h).
"""
import collections
import ctypes as C
import os
import sys
import winreg
from ctypes import wintypes as W
from pathlib import Path

LRESULT = C.c_ssize_t
PROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
WM_APPEL, WM_FERMER = 0x8001, 0x8002
CLAIR, SOMBRE = 0xF7F2EE, 0x261B16                       # 0xBBVVRR, comme le fond de la page


class SansWebView2(RuntimeError):
    pass


class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]

    def __init__(self, t):
        super().__init__()
        C.windll.ole32.CLSIDFromString("{" + t + "}", C.byref(self))


class CLASSE(C.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("proc", PROC), ("cls", C.c_int), ("wnd", C.c_int), ("inst", W.HINSTANCE), ("icone", W.HANDLE), ("curseur", W.HANDLE),
                ("fond", W.HANDLE), ("menu", W.LPCWSTR), ("nom", W.LPCWSTR), ("petite", W.HANDLE)]


class MINMAX(C.Structure):
    _fields_ = [("r", W.POINT), ("taille", W.POINT), ("pos", W.POINT), ("mini", W.POINT), ("maxi", W.POINT)]


IUNKNOWN = "00000000-0000-0000-C000-000000000046"
RAPPELS = {"moteur": ("4E8A3389-C9D8-4BD2-B6B5-124FEE6CC14D", C.c_long), "vue": ("6C4819F3-C9B7-4260-8127-C9F5BDE7F68C", C.c_long), "script": ("49511172-CC67-4BCA-9923-137112F4C4CC", C.c_long),
           "photo": ("697E05E9-3D8F-45FA-96F4-8FFE1EDEDAF5", C.c_long), "navigation": ("9ADBE429-F36D-432B-9DDC-F8881FBD76E3", C.c_void_p), "arrivee": ("D33A35BF-1C49-4F98-93AB-006E0533FE1C", C.c_void_p),
           "message": ("57213F19-00E6-49FA-8E07-898EA01ECBD2", C.c_void_p), "nouvelle": ("D4C185FE-C81C-4989-97AF-2D3FA7AB5651", C.c_void_p)}
_vivants = []                                            # objets donnés à Windows : à garder en mémoire


def appeler(obj, n, types, *args):
    """Appelle la méthode n d'un objet COM."""
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    r = C.WINFUNCTYPE(C.c_long, C.c_void_p, *types)(table[n])(obj, *args)
    if r < 0:
        raise OSError(f"Erreur Windows {r & 0xFFFFFFFF:#010x} (méthode {n})")
    return r


def liberer(obj):
    if obj:
        C.WINFUNCTYPE(W.ULONG, C.c_void_p)(C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents[2])(obj)


def rappel(genre, f):
    """Objet COM minimal : Windows appelle f(a, b)."""
    iid_genre, premier = RAPPELS[genre]
    acceptes = bytes(GUID(IUNKNOWN)), bytes(GUID(iid_genre))

    def demander(moi, iid, p):
        ok = C.string_at(iid, 16) in acceptes
        C.c_void_p.from_address(p).value = moi if ok else None
        return 0 if ok else 0x80004002 - (1 << 32)

    def appel(moi, a, b):
        f(a, b)
        return 0
    fs = (C.WINFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p, C.c_void_p)(demander), C.WINFUNCTYPE(W.ULONG, C.c_void_p)(lambda m: 2), C.WINFUNCTYPE(W.ULONG, C.c_void_p)(lambda m: 1),
          C.WINFUNCTYPE(C.c_long, C.c_void_p, premier, C.c_void_p)(appel))
    table = (C.c_void_p * 4)(*(C.cast(x, C.c_void_p) for x in fs))
    objet = (C.c_void_p * 1)(C.addressof(table))
    _vivants.append((fs, table, objet))
    return C.addressof(objet)


def _texte(obj, n):
    p = C.c_void_p()
    appeler(obj, n, [C.c_void_p], C.byref(p))
    try:
        return C.wstring_at(p.value) if p.value else ""
    finally:
        C.windll.ole32.CoTaskMemFree(p)


def _moteur():
    """Fonction de création fournie par le WebView2 installé dans Windows."""
    cle = r"SOFTWARE\Microsoft\EdgeUpdate\ClientState\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for racine in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(racine, cle, 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as k:
                d = winreg.QueryValueEx(k, "EBWebView")[0]
            dll = C.WinDLL(os.path.join(d, "EBWebView", "x64", "EmbeddedBrowserWebView.dll"), winmode=8)
            f = dll.CreateWebViewEnvironmentWithOptionsInternal
            f.argtypes, f.restype = [C.c_bool, C.c_int, W.LPCWSTR, C.c_void_p, C.c_void_p], C.c_long
            return f
        except (OSError, AttributeError):
            continue
    raise SansWebView2("Cette application utilise WebView2, le composant d'affichage de Microsoft Edge, absent de cet ordinateur. Installez « WebView2 Runtime » depuis le site de Microsoft, puis relancez.")


def moteur_present():
    try:
        return bool(_moteur())
    except SansWebView2:
        return False


def sombre():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return not winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
    except OSError:
        return False


class Fenetre:
    """recevoir(texte) est appelé pour chaque message de la page ; demander_fermeture() rend True si l'on peut fermer."""

    def __init__(self, titre, page, donnees, recevoir, demander_fermeture=lambda: True, icone=None, taille=(1180, 780)):
        self.titre, self.source, self.donnees, self.recevoir, self.demander, self.icone, self.taille = titre, page, str(donnees), recevoir, demander_fermeture, icone, taille
        self.h = self.vue = self.page = None
        self.prete, self.erreur, self.file = False, None, collections.deque()

    # ---------- appelables depuis n'importe quel fil ----------
    def faire(self, f):
        """Exécute f dans le fil de la fenêtre."""
        self.file.append(f)
        if self.h:
            C.windll.user32.PostMessageW(self.h, WM_APPEL, 0, 0)

    def dire(self, texte):
        self.faire(lambda: self.page and appeler(self.page, 33, [W.LPCWSTR], texte))

    def fermer(self):
        if self.h:
            C.windll.user32.PostMessageW(self.h, WM_FERMER, 0, 0)

    def script(self, js, retour=lambda r: None):
        """Pour les essais automatiques."""
        self.faire(lambda: self.page and appeler(self.page, 29, [W.LPCWSTR, C.c_void_p], js, rappel("script", lambda e, r: retour(C.wstring_at(r) if r else ""))))

    def photo(self, chemin, retour=lambda: None):
        """Enregistre l'image de la page, pour les essais."""
        def f():
            flux = C.c_void_p()
            C.oledll.shlwapi.SHCreateStreamOnFileEx(str(chemin), 0x1001, 0x80, True, None, C.byref(flux))

            def fini(e, _):
                liberer(flux)
                retour()
            appeler(self.page, 30, [C.c_int, C.c_void_p, C.c_void_p], 0, flux, rappel("photo", fini))
        self.faire(f)

    # ---------- fenêtre ----------
    def _teinte(self):
        s = C.c_int(sombre())
        C.windll.dwmapi.DwmSetWindowAttribute(W.HWND(self.h), 20, C.byref(s), 4)
        c = W.DWORD(SOMBRE if s.value else CLAIR)
        C.windll.dwmapi.DwmSetWindowAttribute(W.HWND(self.h), 35, C.byref(c), 4)

    def _ajuster(self):
        if self.vue:
            r = W.RECT()
            self.u.GetClientRect(self.h, C.byref(r))
            appeler(self.vue, 6, [W.RECT], r)

    def _proc(self, h, m, w, l):
        try:
            if m == WM_APPEL:
                while self.file:
                    self.file.popleft()()
                return 0
            if m == 0x0005:                              # taille
                self._ajuster()
                return 0
            if m == 0x0003 and self.vue:                 # position
                appeler(self.vue, 23, [])
                return 0
            if m == 0x0007 and self.vue:                 # focus
                appeler(self.vue, 12, [C.c_int], 0)
                return 0
            if m == 0x001A:                              # réglages de Windows : clair ou sombre
                self._teinte()
                return 0
            if m == 0x0014:                              # fond, avant que la page n'arrive
                r = W.RECT()
                self.u.GetClientRect(h, C.byref(r))
                b = C.windll.gdi32.CreateSolidBrush(SOMBRE if sombre() else CLAIR)
                self.u.FillRect(W.HDC(w), C.byref(r), W.HANDLE(b))
                C.windll.gdi32.DeleteObject(W.HANDLE(b))
                return 1
            if m == 0x0024:                              # taille minimale
                d = self.u.GetDpiForWindow(h) or 96
                x = MINMAX.from_address(l)
                x.mini.x, x.mini.y = 760 * d // 96, 540 * d // 96
                return 0
            if m == 0x02E0:                              # autre écran, autre échelle
                r = W.RECT.from_address(l)
                self.u.SetWindowPos(h, None, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x14)
                return 0
            if m == 0x0010:                              # croix
                if not self.prete or self.demander():
                    self.u.DestroyWindow(h)
                return 0
            if m == WM_FERMER:
                self.u.DestroyWindow(h)
                return 0
            if m == 0x0002:
                self.u.PostQuitMessage(0)
                return 0
        except OSError as e:
            self.erreur = self.erreur or e
        return self.u.DefWindowProcW(h, m, w, l)

    def _page_prete(self, vue):
        self.vue = vue
        appeler(vue, 1, [])                              # AddRef : la vue vit autant que la fenêtre
        self._ajuster()
        p = C.c_void_p()
        appeler(vue, 25, [C.c_void_p], C.byref(p))
        self.page = p.value
        s = C.c_void_p()
        appeler(self.page, 3, [C.c_void_p], C.byref(s))
        for n in (8, 10, 12, 14, 16):                    # pas de boîtes de dialogue web, de barre d'état, d'outils, de menus ni d'objets partagés
            appeler(s, n, [W.BOOL], False)
        liberer(s)
        j = C.c_int64()
        ecouter = lambda n, g, f: appeler(self.page, n, [C.c_void_p, C.c_void_p], rappel(g, f), C.byref(j))

        def navigation(_, a):                            # la page ne peut aller nulle part ailleurs
            u = _texte(a, 3)
            if self.prete or not (u.startswith("data:") or u == "about:blank"):
                appeler(a, 8, [W.BOOL], True)

        def arrivee(_, a):
            self.prete = True

        ecouter(7, "navigation", navigation)
        ecouter(15, "arrivee", arrivee)
        ecouter(34, "message", lambda _, a: self.recevoir(_texte(a, 5)))
        ecouter(44, "nouvelle", lambda _, a: appeler(a, 6, [W.BOOL], True))
        appeler(self.page, 6, [W.LPCWSTR], self.source)
        appeler(vue, 12, [C.c_int], 0)

    def ouvrir(self):
        """Affiche la fenêtre et rend la main à sa fermeture."""
        u = self.u = C.WinDLL("user32", use_last_error=True)
        try:
            u.SetProcessDpiAwarenessContext(W.HANDLE(-4))
        except AttributeError:
            pass
        C.windll.ole32.CoInitializeEx(None, 2)
        creer = _moteur()
        C.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Trieur.Application")
        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [W.HWND, W.UINT, W.WPARAM, W.LPARAM], LRESULT
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
        u.CreateWindowExW.restype = u.LoadCursorW.restype = u.LoadImageW.restype = W.HWND
        u.LoadCursorW.argtypes = [W.HINSTANCE, W.LPVOID]
        inst = C.windll.kernel32.GetModuleHandleW
        inst.restype = W.HMODULE
        inst = inst(None)
        ic = lambda n: u.LoadImageW(None, str(self.icone), 1, n, n, 0x10) if self.icone else None
        self._p = PROC(self._proc)
        c = CLASSE(C.sizeof(CLASSE), 0, self._p, 0, 0, inst, ic(256 if u.GetDpiForSystem() > 96 else 48), u.LoadCursorW(None, 32512), None, None, "TrieurFenetre", ic(16 * u.GetDpiForSystem() // 96))
        u.RegisterClassExW(C.byref(c))
        z = W.RECT()
        u.SystemParametersInfoW(0x30, 0, C.byref(z), 0)
        d = u.GetDpiForSystem()
        l, h = min(self.taille[0] * d // 96, z.right - z.left - 20), min(self.taille[1] * d // 96, z.bottom - z.top - 20)
        self.h = u.CreateWindowExW(0, "TrieurFenetre", self.titre, 0x02CF0000, z.left + (z.right - z.left - l) // 2, z.top + (z.bottom - z.top - h) // 2, l, h, None, None, inst, None)
        if not self.h:
            raise C.WinError(C.get_last_error())
        self._teinte()
        u.ShowWindow(self.h, 5)

        def echec(e):
            self.erreur = self.erreur or OSError(f"WebView2 ne démarre pas ({e & 0xFFFFFFFF:#010x}).")
            u.DestroyWindow(self.h)

        def moteur(e, m):
            if e < 0 or not m:
                return echec(e)
            appeler(m, 3, [W.HWND, C.c_void_p], self.h, rappel("vue", lambda k, v: self._page_prete(v) if k >= 0 and v else echec(k)))
        r = creer(True, 0, self.donnees, None, rappel("moteur", moteur))
        if r < 0:
            echec(r)
        m = W.MSG()
        while u.GetMessageW(C.byref(m), None, 0, 0) > 0:
            u.TranslateMessage(C.byref(m))
            u.DispatchMessageW(C.byref(m))
        if self.vue:
            appeler(self.vue, 24, [])
        self.h = None
        if self.erreur:
            raise self.erreur

    # ---------- fenêtres de choix de Windows ----------
    def choisir(self, titre, enregistrer=""):
        """Choix d'un dossier, ou d'un fichier à enregistrer. À appeler dans un autre fil. Rend le chemin ou ''."""
        import queue
        rep = queue.Queue()
        self.faire(lambda: rep.put(_dialogue(self.h, titre, enregistrer)))
        return rep.get()


def _creer(classe, interface):
    p = C.c_void_p()
    C.oledll.ole32.CoCreateInstance(C.byref(GUID(classe)), None, 1, C.byref(GUID(interface)), C.byref(p))
    return p


def _dialogue(h, titre, enregistrer):
    d = _creer("C0B4E2F3-BA21-4773-8DBA-335EC946EB8B" if enregistrer else "DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7", "42F85136-DB7E-439C-85F1-E4075D135FC8")
    try:
        o = W.DWORD()
        appeler(d, 10, [C.c_void_p], C.byref(o))
        appeler(d, 9, [W.DWORD], o.value | 0x40 | (0x2 if enregistrer else 0x20))     # vrais fichiers ; confirmer ou choisir un dossier
        appeler(d, 17, [W.LPCWSTR], titre)
        if enregistrer:
            appeler(d, 15, [W.LPCWSTR], enregistrer)
        i = C.c_void_p()
        try:
            appeler(d, 3, [W.HWND], h)
            appeler(d, 20, [C.c_void_p], C.byref(i))
        except OSError:
            return ""                                    # annulé
        p = C.c_void_p()
        appeler(i, 5, [C.c_int, C.c_void_p], 0x80058000 - (1 << 32), C.byref(p))
        t = C.wstring_at(p.value)
        C.windll.ole32.CoTaskMemFree(p)
        liberer(i)
        return t
    finally:
        liberer(d)


def raccourci(cible, icone=None, bureau=None):
    """Pose un raccourci sur le Bureau, à la demande de l'utilisateur."""
    C.windll.ole32.CoInitializeEx(None, 2)
    if bureau is None:
        p = C.c_void_p()
        C.oledll.shell32.SHGetKnownFolderPath(C.byref(GUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")), 0, None, C.byref(p))
        bureau = C.wstring_at(p.value)
        C.windll.ole32.CoTaskMemFree(p)
    s = _creer("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046")
    f = C.c_void_p()
    appeler(s, 20, [W.LPCWSTR], str(cible))
    appeler(s, 9, [W.LPCWSTR], str(Path(cible).parent))
    if icone:
        appeler(s, 17, [W.LPCWSTR, C.c_int], str(icone), 0)
    appeler(s, 0, [C.c_void_p, C.c_void_p], C.byref(GUID("0000010B-0000-0000-C000-000000000046")), C.byref(f))
    chemin = os.path.join(bureau, "Trieur.lnk")
    appeler(f, 6, [W.LPCWSTR, W.BOOL], chemin, True)
    liberer(f)
    liberer(s)
    return chemin


def seul(donnees):
    """Une seule fenêtre à la fois : montre celle qui est déjà ouverte et rend False."""
    import hashlib
    k, u = C.WinDLL("kernel32", use_last_error=True), C.windll.user32
    k.CreateMutexW.argtypes, k.CreateMutexW.restype = [C.c_void_p, W.BOOL, W.LPCWSTR], W.HANDLE
    nom = "Trieur-" + hashlib.blake2b(str(donnees).lower().encode(), digest_size=8).hexdigest()
    seul.verrou = k.CreateMutexW(None, False, nom)
    if C.get_last_error() != 183:
        return True
    u.FindWindowW.argtypes, u.FindWindowW.restype = [W.LPCWSTR, W.LPCWSTR], W.HWND
    h = u.FindWindowW("TrieurFenetre", None) or u.FindWindowW("#32770", "Trieur")      # ou la fenêtre d'installation
    if h:
        if u.IsIconic(W.HWND(h)):
            u.ShowWindow(W.HWND(h), 9)
        u.SetForegroundWindow(W.HWND(h))
    return False


def message(texte):
    C.windll.user32.MessageBoxW(None, texte, "Trieur", 0x40)


def https(hote, chemin, maxi=3_000_000):
    """Une lecture HTTPS avec les fonctions de Windows, pour la recherche facultative d'un titre."""
    d = C.WinDLL("winhttp", use_last_error=True)
    for f in (d.WinHttpOpen, d.WinHttpConnect, d.WinHttpOpenRequest):
        f.restype = C.c_void_p
    d.WinHttpOpen.argtypes = [W.LPCWSTR, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD]
    d.WinHttpConnect.argtypes = [C.c_void_p, W.LPCWSTR, W.WORD, W.DWORD]
    d.WinHttpOpenRequest.argtypes = [C.c_void_p] + [W.LPCWSTR] * 4 + [C.c_void_p, W.DWORD]
    d.WinHttpSetTimeouts.argtypes = [C.c_void_p] + [C.c_int] * 4
    d.WinHttpSendRequest.argtypes = [C.c_void_p, W.LPCWSTR, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_size_t]
    d.WinHttpReceiveResponse.argtypes = [C.c_void_p, C.c_void_p]
    d.WinHttpQueryHeaders.argtypes = [C.c_void_p, W.DWORD, W.LPCWSTR, C.c_void_p, C.c_void_p, C.c_void_p]
    d.WinHttpReadData.argtypes = [C.c_void_p, C.c_void_p, W.DWORD, C.c_void_p]
    d.WinHttpCloseHandle.argtypes = [C.c_void_p]
    ouverts = []

    def ok(x):
        if not x:
            raise OSError(C.get_last_error(), "connexion impossible")
        return x
    try:
        ouverts.append(s := ok(d.WinHttpOpen("TrieurLocal/1.0", 4, None, None, 0)))
        d.WinHttpSetTimeouts(s, 6000, 6000, 8000, 10000)
        ouverts.append(c := ok(d.WinHttpConnect(s, hote, 443, 0)))
        ouverts.append(r := ok(d.WinHttpOpenRequest(c, "GET", chemin, None, None, None, 0x00800000)))
        ok(d.WinHttpSendRequest(r, None, 0, None, 0, 0, 0))
        ok(d.WinHttpReceiveResponse(r, None))
        code, t = W.DWORD(), W.DWORD(4)
        ok(d.WinHttpQueryHeaders(r, 19 | 0x20000000, None, C.byref(code), C.byref(t), None))
        if code.value != 200:
            raise OSError(code.value, "réponse refusée")
        sortie, b, n = bytearray(), C.create_string_buffer(65536), W.DWORD()
        while ok(d.WinHttpReadData(r, b, len(b), C.byref(n))) and n.value:
            sortie += b.raw[: n.value]
            if len(sortie) > maxi:
                raise OSError("réponse trop longue")
        return bytes(sortie)
    finally:
        for x in reversed(ouverts):
            d.WinHttpCloseHandle(x)
