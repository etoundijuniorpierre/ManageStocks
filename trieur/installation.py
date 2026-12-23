"""Installe ce qui manque sur l'ordinateur au premier lancement.

Tout est dans le dossier de Trieur (Python, bibliothèques C++, SQLite), sauf WebView2, qui affiche
la fenêtre. Windows 11 l'a toujours ; il manque sur quelques Windows 10. On suit alors la méthode
de Microsoft : télécharger son petit installateur, vérifier sa signature, le lancer en silence.
https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
"""
import ctypes as C
import os
import shutil
import tempfile
import threading
import time
from ctypes import wintypes as W

from . import fenetre
from .natif import DONNEES

ADRESSE = "go.microsoft.com", "/fwlink/p/?LinkId=2124703"          # lien permanent donné par Microsoft
PAGE = "https://developer.microsoft.com/microsoft-edge/webview2/"
EDITEUR = "Microsoft Corporation"


class Echec(Exception):
    pass


# ---------- signature ----------
class _FICHIER(C.Structure):
    _fields_ = [("cb", W.DWORD), ("chemin", W.LPCWSTR), ("h", W.HANDLE), ("sujet", C.c_void_p)]


class _CONFIANCE(C.Structure):
    _fields_ = [("cb", W.DWORD), ("a", C.c_void_p), ("b", C.c_void_p), ("ui", W.DWORD), ("revocation", W.DWORD), ("choix", W.DWORD), ("fichier", C.POINTER(_FICHIER)), ("action", W.DWORD),
                ("etat", W.HANDLE), ("url", W.LPCWSTR), ("options", W.DWORD), ("contexte", W.DWORD), ("reglages", C.c_void_p)]


def signataire(chemin, h=None):
    """Organisation qui a signé ce programme, ou None si la signature manque ou n'est pas valable."""
    t, crypt = C.WinDLL("wintrust"), C.WinDLL("crypt32")
    t.WinVerifyTrust.argtypes, t.WinVerifyTrust.restype = [W.HANDLE, C.c_void_p, C.c_void_p], C.c_long
    t.WTHelperProvDataFromStateData.argtypes, t.WTHelperProvDataFromStateData.restype = [W.HANDLE], C.c_void_p
    t.WTHelperGetProvSignerFromChain.argtypes, t.WTHelperGetProvSignerFromChain.restype = [C.c_void_p, W.DWORD, W.BOOL, W.DWORD], C.c_void_p
    t.WTHelperGetProvCertFromChain.argtypes, t.WTHelperGetProvCertFromChain.restype = [C.c_void_p, W.DWORD], C.c_void_p
    crypt.CertGetNameStringW.argtypes = [C.c_void_p, W.DWORD, W.DWORD, C.c_void_p, W.LPWSTR, W.DWORD]
    f = _FICHIER(C.sizeof(_FICHIER), str(chemin), h, None)
    d = _CONFIANCE(cb=C.sizeof(_CONFIANCE), ui=2, choix=1, fichier=C.pointer(f), action=1)          # sans fenêtre ; un fichier ; garder le résultat
    verifier = fenetre.GUID("00AAC56B-CD44-11D0-8CC2-00C04FC295EE")
    personne = W.HANDLE(-1)
    try:
        if t.WinVerifyTrust(personne, C.byref(verifier), C.byref(d)) != 0:
            return None
        s = t.WTHelperGetProvSignerFromChain(t.WTHelperProvDataFromStateData(d.etat), 0, False, 0)
        c = t.WTHelperGetProvCertFromChain(s, 0) if s else None
        if not c:
            return None
        nom = C.create_unicode_buffer(256)
        crypt.CertGetNameStringW(C.c_void_p.from_address(c + 8), 3, 0, b"2.5.4.10", nom, 256)      # « O », l'organisation
        return nom.value or None
    finally:
        d.action = 2
        t.WinVerifyTrust(personne, C.byref(verifier), C.byref(d))


