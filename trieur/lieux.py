"""Où vont les fichiers : dans leur dossier mère, à la racine de ce qui est choisi, ou dans un dossier désigné par l'utilisateur.

Un dossier mère contient plusieurs séries (« HIVER 2024 »). Il ne se confond ni avec le dossier d'une
seule série, ni avec un fourre-tout (« Nouveau dossier »), ni avec une catégorie (« Films »).
Il n'est cherché que si l'utilisateur a choisi un disque entier : un dossier choisi est lui-même le lieu de rangement.
"""
import collections
import functools
import os
import re

from . import contexte, disques, natif

FOURRE_TOUT = {"nouveau dossier", "new folder", "vu", "vus", "a voir", "à voir", "a trier", "à trier", "en vrac", "vrac", "divers", "temp", "tmp", "torrents", "torrent", "downloads", "download",
               "telechargements", "téléchargements", "autres", "misc", "vf", "vostfr", "multi", "1080p", "720p", "dossier", "folder", "stream", "output", "fini", "finis", "en cours",
               "episodes", "épisodes", "subs", "subtitles", "sous-titres", "sous titres"}
CONTENANTS = {"video", "vidéo", "videos", "vidéos", "media", "medias", "médias", "documents", "desktop", "bureau", "data", "disque", "backup", "sauvegarde", "sauvegardes"}
_AN = r"(?:19|20)\d\d"
PERIODE = re.compile(rf"""(?:(?:animes?|animés?|s[ée]ries?|films?|saison|season)[\s._-]+)?(?:
      (?:hiver|printemps|[ée]t[ée]|automne|winter|spring|summer|fall|autumn|invierno|primavera|verano|oto[ñn]o)(?:[\s._-]*(?:{_AN}|\d\d))?
    | {_AN}(?:[\s._-]*(?:hiver|printemps|[ée]t[ée]|automne|winter|spring|summer|fall|autumn))?
    | {_AN}[\s._-]+(?:{_AN}|(?:0?[1-9]|1[0-2]))
    | (?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre|january|february|march|april|may|june|july|august|september|october|november|december)[\s._-]*{_AN}
    )""", re.I | re.X)


def est_disque(racine):
    """« D:\\ » : un disque entier, et non un dossier."""
    return os.path.splitdrive(os.path.normpath(str(racine)))[1] in ("", "\\")


def fourre_tout(nom):
    return re.sub(r"(?:\s*\(\d+\)|\s+\d+|\s*-\s*copie)+$", "", contexte.norme(nom)) in FOURRE_TOUT


@functools.lru_cache(maxsize=None)
def _cle(t):
    return natif.cles([t])[0]


def _noms(a, base, o):
    """Clés de tous les noms sous lesquels une œuvre est connue."""
    x = a.oeuvres[o]
    s = base.series[x.serie] if x.serie is not None else None
    return {_cle(t) for t in [x.nom_local, a.noms[o], *(t.texte for t in x.titres), *([s.romaji, s.anglais, s.francais, *map(str, s.noms)] if s else [])] if t} - {""}


def _contenants(a, base):
    """{(racine, dossier)} : les dossiers mères des disques choisis en entier."""
    disque = {r for r in range(a.choisies) if est_disque(a.racines[r])}
    dedans = collections.defaultdict(collections.Counter)            # dossier -> {œuvre: fichiers}
    for e in a.elements:
        if e.rac in disque and e.role == "video" and e.oeuvre is not None and not e.ensemble:
            d = e.dossier
            while d:
                dedans[e.rac, d][e.oeuvre] += 1
                d = d.rpartition("\\")[0]
    noms = {o: _noms(a, base, o) for o in {o for c in dedans.values() for o in c}}

    def au_nom(d, c):
        """Ce dossier porte-t-il le nom de l'essentiel de son contenu ?"""
        k = _cle(d.rpartition("\\")[2])
        pareil = lambda t: k == t or len(t) > 3 and t in k or len(k) > 3 and k in t or len(os.path.commonprefix((k, t))) > 7      # « Mobile Suit Gundam - Pack »
        return 2 * sum(n for o, n in c.items() if any(map(pareil, noms[o]))) >= sum(c.values())
    series = {x for x, c in dedans.items() if au_nom(x[1], c)}
    r = set()
    for (rac, d), c in dedans.items():
        dessus, _, nom = d.rpartition("\\")
        n = contexte.norme(nom)
        if fourre_tout(nom) or contexte.categorie(nom) in ("film", "serie") or (rac, d) in series or contexte.saison_dossier(nom, True) is not None:
            continue
        if PERIODE.fullmatch(n):
            r.add((rac, d))
        elif any(map(fourre_tout, dessus.split("\\"))):   # un fourre-tout se vide en entier
            continue
        elif len(c) > 1 or n in CONTENANTS or any(x == rac and y.startswith(d + "\\") for x, y in series):
            r.add((rac, d))
    return r


