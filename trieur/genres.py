"""Les genres de fichiers et ce qu'on peut lire dedans : auteur d'un livre, date d'une photo, album d'un morceau...

Tout fichier est une donnée non fiable : lectures bornées, jamais d'exécution, une erreur donne « rien ».
"""
import collections
import datetime
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass
from xml.etree import ElementTree

from . import contexte, natif
from .execution import reel


@dataclass(frozen=True)
class Genre:
    nom: str
    extensions: frozenset
    modele: str
    champs: tuple
    aide: str = ""


COMMUNS = ("nom", "extension", "année", "mois", "jour", "dossier", "catégorie")
VIDEO = (".mkv .mp4 .avi .ogm .m4v .mov .wmv .flv .webm .ts .m2ts .mpg .mpeg .vob .rmvb .divx .3gp .ogv .asf .mts")
_g = lambda nom, ext, modele, champs="", aide="": Genre(nom, frozenset(ext.split()), modele, COMMUNS + tuple(champs.split()), aide)
GENRES = {
    "video": _g("Séries et films", VIDEO, "", "titre saison épisode titre_épisode équipe résolution", "avec leurs sous-titres et fiches .nfo"),
    "perso": _g("Vidéos personnelles", "", r"Vidéos personnelles\{année}\{année}-{mois}\{nom}", "", "téléphone, caméra, captures d'écran"),
    "livre": _g("Livres numériques", ".epub .mobi .azw .azw3 .fb2 .djvu .lit", r"Livres\{auteur}\{série}\{titre}", "titre auteur série numéro", "epub, mobi, azw3"),
    "bd": _g("BD et mangas", ".cbz .cbr .cb7 .cbt", r"BD\{titre}\{titre} - T{numéro}", "titre numéro", "cbz, cbr"),
    "document": _g("Documents", ".pdf .doc .docx .odt .rtf .txt .md .xls .xlsx .ods .csv .ppt .pptx .odp .pages .numbers .key .tex", r"Documents\{catégorie}\{nom}", "titre auteur", "pdf, Word, Excel, texte"),
    "image": _g("Photos et images", ".jpg .jpeg .png .gif .webp .heic .heif .bmp .tif .tiff .raw .cr2 .cr3 .nef .arw .dng .svg .psd", r"Images\{année}\{année}-{mois}\{nom}", "", "rangées par date de prise de vue"),
    "musique": _g("Musique", ".mp3 .flac .m4a .ogg .opus .wav .wma .aac .aiff", r"Musique\{artiste}\{album}\{piste} - {titre}", "titre artiste album piste", "d'après les étiquettes du fichier"),
    "archive": _g("Archives", ".zip .rar .7z .tar .gz .tgz .bz2 .xz .zst .iso .img", r"Archives\{nom}", "contenu", "zip, rar, 7z ; les volumes restent ensemble"),
    "programme": _g("Logiciels", ".exe .msi .apk .xapk .appx .msix .dmg .deb .rpm .appimage", r"Logiciels\{nom}", "", "installateurs"),
    "autre": _g("Autres fichiers", "", r"Autres\{extension}\{nom}", "", "tout le reste"),
}
PAR_EXTENSION = {x: k for k, g in GENRES.items() for x in g.extensions}
VOLUME = re.compile(r"^(.*?)\.(?:part\d+\.rar|r\d\d|z\d\d|7z\.\d{3}|zip\.\d{3}|rar\.\d{3})$", re.I)
SYSTEME = {"desktop.ini", "thumbs.db", ".ds_store", "ntuser.dat"}
_DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_. :]?(0[1-9]|1[0-2])[-_. :]?(0[1-9]|[12]\d|3[01])(?!\d)")
_TOME = re.compile(r"^(.*?)[\s._,\-\[(]*(?:\b(?:tomes?|vol(?:ume)?s?|t|v|chapitre|chapter|chap|ch|n°|issue|num[ée]ro)[\s._]*|#\s*)(\d{1,4}(?:\.\d)?)\b(.*)$", re.I)
_TOME_NU = re.compile(r"^(.*?[^\W\d].*?)[\s._\-]+(\d{1,4})(?:\s*(?:[\[({].*)?)$")


