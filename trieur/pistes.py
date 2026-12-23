"""Langues des pistes audio d'une vidéo, lues dans son en-tête (MKV, WebM, MP4), ou devinées d'après son nom.

Tout fichier est une donnée non fiable : lectures bornées, une erreur donne « inconnu ».
"""
import re
import struct

from . import natif
from .execution import reel

NOMS = dict(fr="français", ja="japonais", en="anglais", ko="coréen", zh="chinois", es="espagnol", de="allemand", it="italien", pt="portugais", ar="arabe", ru="russe",
            th="thaï", hi="hindi", tr="turc", pl="polonais", nl="néerlandais", vi="vietnamien", id="indonésien", hu="hongrois", sv="suédois")
_CODES = dict(fre="fr", fra="fr", jpn="ja", jp="ja", eng="en", kor="ko", chi="zh", zho="zh", cmn="zh", yue="zh", spa="es", ger="de", deu="de", ita="it", por="pt",
              ara="ar", rus="ru", tha="th", hin="hi", tur="tr", pol="pl", dut="nl", nld="nl", vie="vi", ind="id", hun="hu", swe="sv", und="", mis="", mul="", zxx="", qaa="")
_COMMENTAIRE = re.compile(r"comment|descri", re.I)                 # commentaire du réalisateur, audiodescription : pas une langue de plus
# « MULTi », « VF-VOSTFR », « Multi (vf/vostfr) » : plusieurs voix ; « Multi-Subs » : plusieurs sous-titres seulement
_ET = r"[\s._+&/,()\[\]-]{1,4}(?:(?:et|and)[\s._-]{1,2})?"
_MULTI = re.compile(rf"(?<![a-z0-9])(?:multi(?![a-z])(?![\s._-]*(?:subs?|sous|st)(?![a-z]))|(?:dual|multi)[\s._-]?(?:audio|langues?|lingue)|VF[FQI2]?{_ET}(?:VO|VOST\w*)(?![a-z])|(?:VO|VOST\w*){_ET}VF[FQI2]?(?![a-z])"
                    rf"|(?:TRUE)?FRENCH{_ET}(?:VO|JAPANESE)(?![a-z])|(?:VO|JAPANESE){_ET}(?:TRUE)?FRENCH(?![a-z]))|(?<![A-Za-z0-9])(?-i:DUAL)(?![A-Za-z0-9])", re.I)
_UNE = re.compile(r"(?<![a-z0-9])(?:VOST\w*|SUBFRENCH|multi[\s._-]?subs?)(?![a-z])", re.I)
MARQUE = " MULTi"
_MARQUE = re.compile(r"\s+MULTi(?=\\|$|\.\w{1,5}$)", re.I)


def sans_marque(chemin):
    """Le même chemin sans les « MULTi » ajoutés à la fin des noms."""
    return _MARQUE.sub("", chemin)


def selon_nom(nom):
    """Plusieurs langues à l'écoute ? True, False, ou None si le nom n'en dit rien."""
    return True if _MULTI.search(nom) else False if _UNE.search(nom) else None
_MAX = 4000                                                        # éléments lus par fichier, au plus


def lire(chemin):
    """-> (langues des pistes audio, « » si inconnue ; ou None si illisible, fichier abîmé ou incomplet)"""
    if natif.a_distance(chemin):
        return None, False
    try:
        with open(reel(chemin), "rb") as f:
            debut = f.read(4096)
            if len(debut) == 4096 and not any(debut):
                return None, True                                  # place réservée par un téléchargement jamais terminé
            fin, reste = f.seek(0, 2), [_MAX]
            f.seek(0)
            if debut.startswith(b"\x1a\x45\xdf\xa3"):
                return _mkv(f, fin, reste), False
            if debut[4:8] in (b"ftyp", b"moov", b"free", b"skip", b"wide", b"mdat"):
                return _mp4(f, fin, reste), False
    except (OSError, ValueError, IndexError, struct.error, OverflowError):
        pass
    return None, False


def multi(voix, nom):
    """Plusieurs langues à l'écoute ? Les pistes font foi ; le nom sert quand elles ne disent rien."""
    if voix is not None:
        if len(voix) == 1 or len(voix) and all(voix) and len(set(voix)) == 1:
            return False
        if len(set(voix) - {""}) > 1:
            return True
    return bool(_MULTI.search(nom))