def _mere(rac, dossier, contenants):
    while dossier and (rac, dossier) not in contenants:
        dossier = dossier.rpartition("\\")[0]
    return dossier


def viser(a, dedans, ignores):
    """Prépare le dossier d'arrivée désigné : a.cible = (n° de racine, dossier dedans). Il s'ajoute aux racines s'il est ailleurs."""
    del a.racines[a.choisies:], a.ignores[a.choisies:]
    a.cible = None
    if not a.arrivee:
        return
    for i, r in enumerate(a.racines):
        if dedans(a.arrivee, r):
            a.cible = i, a.arrivee[len(r.rstrip("\\/")):].strip("\\/")
            return
    a.racines.append(a.arrivee)
    a.ignores.append(ignores(a.arrivee))
    a.cible = len(a.racines) - 1, ""
    if a.arrivee not in a.volumes:
        a.volumes[a.arrivee] = disques.volume(a.arrivee), *disques.espace(a.arrivee)


def _ensemble(e):
    """Ce qui doit rester au même endroit."""
    return ("oeuvre", e.oeuvre) if e.role == "video" and e.genre == "video" and e.oeuvre is not None else e.lot or ("seul", e.cle)


def choisir(a, base, mode, sur, ignore):
    """Donne à chaque fichier son dossier mère (e.mere), dans le dossier choisi où il ira (e.vers)."""
    contenants = _contenants(a, base)
    a.gardes = {a.racines[r].rstrip("\\/") + "\\" + d for r, d in contenants}
    a.meres = {}
    l = [e for e in a.elements if e.dest and e.role not in ("sous-titre", "info")]
    if a.cible:
        return _reunir(a, l, sur, ignore)
    if mode != "auto" or not contenants:
        return
    for e in a.elements:
        if e.lieu not in a.meres:
            a.meres[e.lieu] = _mere(*e.lieu, contenants)
    poses, tous = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for e in a.elements:                                 # un fichier dans un fourre-tout, ou seul à la racine, ne dit pas où ranger
        if e.ensemble or e.role in ("sous-titre", "info") or not (e.oeuvre is not None or e.lot):
            continue
        m = a.meres[e.lieu]
        tous[_ensemble(e)][m] += 1
        if m or e.dossier and not any(map(fourre_tout, e.dossier.split("\\"))):
            poses[_ensemble(e)][m] += 1
    connus = {d.lower() for d in a.dossiers | a.gardes}
    existe = lambda r, m: not m or (a.racines[r].rstrip("\\/") + "\\" + m).lower() in connus
    choix = {}
    for e in l:
        if e.regle:                                      # une règle dit elle-même où ranger ; un doublon écarté reste près de sa place
            e.mere = a.meres[e.lieu] if e.regle == "écarté" else ""
            continue
        k = _ensemble(e), e.vers
        if k not in choix:                               # là où la série a le plus de fichiers, parmi les dossiers mères présents sur le disque d'arrivée
            c = poses.get(k[0]) or tous.get(k[0]) or {}
            choix[k] = next((m for m in sorted(c, key=lambda m: (-c[m], len(m), m)) if existe(e.vers, m)), "")
        e.mere = choix[k]


def _reunir(a, l, sur, ignore):
    """Tout va dans le dossier désigné, tant que la place suffit."""
    c, m = a.cible
    vol = lambda r: a.volumes[a.racines[r]][0]
    lots = collections.defaultdict(collections.Counter)
    for e in l:
        if e.regle == "écarté" and vol(e.rac) != vol(c):
            continue                                     # un doublon écarté ne change jamais de disque
        e.vers, e.mere = c, m
        if e.etat == sur:
            lots[_ensemble(e)][vol(e.rac)] += e.taille
    _, libre, total = a.volumes[a.racines[c]]
    libre -= disques.reserve(total)
    epars = {k: dict(x) for k, x in lots.items() if set(x) - {vol(c)}}
    choix, reste = disques.repartir(epars, {vol(c): libre}, vol(c))
    rates = {k for k, v in choix.items() if v is None}
    manque = 0
    for e in l:
        if e.etat == sur and e.vers == c and vol(e.rac) != vol(c) and _ensemble(e) in rates:
            manque += e.taille
            e.etat, e.raison = ignore, "Pas assez de place dans le dossier d'arrivée : laissé en place."
    a.conseils = [f"Il manque {disques.taille(max(1, manque - max(0, reste[vol(c)])))} dans « {a.arrivee} » pour tout y réunir. Libérez de la place, ou choisissez un autre dossier."] if rates else []