def genre(nom, ext):
    """Genre d'un fichier d'après son nom ; None pour ceux du système."""
    if nom.lower() in SYSTEME:
        return None
    if VOLUME.match(nom):
        return "archive"
    return PAR_EXTENSION.get(ext.lower(), "autre")


def _propre(t):
    return re.sub(r"\s+", " ", (t or "").replace("\0", " ")).strip()


def _xml(z, nom, maxi=2_000_000):
    i = z.getinfo(nom)
    if i.file_size > maxi:
        return None
    d = z.read(i)
    if b"<!ENTITY" in d:
        return None                                      # jamais d'entités définies par le fichier
    return ElementTree.fromstring(d)


def _local(e):
    return e.tag.rpartition("}")[2] if isinstance(e.tag, str) else ""


def _epub(p):
    with zipfile.ZipFile(p) as z:
        r = _xml(z, "META-INF/container.xml")
        opf = next(e.get("full-path") for e in r.iter() if _local(e) == "rootfile")
        r, v, auteurs = _xml(z, opf), {}, []
        for e in r.iter():
            n = _local(e)
            if n == "title" and "titre" not in v:
                v["titre"] = _propre(e.text)
            elif n == "creator" and e.text:
                auteurs.append(_propre(e.text))
            elif n == "date" and e.text and re.match(r"\d{4}", e.text):
                v.setdefault("annee", e.text[:4])
            elif n == "meta" and e.get("name") == "calibre:series":
                v["serie"] = _propre(e.get("content"))
            elif n == "meta" and e.get("name") == "calibre:series_index":
                v["numero"] = re.sub(r"\.0+$", "", e.get("content") or "")
        if auteurs:
            v["auteur"] = auteurs[0]
        return v


def _office(p, texte):
    with zipfile.ZipFile(p) as z:
        noms, v = set(z.namelist()), {}
        meta = next((n for n in ("docProps/core.xml", "meta.xml") if n in noms), None)
        if meta:
            for e in _xml(z, meta).iter():
                n = _local(e)
                if n == "title" and _propre(e.text):
                    v["titre"] = _propre(e.text)
                elif n in ("creator", "initial-creator") and _propre(e.text):
                    v.setdefault("auteur", _propre(e.text))
        if texte:
            corps = next((n for n in ("word/document.xml", "content.xml", "xl/sharedStrings.xml", "ppt/slides/slide1.xml") if n in noms), None)
            r = _xml(z, corps, 8_000_000) if corps else None
            if r is not None:
                v["texte"] = " ".join(e.text for e in r.iter() if e.text)[:20000]
        return v


def _chaine_pdf(b):
    b = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8) & 255]), b)
    b = re.sub(rb"\\(.)", rb"\1", b)
    return b[2:].decode("utf-16-be", "ignore") if b[:2] == b"\xfe\xff" else b.decode("latin-1")


def _pdf(p, texte):
    with open(p, "rb") as f:
        d = f.read(3_000_000)
    v = {}
    if d[:5] != b"%PDF-":
        return v
    for cle, champ in ((b"/Title", "titre"), (b"/Author", "auteur")):
        m = re.search(cle + rb"\s*\(((?:\\.|[^\\()]){1,300})\)", d, re.S)
        if m and _propre(_chaine_pdf(m[1])):
            v[champ] = _propre(_chaine_pdf(m[1]))
    if texte:
        mots, budget = [], 2_000_000
        for m in re.finditer(rb"stream\r?\n", d):
            if budget <= 0 or len(mots) > 4000:
                break
            fin = d.find(b"endstream", m.end())
            if fin < 0 or fin - m.end() > 1_000_000:
                continue
            o = zlib.decompressobj()
            try:
                s = o.decompress(d[m.end():fin], min(400_000, budget))
            except zlib.error:
                continue
            budget -= len(s)
            if b"BT" in s:
                for t in re.finditer(rb"\[((?:[^\[\]\\]|\\.)*)\]\s*TJ|\(((?:[^()\\]|\\.)*)\)\s*(?:Tj|')", s):
                    mots.append("".join(_chaine_pdf(x) for x in re.findall(rb"\(((?:[^()\\]|\\.)*)\)", t[1])) if t[1] is not None else _chaine_pdf(t[2]))
        v["texte"] = " ".join(mots)[:20000]
    return v


