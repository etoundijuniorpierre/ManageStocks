"""Du nom de fichier à une fiche : titre, saison, épisode...

Le réseau étiquette chaque morceau du nom ; ce module assemble les morceaux et
vérifie que la réponse correspond bien à ce qui est écrit dans le nom.
"""
import re
from dataclasses import dataclass, field

from . import natif
from .saisons import nombre, separer

GENRES = {"movie": "film", "film": "film", "gekijouban": "film", "ova": "ova", "oav": "ova", "oad": "ova",
          "special": "special", "spécial": "special", "sp": "special", "ona": None, "bonus": "special", "specials": "special"}
_SXE = re.compile(r"(?<![A-Za-z0-9])S(\d{1,2})[\s._-]?E(?:P)?(\d{1,4})(?!\d)(\.5(?=$|[\s\[(]))?", re.I)
_RES = re.compile(r"(?<!\d)(480|540|576|720|1080|1440|2160)[pi]\b|\b(4K)\b", re.I)
_GRP = re.compile(r"^\s*\[([^\]]{2,30})\]")
_GRPF = re.compile(r"-\s?\[?([A-Za-z][A-Za-z0-9_]*(?:-[A-Z][A-Za-z0-9]*)?)\]?(?:\s*\([A-Za-z]+\)|\[[0-9A-F]{8}\])?(?:_\d+)?$")
_VERSION = re.compile(r"\d\s?v([2-9])\b|\[v([2-9])\]", re.I)
_MINI = re.compile(r"\bmini[\s._-]*(?:episodes?|anime)\b|(?<=- )Mini(?=\s+(?:S\d+E)?\d)", re.I)
_FIN = re.compile(r"(?:S\d{1,2}[\s._-]?EP?|\b\d{1,2}x)(\d{1,4})(?:(?:-?EP?)|-)(\d{1,4})(?![\dpx])", re.I)
_X = re.compile(r"(?<![\dA-Za-z])(\d{1,2})x(\d{2,3})(?!\d)", re.I)
_DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)([.\- ])(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d)")
_DISQUE = re.compile(r"[\s._\-(\[](?:CD|DVD|Disc|Disk|Disque)[\s._-]?([1-9])(?!\d)", re.I)
SOURCE = re.compile(r"\b(?:WEB-?DL|WEB-?Rip|WEB|BluRay|Blu-ray|B[DR]Rip|BD|DVDRip|DVD|HDTV|TVRip|HDRip|HDLight|REMUX|UHD|YTS|YIFY|CR|AMZN|NF)\b", re.I)
LANGUE = re.compile(r"\b(?:VOSTFR|SUBFRENCH|TRUEFRENCH|FRENCH|MULTi|VOSTA|VFF|VFQ|VF|Eng(?:lish)?[\s._-]Sub(?:bed)?|Multi-?Subs?|Dual[\s._-]Audio|KOREAN|JAPANESE|GERMAN|ITALIAN|SPANISH)\b", re.I)
_EPISODE = re.compile(r"\b(?:[ée]pisodes?|ep|saison|season|staffel)[\s._-]?\d|(?<=[\s._])EP?\d{2,4}\b", re.I)
_CRC = re.compile(r"\[[0-9A-F]{8}\]")
_AN = re.compile(r"[(\[](?:19|20)\d\d[)\]]")
_CODEC = re.compile(r"\b(AV1|HEVC|[xH]\.?26[45]|AVC)\b", re.I)


@dataclass
class Fiche:
    brut: str
    titre: str = ""
    saison: int | None = None
    episode: str | None = None          # texte normalisé : "7", "8.5"
    titre_ep: str = ""
    annee: int | None = None
    genre: str | None = None            # film, ova, special
    partie: int | None = None
    version: int = 1
    resolution: str = ""
    groupe: str = ""
    codec: str = ""
    confiance: float = 1.0
    doutes: list = field(default_factory=list)
    fin: str | None = None              # dernier numéro d'un épisode double : S01E01E02
    date: str | None = None             # émission datée : 2024-03-05
    disque: int | None = None           # film coupé en deux : CD1, CD2
    numero_devant: bool = False         # « 01 - Le Départ »
    sxe: bool = False                   # S01E02 ou 1x02 écrit en clair
    indices: int = 0                    # ce qui montre qu'il s'agit d'une vidéo publiée
    manuel: bool = False                 # corrigé par l'utilisateur


def nettoyer(t):
    if "." in t and " " not in t.strip():
        t = t.replace(".", " ")
    elif t.count(".") >= 2 and t.count(".") > t.count(" "):
        t = t.replace(".", " ")
    t = t.replace("_", " ")
    return re.sub(r"\s+", " ", t).lstrip("])} ").strip(" -–—_.,~([")


def _etendues(js, lettre):
    """Regroupe les jetons voisins de même étiquette : [(début, fin, confiance minimale)]."""
    r = []
    for a, b, e, p in js:
        if e == lettre:
            if r and r[-1][1] == a:
                r[-1] = (r[-1][0], b, min(r[-1][2], p))
            else:
                r.append((a, b, p))
    return r