def _langue(b):
    c = b.decode("latin-1").strip("\0 ").lower().split("-")[0]
    return _CODES.get(c, c)


def _nombre(f, marque=False):
    b = f.read(1)
    if not b or not b[0]:
        raise ValueError
    n = 9 - b[0].bit_length()
    v = int.from_bytes(b + f.read(n - 1), "big")
    if marque:
        return v
    v &= (1 << 7 * n) - 1
    return None if v == (1 << 7 * n) - 1 else v


def _elements(f, fin, reste):
    """Éléments EBML jusqu'à « fin » : (identifiant, début, fin)."""
    while f.tell() < fin:
        reste[0] -= 1
        if reste[0] < 0:
            raise ValueError
        i, t = _nombre(f, True), _nombre(f)
        d = f.tell()
        x = fin if t is None else min(fin, d + t)
        yield i, d, max(d, x)
        if t is None:
            return
        f.seek(d + t)


def _mkv(f, taille, reste):
    for i, d, fin in _elements(f, taille, reste):
        if i != 0x18538067:                                        # Segment
            continue
        renvoi = None
        for j, a, b in _elements(f, fin, reste):
            if j == 0x114D9B74:                                    # SeekHead : où se trouvent les pistes
                for _, c, e in _elements(f, b, reste):
                    x = {m: f.read(min(8, h - g)) for m, g, h in _elements(f, e, reste)}
                    if x.get(0x53AB) == b"\x16\x54\xae\x6b":
                        renvoi = d + int.from_bytes(x.get(0x53AC, b""), "big")
            elif j == 0x1654AE6B:
                f.seek(a)
                return _pistes_mkv(f, b, reste)
            elif j == 0x1F43B675:                                  # les images commencent : pistes rangées plus loin, ou absentes
                if renvoi is None:
                    return None
                f.seek(renvoi)
                if _nombre(f, True) != 0x1654AE6B:
                    return None
                t = _nombre(f)
                return _pistes_mkv(f, min(taille, f.tell() + (t or 0)), reste)
    return None


def _pistes_mkv(f, fin, reste):
    r = []
    for k, _, e in _elements(f, fin, reste):
        if k != 0xAE:
            continue
        x = {}
        for m, g, h in _elements(f, e, reste):
            if m in (0x83, 0x22B59C, 0x22B59D, 0x536E, 0x55AF):    # type, langue, langue (BCP 47), nom, commentaire
                x[m] = f.read(min(200, h - g))
        if x.get(0x83) == b"\x02" and x.get(0x55AF, b"\0") == b"\0" and not _COMMENTAIRE.search(x.get(0x536E, b"").decode("utf-8", "replace")):
            r.append(_langue(x.get(0x22B59D) or x.get(0x22B59C) or b"eng"))
    return tuple(r) or None


def _boites(f, fin, reste):
    """Boîtes d'un MP4 jusqu'à « fin » : (type, début, fin)."""
    while f.tell() + 8 <= fin:
        reste[0] -= 1
        if reste[0] < 0:
            raise ValueError
        o = f.tell()
        t, n = struct.unpack(">I4s", f.read(8))
        if t == 1:
            t = struct.unpack(">Q", f.read(8))[0]
        t = t or fin - o
        if t < f.tell() - o:
            raise ValueError
        yield n, f.tell(), min(fin, o + t)
        f.seek(o + t)


def _mp4(f, taille, reste):
    r = []
    for n, a, b in _boites(f, taille, reste):
        if n != b"moov":
            continue
        for m, c, d in _boites(f, b, reste):
            if m != b"trak":
                continue
            for k, g, h in _boites(f, d, reste):
                if k != b"mdia":
                    continue
                langue, son = "", False
                for x, i, j in _boites(f, h, reste):
                    if x == b"mdhd":
                        v = f.read(1)[0]
                        f.seek(i + (32 if v else 20))
                        z = struct.unpack(">H", f.read(2))[0]
                        langue = "" if z in (0, 0x7FFF) else _langue(bytes(((z >> s) & 31) + 96 for s in (10, 5, 0)))
                    elif x == b"hdlr":
                        f.seek(i + 8)
                        son = f.read(4) == b"soun"
                if son:
                    r.append(langue)
        return tuple(r) or None
    return None