def _id3(d):
    v, taille = {}, 0
    if d[:3] != b"ID3" or len(d) < 20:
        return v
    ver = d[3]
    sync = lambda b: (b[0] & 127) << 21 | (b[1] & 127) << 14 | (b[2] & 127) << 7 | (b[3] & 127)
    fin, i = min(len(d), 10 + sync(d[6:10])), 10
    noms = {b"TIT2": "titre", b"TPE1": "artiste", b"TPE2": "artiste_album", b"TALB": "album", b"TRCK": "piste", b"TDRC": "annee", b"TYER": "annee",
            b"TT2": "titre", b"TP1": "artiste", b"TP2": "artiste_album", b"TAL": "album", b"TRK": "piste", b"TYE": "annee"}
    while i + 10 < fin:
        if ver == 2:
            cle, taille, h = d[i:i + 3], int.from_bytes(d[i + 3:i + 6], "big"), 6
        else:
            cle, taille, h = d[i:i + 4], sync(d[i + 4:i + 8]) if ver == 4 else int.from_bytes(d[i + 4:i + 8], "big"), 10
        if taille <= 0 or not cle.strip(b"\0"):
            break
        if cle in noms and i + h + taille <= len(d):
            b = d[i + h:i + h + taille]
            t = b[1:].decode({0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(b[0], "latin-1"), "ignore")
            v.setdefault(noms[cle], _propre(t.split("\0")[0] or t))
        i += h + taille
    return v


def _vorbis(d, i):
    v = {}
    n = struct.unpack_from("<I", d, i)[0]
    i += 4 + n
    nb = struct.unpack_from("<I", d, i)[0]
    i += 4
    noms = {"title": "titre", "artist": "artiste", "albumartist": "artiste_album", "album": "album", "tracknumber": "piste", "date": "annee"}
    for _ in range(min(nb, 200)):
        n = struct.unpack_from("<I", d, i)[0]
        c, _, t = d[i + 4:i + 4 + n].decode("utf-8", "ignore").partition("=")
        if c.lower() in noms:
            v.setdefault(noms[c.lower()], _propre(t))
        i += 4 + n
    return v


def _audio(p):
    with open(p, "rb") as f:
        d = f.read(300_000)
    v = {}
    if d[:3] == b"ID3":
        v = _id3(d)
    elif d[:4] == b"fLaC":
        i = 4
        while i + 4 < len(d):
            t, n = d[i] & 127, int.from_bytes(d[i + 1:i + 4], "big")
            if t == 4:
                v = _vorbis(d, i + 4)
                break
            if d[i] & 128:
                break
            i += 4 + n
    elif d[:4] == b"OggS":
        for m, k in ((b"\x03vorbis", 7), (b"OpusTags", 8)):
            j = d.find(m)
            if j >= 0:
                v = _vorbis(d, j + k)
                break
    else:
        for cle, champ in ((b"\xa9nam", "titre"), (b"\xa9ART", "artiste"), (b"aART", "artiste_album"), (b"\xa9alb", "album"), (b"\xa9day", "annee")):
            j = d.find(cle)
            if j >= 0 and d[j + 8:j + 12] == b"data":
                v[champ] = _propre(d[j + 20:j + 4 + int.from_bytes(d[j + 4:j + 8], "big")].decode("utf-8", "ignore"))
        j = d.find(b"trkn")
        if j >= 0 and d[j + 8:j + 12] == b"data":
            v["piste"] = str(int.from_bytes(d[j + 22:j + 24], "big"))
    if v.get("piste"):
        m = re.match(r"\d+", v["piste"])
        v["piste"] = m[0].zfill(2) if m and int(m[0]) else ""
    if v.get("artiste_album"):
        v["artiste"] = v["artiste_album"]
    return v


def _exif(p):
    with open(p, "rb") as f:
        d = f.read(256_000)
    if b"Exif" not in d and d[:2] not in (b"II", b"MM"):
        return None
    m = re.search(rb"((?:19|20)\d\d):(0[1-9]|1[0-2]):(0[1-9]|[12]\d|3[01]) \d\d:\d\d:\d\d", d)
    return tuple(x.decode() for x in m.groups()) if m else None


def _contenu(p):
    with zipfile.ZipFile(p) as z:
        c = collections.Counter()
        for i in z.infolist()[:3000]:
            if not i.is_dir():
                x = "." + i.filename.rpartition(".")[2].lower()
                c[PAR_EXTENSION.get(x, "autre")] += 1
    return GENRES[c.most_common(1)[0][0]].nom if c else "Vide"


def date_de(nom, date, chemin=None):
    """(année, mois, jour) : photo elle-même, sinon nom, sinon date du fichier."""
    if chemin:
        try:
            r = _exif(chemin)
            if r:
                return r
        except OSError:
            pass
    m = _DATE.search(nom)
    if m and 1970 <= int(m[1]) <= datetime.date.today().year + 1:
        return m.groups()
    t = datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=max(0, date) // 10)
    return f"{t.year}", f"{t.month:02d}", f"{t.day:02d}"


def valeurs(e, g, racine, regarder, texte=False):
    """Champs disponibles pour le modèle de rangement. « texte » : extrait servant aux règles."""
    stem = e.nom[: len(e.nom) - len(e.ext)] if e.ext else e.nom
    p = reel(f"{racine}\\{e.chemin}") if regarder else None
    if p and natif.a_distance(p):
        p = None
    x = e.ext.lower()
    v = {}
    try:
        if p and g == "livre" and x == ".epub":
            v = _epub(p)
        elif p and g == "document" and x == ".pdf":
            v = _pdf(p, texte)
        elif p and g == "document" and x in (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"):
            v = _office(p, texte)
        elif p and g == "document" and x in (".txt", ".md", ".csv", ".tex", ".rtf") and texte:
            with open(p, "rb") as f:
                b = f.read(20000)
            v = {"texte": b.decode("utf-8") if _utf8(b) else b.decode("latin-1")}
        elif p and g == "musique":
            v = _audio(p)
        elif p and g == "archive" and x == ".zip":
            v = {"contenu": _contenu(p)}
    except Exception:                                    # fichier abîmé ou piégé : on se contente du nom
        v = {}
    a, m, j = date_de(stem, e.date, p if g == "image" else None)
    v["annee"] = v["annee"][:4] if re.match(r"\d{4}", v.get("annee", "")) and g in ("livre", "musique") else a
    v["mois"], v["jour"] = m, j
    v["nom"], v["extension"] = stem, x.lstrip(".") or "sans extension"
    v["dossier"] = e.dossier.rpartition("\\")[2]
    propre = _propre(re.sub(r"[_]+", " ", stem))
    if g == "bd":
        t = _TOME.match(propre) or _TOME_NU.match(propre)
        if t and t[1].strip(" -_.,"):
            v["titre"], v["numero"] = t[1].strip(" -_.,"), t[2].zfill(2)
        else:
            v["titre"] = re.sub(r"\s*[\[({][^\])}]*[\])}]", "", propre).strip() or propre
        v["titre"] = re.sub(r"^\[[^\]]+\]\s*", "", v["titre"])
    elif g == "musique" and not (v.get("titre") and v.get("artiste")):
        t = re.match(r"^(?:(\d{1,3})[\s._-]+)?(.+?)\s+-\s+(.+)$", propre)
        if t:
            v.setdefault("piste", (t[1] or "").zfill(2) if t[1] else "")
            v.setdefault("artiste", t[2])
            v.setdefault("titre", t[3])
        v.setdefault("titre", propre)
    elif g == "livre" and not v.get("titre"):
        t = re.match(r"^(.+?)\s+-\s+(.+)$", propre)
        if t:
            v["auteur"], v["titre"] = t[1], t[2]
            v["devine"] = True                           # auteur et titre peuvent être inversés
        else:
            v["titre"] = propre
    return v


def _utf8(b):
    try:
        b[:-4].decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def est_perso(stem):
    return contexte.est_personnel(stem)