# ---------- installation ----------
class _LANCER(C.Structure):
    _fields_ = [("cb", W.DWORD), ("masque", W.ULONG), ("h", W.HWND), ("verbe", W.LPCWSTR), ("fichier", W.LPCWSTR), ("options", W.LPCWSTR), ("dossier", W.LPCWSTR), ("montrer", C.c_int), ("inst", W.HINSTANCE),
                ("liste", C.c_void_p), ("classe", W.LPCWSTR), ("cle", W.HKEY), ("touche", W.DWORD), ("icone", W.HANDLE), ("processus", W.HANDLE)]


def _executer(chemin, options):
    """Lance un programme, attend sa fin et rend son code."""
    C.windll.ole32.CoInitializeEx(None, 6)
    s, k = C.WinDLL("shell32", use_last_error=True), C.WinDLL("kernel32")
    x = _LANCER(cb=C.sizeof(_LANCER), masque=0x40 | 0x100 | 0x400, fichier=str(chemin), options=options, dossier=os.path.dirname(chemin), montrer=1)
    if not s.ShellExecuteExW(C.byref(x)) or not x.processus:
        raise C.WinError(C.get_last_error())
    code = W.DWORD()
    k.WaitForSingleObject(W.HANDLE(x.processus), 0xFFFFFFFF)
    k.GetExitCodeProcess(W.HANDLE(x.processus), C.byref(code))
    k.CloseHandle(W.HANDLE(x.processus))
    return code.value


def _reserver(chemin):
    """Ouvre le fichier en interdisant à tout autre programme de le modifier ou de le remplacer."""
    k = C.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes, k.CreateFileW.restype = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE], W.HANDLE
    h = k.CreateFileW(str(chemin), 0x80000000, 1, None, 3, 0, None)
    if h == W.HANDLE(-1).value:
        raise C.WinError(C.get_last_error())
    return h


def installer(dire=lambda etape: None, arret=lambda: False):
    """Télécharge et lance l'installateur de Microsoft. Lève Echec avec une phrase à montrer."""
    dire("Téléchargement depuis le site de Microsoft…")
    try:
        contenu = fenetre.https(*ADRESSE, maxi=20_000_000)
    except OSError:
        raise Echec("Le site de Microsoft ne répond pas. Vérifiez que cet ordinateur est connecté à Internet, puis réessayez.") from None
    if arret():
        return
    d, h = tempfile.mkdtemp(prefix="trieur-"), None
    try:
        p = os.path.join(d, "MicrosoftEdgeWebview2Setup.exe")
        with open(p, "wb") as f:
            f.write(contenu)
        h = _reserver(p)
        if signataire(p, h) != EDITEUR:
            raise Echec("Le fichier reçu n'est pas signé par Microsoft. Par sécurité, Trieur ne l'a pas ouvert. Réessayez depuis une autre connexion.")
        if arret():
            return
        dire("Installation… Cela peut prendre quelques minutes.")
        code = _executer(p, "/silent /install")
        for _ in range(20):                              # l'inscription dans Windows peut suivre de peu
            if fenetre.moteur_present():
                return
            time.sleep(0.25)
        raise Echec(f"L'installateur de Microsoft s'est arrêté avant la fin (code {code:#x}). La connexion a pu être coupée, ou cet ordinateur interdit les installations.")
    except OSError as e:
        raise Echec(f"L'installateur de Microsoft n'a pas pu s'ouvrir : {e.strerror or e}") from None
    finally:
        if h:
            C.windll.kernel32.CloseHandle(W.HANDLE(h))
        shutil.rmtree(d, ignore_errors=True)


# ---------- fenêtre de Windows (l'interface habituelle a besoin de WebView2) ----------
_SUIVI = C.WINFUNCTYPE(C.c_long, W.HWND, W.UINT, W.WPARAM, W.LPARAM, C.c_ssize_t)


class _BOUTON(C.Structure):
    _pack_ = 1
    _fields_ = [("id", C.c_int), ("texte", W.LPCWSTR)]


