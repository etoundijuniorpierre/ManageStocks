"""Pont vers le noyau C++ (calcul.dll)."""
import ctypes as C
import lzma
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
DONNEES = (Path(sys._MEIPASS) if getattr(sys, "frozen", False) else ICI.parent) / "donnees"
_dll = None


class ErreurNoyau(RuntimeError):
    pass


def dll():
    global _dll
    if _dll is None:
        chemin = ICI / "calcul.dll"
        if not chemin.exists():
            raise ErreurNoyau("fichier absent : calcul.dll")
        d = C.CDLL(str(chemin))
        d.tv_liberer.argtypes, d.tv_liberer.restype = [C.c_void_p], None
        for nom, args in {"tv_parcourir": [C.c_char_p], "tv_lire": [C.c_char_p], "tv_chercher": [C.c_char_p, C.c_int],
                          "tv_comparer": [C.c_char_p], "tv_cle": [C.c_char_p]}.items():
            f = getattr(d, nom)
            f.argtypes, f.restype = args, C.c_void_p
        d.tv_signature.argtypes, d.tv_signature.restype = [C.c_char_p], C.c_int
        d.tv_empreinte.argtypes, d.tv_empreinte.restype = [C.c_char_p, C.c_int], C.c_uint64
        d.tv_charger.argtypes, d.tv_charger.restype = [C.c_char_p], C.c_int
        d.tv_titres.argtypes, d.tv_titres.restype = [C.c_char_p], C.c_int
        _dll = d
    return _dll


def verifier():
    """À l'ouverture : lève ErreurNoyau si un fichier du programme manque ou ne s'ouvre pas."""
    absents = [n for n in ("lecteur.bin", "titres.xz", "arbitre.json", "page.html") if not (DONNEES / n).exists()]
    if absents:
        raise ErreurNoyau("fichiers absents : " + ", ".join(absents))
    try:
        dll()
    except (OSError, AttributeError) as e:
        raise ErreurNoyau(f"calcul.dll ne s'ouvre pas : {e}") from None


def _octets(t):
    return t.encode("utf-8", "surrogatepass").replace(b"\0", b"")


def _texte(nom, *args):
    d = dll()
    p = getattr(d, nom)(*args)
    if not p:
        raise ErreurNoyau(f"{nom} n'a rien rendu.")
    try:
        return C.string_at(p).decode("utf-8", "replace")
    finally:
        d.tv_liberer(p)


def _lignes(nom, textes, *args):
    textes = [t.replace("\n", " ").replace("\r", " ") or " " for t in textes]
    if not textes:
        return []
    r = _texte(nom, _octets("\n".join(textes)), *args).split("\n")[:-1]
    if len(r) != len(textes):
        raise ErreurNoyau(f"{nom} : {len(r)} réponses pour {len(textes)} textes.")
    return r


def charger_modele(dossier=None):
    d = Path(dossier or DONNEES)
    r = dll().tv_charger(_octets(str(d / "lecteur.bin")))
    if r:
        raise ErreurNoyau(f"Modèle IA illisible dans {d} (code {r}).")


def parcourir(racine):
    """[(genre, taille, date, chemin relatif)] ; genre F fichier, D dossier, L lien, X illisible."""
    out = []
    for l in _texte("tv_parcourir", _octets(str(racine))).split("\n"):
        if l:
            g, t, m, p = l.split("\t", 3)
            out.append((g, int(t), int(m), p))
    return out


def lire_noms(noms):
    """Pour chaque nom : [(début, fin, étiquette, confiance)]."""
    out = []
    for l in _lignes("tv_lire", noms):
        js = []
        for j in l.split():
            a, b, e, p = j.split(":")
            js.append((int(a), int(b), e, int(p) / 100))
        out.append(js)
    return out


def indexer(noms):
    return dll().tv_titres(_octets("\n".join(noms)))


def _mesures(t):
    a = t.split(":")
    return tuple(float(x) for x in a[-4:-1]) + (int(a[-1]),)


def chercher(titres, k=25):
    """Pour chaque titre : [(indice du nom, (lev, cq, cc, préfixe))]."""
    return [[(int(c.split(":", 1)[0]), _mesures(c)) for c in l.split()] for l in _lignes("tv_chercher", titres, k)]


def comparer(paires):
    return [_mesures(l) for l in _lignes("tv_comparer", [f"{a}\t{b}" for a, b in paires])]


def cles(textes):
    return _lignes("tv_cle", textes)


SIGNATURES = {1: ".mkv", 2: ".mp4", 3: ".avi", 4: ".ogm", 5: ".ts", 6: ".wmv", 7: ".flv", 8: ".mpg"}


def a_distance(chemin):
    """Fichier resté dans le nuage (OneDrive…) : lire son contenu le téléchargerait. Son nom suffit."""
    f = C.windll.kernel32.GetFileAttributesW
    f.argtypes, f.restype = [C.c_wchar_p], C.c_uint32
    p = str(chemin)
    if not p.startswith("\\\\"):
        p = "\\\\?\\" + p.replace("/", "\\")
    a = f(p)
    return a != 0xFFFFFFFF and bool(a & 0x441000)        # à rappeler à la lecture, à l'ouverture, ou hors ligne


def signature(chemin):
    if a_distance(chemin):
        return None
    return SIGNATURES.get(dll().tv_signature(_octets(str(chemin))))


def empreinte(chemin, entier=False):
    if a_distance(chemin):
        return 0
    return dll().tv_empreinte(_octets(str(chemin)), int(entier))


def lire_xz(chemin):
    return lzma.open(chemin, "rt", encoding="utf-8").read()