def assembler(nom, js, dossier=False):
    f = Fiche(nom)
    conf = []
    # titre : l'étendue la plus longue ; deux étendues séparées par un simple signe n'en font qu'une
    ts = []
    for a, b, p in _etendues(js, "T"):
        if ts and not re.search(r"[^\W_]", nom[ts[-1][1]:a]) and a - ts[-1][1] <= 3:
            ts[-1] = (ts[-1][0], b, min(p, ts[-1][2]))
        else:
            ts.append((a, b, p))
    ts = [t for t in ts if re.search(r"[^\W_]", nom[t[0]:t[1]])]
    if ts:
        a, b, p = max(ts, key=lambda t: (t[1] - t[0]) * t[2])
        f.titre = nettoyer(nom[a:b])
        if f.titre.count("(") > f.titre.count(")"):
            f.titre += ")"
        moy = [q for x, y, e, q in js if a <= x < b and nom[x:y].strip(" ._-")]
        conf.append(sum(moy) / len(moy))
    # épisode
    es = [(a, b, p) for a, b, p in _etendues(js, "E") if re.fullmatch(r"\d{1,4}(\.5)?", nom[a:b])]
    if es:
        a, b, p = max(es, key=lambda e: e[2])
        n = nom[a:b]
        f.episode = str(int(n.split(".")[0])) + (".5" if n.endswith(".5") else "")
        conf.append(p)
    for a, b, p in sorted(_etendues(js, "S"), key=lambda e: -e[2]):
        n = nombre(nom[a:b].strip())
        if n is not None and n <= 60:
            f.saison = n
            conf.append(p)
            if (not dossier or _AN.search(nom)) and not es and ts and not re.search(r"[^\W_]", nom[ts[-1][1]:a]) and nom[a:b].strip().isdigit():
                f.saison = None                          # « Le Parrain 2 » : le numéro fait partie du titre
                f.titre = nettoyer(nom[max(ts, key=lambda t: (t[1] - t[0]) * t[2])[0]:b])
            break
    for a, b, p in _etendues(js, "Y"):
        if re.fullmatch(r"(19|20)\d\d", nom[a:b]):
            f.annee = int(nom[a:b])
    for a, b, p in _etendues(js, "K"):
        g = nom[a:b].strip(" ._-").lower()
        g = GENRES.get(g) or next((v for k, v in GENRES.items() if v and re.search(rf"\b{k}\b", g)), None)
        if g and p >= 0.5:
            f.genre = g
    for a, b, p in _etendues(js, "P"):
        f.partie = nombre(nom[a:b].strip()) or f.partie
    ns = _etendues(js, "N")
    if ns:
        a, b, p = max(ns, key=lambda e: e[1] - e[0])
        f.titre_ep = nettoyer(nom[a:b])
    if ts and f.episode is None and f.genre == "film":   # « X, le Film - Sous-titre » : un seul titre
        plein = [(a, b, e) for a, b, e, p in js if re.search(r"[^\W_]", nom[a:b])]
        i = next(i for i, x in enumerate(plein) if x[2] == "T")
        fin = i
        while i < len(plein) and plein[i][2] in "TNK":
            fin = i if plein[i][2] != "K" else fin
            i += 1
        debut = next(x[0] for x in plein if x[2] == "T")
        if plein[fin][1] - debut > len(f.titre):
            f.titre, f.titre_ep = nettoyer(nom[debut:plein[fin][1]]), ""
    if _MINI.search(nom):
        f.genre = "mini"
        f.titre = re.sub(r"\s+-\s+Mini$", "", f.titre)
    # contrôle : la forme S01E02 écrite noir sur blanc fait foi
    m = _SXE.search(nom)
    if m:
        s, e = int(m[1]), str(int(m[2])) + (m[3] or "")
        if (f.saison, f.episode) != (s, e):
            if f.episode is not None:
                f.doutes.append("numéros lus différemment")
            f.saison, f.episode = s, e
        f.sxe = True
    elif _X.search(nom):
        m = _X.search(nom)
        if (f.saison, f.episode) == (int(m[1]), str(int(m[2]))):
            f.sxe = True
    m = _FIN.search(nom)
    if m and f.episode == str(int(m[1])) and 0 < int(m[2]) - int(m[1]) <= 12:
        f.fin = str(int(m[2]))
    m = _DATE.search(nom)
    if m and not f.sxe and m.start() > 0:
        f.date, f.annee = f"{m[1]}-{m[3]}-{m[4]}", None
        f.saison = f.episode = None
    m = _DISQUE.search(nom)
    if m and f.episode is None:
        f.disque = int(m[1])
    debut_e = min((a for a, b, p in es), default=None)
    debut_t = min((a for a, b, p in ts + _etendues(js, "N") if re.search(r"[^\W_]", nom[a:b])), default=None)
    f.numero_devant = f.episode is not None and debut_e is not None and (debut_t is None or debut_e < debut_t)
    if f.titre:                                          # marque de saison restée dans le titre
        t, s, pa, an = separer(f.titre, nombre_final=False)
        if t and len(t) > 1 and (s or an) and (f.saison in (None, s)):
            f.titre, f.saison, f.annee = t, f.saison or s, f.annee or an
            f.partie = f.partie or pa
    r = _RES.search(nom)
    f.resolution = (r[1] + "p" if r and r[1] else "2160p" if r else "")
    g = _GRP.search(nom) or _GRPF.search(nom)
    f.groupe = g[1].strip() if g else ""
    v = _VERSION.search(nom)
    f.version = int(v[1] or v[2]) if v else 1
    k = _CODEC.search(nom)
    f.codec = k[1].upper().replace("H.", "H").replace("X", "x") if k else ""
    f.indices = sum(bool(x.search(nom)) for x in (_RES, SOURCE, LANGUE, _CODEC, _EPISODE, _CRC, _AN)) + f.sxe + bool(_GRP.search(nom) and f.episode)
    f.confiance = round(min(conf), 3) if conf else 0.0
    return f


def lire(noms, dossiers=False):
    """Lit une liste de noms (sans extension)."""
    noms = list(noms)
    return [assembler(n, js, dossiers) for n, js in zip(noms, natif.lire_noms(noms))]