class _BOITE(C.Structure):
    _pack_ = 1
    _fields_ = [("cb", W.UINT), ("parent", W.HWND), ("inst", W.HINSTANCE), ("options", C.c_int), ("communs", C.c_int), ("titre", W.LPCWSTR), ("icone", W.HANDLE), ("phrase", W.LPCWSTR), ("texte", W.LPCWSTR),
                ("nb", W.UINT), ("boutons", C.POINTER(_BOUTON)), ("defaut", C.c_int), ("nb_r", W.UINT), ("radios", C.c_void_p), ("defaut_r", C.c_int), ("case", W.LPCWSTR), ("plus", W.LPCWSTR), ("plus1", W.LPCWSTR), ("plus2", W.LPCWSTR),
                ("icone_pied", W.HANDLE), ("pied", W.LPCWSTR), ("suivi", _SUIVI), ("donnee", C.c_ssize_t), ("largeur", W.UINT)]


def _boite(phrase, texte, boutons, etape=None):
    """Affiche une boîte et rend le numéro du bouton. etape() rend le texte à jour, ou None pour fermer la boîte."""
    u = C.WinDLL("user32")
    u.SendMessageW.argtypes, u.SendMessageW.restype = [W.HWND, W.UINT, W.WPARAM, C.c_void_p], C.c_ssize_t
    u.LoadImageW.argtypes, u.LoadImageW.restype = [W.HINSTANCE, W.LPCWSTR, W.UINT, C.c_int, C.c_int, W.UINT], W.HANDLE
    icone = u.LoadImageW(None, str(DONNEES / "trieur.ico"), 1, 48, 48, 0x10)
    vu = [texte]

    def suivi(h, n, w, l, _):
        if n == 0:
            for i in (0, 1):
                u.SendMessageW(h, 0x0080, i, icone)      # icône de la fenêtre et de la barre des tâches
            if etape:
                u.SendMessageW(h, 0x0400 + 107, 1, 30)   # barre qui avance sans fin
        elif n == 4 and etape:
            t = etape()
            if t is None:
                u.SendMessageW(h, 0x0400 + 102, boutons[-1][0], None)
            elif t != vu[0]:
                vu[0] = t
                u.SendMessageW(h, 0x0400 + 108, 0, C.cast(C.c_wchar_p(t), C.c_void_p))
        return 0
    b = (_BOUTON * len(boutons))(*boutons)
    c = _BOITE(cb=C.sizeof(_BOITE), options=0x2 | 0x8 | 0x8000 | (0x400 | 0x800 if etape else 0), titre="Trieur", icone=icone, phrase=phrase, texte=texte, nb=len(b), boutons=b, defaut=boutons[0][0], suivi=_SUIVI(suivi))
    r = C.c_int()
    C.oledll.comctl32.TaskDialogIndirect(C.byref(c), C.byref(r), None, None)
    return r.value


FERMER, REESSAYER, OUVRIR = 2, 101, 102


def _avec_fenetre():
    """Une installation, suivie dans une petite fenêtre. Rend False si l'utilisateur a renoncé."""
    texte = "Il manque WebView2, un composant gratuit de Microsoft qui affiche la fenêtre de Trieur. Il s'installe tout seul, une seule fois.\n\n"
    e = dict(etape="", fini=False, erreur=None, arret=False)

    def travail():
        try:
            installer(lambda t: e.update(etape=t), lambda: e["arret"])
        except Echec as x:
            e["erreur"] = x
        except Exception as x:
            e["erreur"] = Echec(f"Un problème inattendu est survenu : {x or type(x).__name__}")
        e["fini"] = True
    threading.Thread(target=travail, daemon=True).start()
    _boite("Trieur prépare votre ordinateur", texte, [(FERMER, "Annuler")], lambda: None if e["fini"] else texte + e["etape"])
    if not e["fini"]:
        e["arret"] = True
        return False
    if e["erreur"]:
        raise e["erreur"]
    return True


def preparer():
    """Installe WebView2 s'il manque. Rend True si Trieur peut s'ouvrir."""
    while not fenetre.moteur_present():
        try:
            if not _avec_fenetre():
                return False
        except Echec as x:
            c = _boite("WebView2 n'a pas pu être installé", f"{x}\n\nVous pouvez aussi l'installer vous-même depuis la page de Microsoft, puis rouvrir Trieur.",
                       [(REESSAYER, "Réessayer"), (OUVRIR, "Ouvrir la page de Microsoft"), (FERMER, "Fermer")])
            if c == OUVRIR:
                os.startfile(PAGE)
            if c != REESSAYER:
                return False
    return True
