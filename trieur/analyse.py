"""Analyse d'un ou plusieurs dossiers : inventaire -> fiches -> œuvres -> destinations proposées.

Rien n'est modifié sur le disque ici.
"""
import collections
import datetime
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import contexte, disques, genres, lecture, lieux, modeles, natif, pistes, regles, regroupement
from .execution import reel
from .nommage import Nommeur, valide

VIDEO = {".mkv", ".mp4", ".avi", ".ogm", ".m4v", ".mov", ".wmv", ".flv", ".webm", ".ts", ".m2ts", ".mpg", ".mpeg", ".vob", ".rmvb", ".divx", ".3gp", ".ogv", ".asf"}
SOUS_TITRE = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup", ".smi"}
INFO = {".nfo"}
AUTRES = {".epub", ".pdf", ".rar", ".zip", ".7z", ".py", ".ini", ".txt", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".exe", ".dll", ".url", ".lnk", ".db",
          ".mp3", ".flac", ".m4a", ".wav", ".ogg", ".mka", ".docx", ".xlsx", ".json", ".xml", ".html", ".torrent", ".part", ".crdownload", ".!qb", ".iso", ".cbz", ".cbr", ".mobi", ".log", ".bat"}
CONNUES = VIDEO | SOUS_TITRE | INFO | AUTRES | set(genres.PAR_EXTENSION)
LANGUES = set("fr fre fra en eng vf vostfr jp ja jpn es spa de ger deu it ita pt por ptbr ar ara gre ell baq eus fin fil glg heb hrv hun ind kor may msa nob nor dut nld pol rum ron rus "
              "swe tha tur ukr vie chi zho cat cze ces dan bul srp slv slk french english".split())
MENTIONS = {"forced", "force", "forcé", "sdh", "cc", "full", "default", "signs", "complet"}
PISTE = re.compile(r"[\s._-]track(\d+)[\s._-]*\[?([a-z]{2,3})?\]?$", re.I)


def fin_sous_titre(stem):
    """« Série - 03.fr.forced » -> (« Série - 03 », « fr.forced »)."""
    m = PISTE.search(stem)
    if m:
        return stem[: m.start()], (m[2] or "").lower()
    reste, fin = stem, []
    while True:
        m = re.search(r"[\s._\-\[(]+([^\W_]+)[\])]?$", reste)
        x = m[1].lower() if m else ""
        num = x.isdigit() and len(x) == 1 and re.search(r"\.([a-z]{2,7})\.\d$", reste, re.I)
        if not m or not (x in LANGUES or x in MENTIONS or (num and num[1].lower() in LANGUES | MENTIONS)):
            break
        fin.insert(0, x)
        reste = reste[: m.start()]
    return (reste, ".".join(fin)) if reste.strip() else (stem, "")


SUR, VERIFIER, DOUBLON, EN_PLACE, IGNORE = "sur", "verifier", "doublon", "en_place", "ignore"


@dataclass
class Element:
    chemin: str                          # relatif à la racine
    taille: int
    date: int
    role: str                            # video, sous-titre, info, autre
    ext: str = ""
    ext_ajoutee: str = ""                # extension retrouvée par signature
    fiche: lecture.Fiche | None = None
    oeuvre: int | None = None
    etat: str = IGNORE
    raison: str = ""
    dest: str = ""
    parent: int | None = None            # vidéo accompagnée
    suffixe: str = ""                    # langue d'un sous-titre
    ensemble: str = ""                   # raison de ne pas démonter le dossier où il se trouve
    rac: int = 0                         # dossier choisi d'où il vient
    vers: int = 0                        # dossier choisi où il ira
    genre: str = "video"                 # voir genres.py
    lot: object = None                   # ce qui doit rester ensemble : une série, un dossier de factures
    regle: str = ""                      # règle de l'utilisateur appliquée
    racine: str = ""
    identique: str = ""                  # autre fichier au contenu identique
    voix: tuple | None = None            # langues des pistes audio, lues seulement pour départager des doublons
    multi: bool = False                  # plusieurs langues à l'écoute
    niveau: int = 0                      # dossiers propres à l'œuvre dans « dest », en partant de la fin
    mere: str = ""                       # dossier mère où il ira, compris dans « dest »
    abime: bool = False                  # début du fichier vide : téléchargement jamais terminé

    @property
    def nom(self):
        return self.chemin.rsplit("\\", 1)[-1]

    @property
    def dossier(self):
        return self.chemin.rpartition("\\")[0]

    @property
    def lieu(self):
        return self.rac, self.dossier

    @property
    def cle(self):
        """Chemin complet : identifie le fichier entre plusieurs disques."""
        return joindre(self.racine, self.chemin)


def joindre(racine, rel):
    return racine.rstrip("\\/") + "\\" + rel


@dataclass
class Analyse:
    racines: list
    elements: list
    oeuvres: list
    noms: list                           # nom d'affichage de chaque œuvre
    dossiers: set = field(default_factory=set)
    illisibles: list = field(default_factory=list)
    groupes: dict = field(default_factory=dict)     # destination -> [indices] en double
    accepte: set = field(default_factory=set)
    versions: dict = field(default_factory=dict)
    conseils: list = field(default_factory=list)    # que faire quand la place manque
    volumes: dict = field(default_factory=dict)     # {racine: (volume, libre, total)}
    a_copier: dict = field(default_factory=dict)    # {racine d'arrivée: octets venant d'un autre disque}
    choisies: int = 0                               # nombre de dossiers choisis ; un dossier d'arrivée peut s'ajouter à la suite
    arrivee: str = ""                               # dossier d'arrivée désigné par l'utilisateur
    occupes: set = field(default_factory=set)       # fichiers qui s'y trouvent déjà
    cible: tuple | None = None                      # (n° de racine, dossier dedans) du dossier d'arrivée
    meres: dict = field(default_factory=dict)       # {(racine, dossier): dossier mère}
    gardes: set = field(default_factory=set)        # dossiers mères : jamais retirés, même vides

    @property
    def racine(self):
        return self.racines[0]

    def compte(self):
        c = collections.Counter(e.etat for e in self.elements)
        v = collections.Counter(e.etat for e in self.elements if e.role == "video")
        return c, v


def _separer_ext(nom):
    t, p, e = nom.rpartition(".")
    if p and t and ("." + e.lower() in CONNUES or genres.VOLUME.match(nom)):
        return t, "." + e
    return nom, ""


def inventorier(racine, liste=None, regarder=True, rac=0):
    """liste : inventaire déjà fait [(genre, taille, date, chemin)] pour un plan à blanc."""
    brut = liste if liste is not None else natif.parcourir(racine)
    if brut is None:
        raise natif.ErreurNoyau(f"Dossier introuvable : {racine}")
    els, dossiers, ill = [], set(), []
    for g, taille, date, p in brut:
        if g == "D":
            dossiers.add(p)
        elif g == "X":
            ill.append(p)
        elif g == "F":
            nom = p.rsplit("\\", 1)[-1]
            stem, ext = _separer_ext(nom)
            x = ext.lower()
            role = "video" if x in VIDEO else "sous-titre" if x in SOUS_TITRE else "info" if x in INFO else "autre" if ext else "inconnu"
            e = Element(p, taille, date, role, ext, rac=rac, vers=rac, racine=str(racine), genre=genres.genre(nom, ext) or "systeme")
            if role == "inconnu":
                sig = natif.signature(Path(racine) / p) if regarder else None
                if sig:
                    e.role, e.ext_ajoutee, e.genre = "video", sig, "video"
            els.append(e)
    return els, dossiers, ill


def _annee(date):
    return (datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=date // 10)).year


def _heriter_annee(els):
    """Dans un même dossier, un titre sans année prend celle du fichier jumeau (même épisode, même titre d'épisode)."""
    connus = {}
    for e in els:
        f = e.fiche
        if f and f.annee and f.titre and f.episode and f.titre_ep:
            for d in (e.dossier, e.dossier.rpartition("\\")[0]):
                connus[(d, f.titre.lower(), f.saison, f.episode, f.titre_ep.lower())] = f.annee
    donne = {}
    for e in els:
        f = e.fiche
        if f and not f.annee and f.titre_ep:
            a = connus.get((e.dossier, f.titre.lower(), f.saison, f.episode, f.titre_ep.lower()))
            if a:
                donne[(e.dossier, f.titre.lower())] = a
    for e in els:
        f = e.fiche
        if f and not f.annee:
            f.annee = donne.get((e.dossier, f.titre.lower()))


def dedans(x, y):
    """Le dossier x est-il y, ou dans y ?"""
    return (x.rstrip("\\/") + "\\").lower().startswith((y.rstrip("\\/") + "\\").lower())


def _racines(r):
    """Dossiers choisis, sans répétition ni dossier contenu dans un autre."""
    l = []
    for x in [r] if isinstance(r, (str, Path)) else r:
        x = str(x)
        if x.lower().rstrip("\\/") not in [y.lower().rstrip("\\/") for y in l]:
            l.append(x)
    return [x for x in l if not any(x is not y and dedans(x, y) for y in l)]


def analyser(racines, base, memoire=None, reglages=None, liste=None, regarder=True, suivi=lambda t, p: None, accepte=(), versions=None, espaces=None, exclus=(), arrivee=("", ())):
    """racines : un dossier ou plusieurs, sur un ou plusieurs disques. liste : inventaires déjà faits, un par racine.

    accepte : chemins complets validés malgré un doute ; versions : {chemin complet: principal, etiquette, ecarter ou laisser}.
    espaces : {racine: (volume, octets libres, total)} à la place de ceux lus sur les disques.
    arrivee : (dossier où tout ranger, chemins déjà occupés dedans)."""
    corrections = memoire.corrections(base) if memoire else {}
    manuels = memoire.fichiers() if memoire else {}
    n = Nommeur(base, {**(memoire.reglages() if memoire else {}), **(reglages or {})})
    seul = isinstance(racines, (str, Path))
    racines = _racines(racines)
    listes = [liste] if seul else (liste or [None] * len(racines))
    els, dossiers, ill, lus, ignores = [], set(), [], [], []
    for r, racine in enumerate(racines):
        suivi(f"Lecture de {racine}", 0.02 + 0.2 * r / len(racines))
        ici, ds, x = inventorier(racine, listes[r], regarder, r)
        noms_d = collections.defaultdict(set)
        for e in ici:
            noms_d[e.dossier].add(e.nom.lower())
        ens = contexte.ensembles(noms_d)
        ignores.append(_ignores(racine, n.r["ignores"]))
        for e in ici:
            e.ensemble = contexte.dans(e.dossier.lower(), ignores[-1]) or contexte.dans(e.dossier, ens) or ""
        lus_r = [e for e in ici if e.role in ("video", "sous-titre", "info", "inconnu") and not e.ensemble]
        propres = []
        for e in lus_r:
            nom = e.nom[: len(e.nom) - len(e.ext)] if e.ext else e.nom
            if e.role == "sous-titre":
                nom, e.suffixe = fin_sous_titre(nom)
            propres.append(nom)
        suivi("L'IA lit les noms", 0.05 + 0.2 * r / len(racines))
        for e, f in zip(lus_r, lecture.lire(propres)):
            e.fiche = f
        dl = sorted({d.rsplit("\\", 1)[-1] for d in ds} | set(contexte.chaine("", racine)))
        contexte.completer(lus_r, dict(zip(dl, lecture.lire(dl, True))), racine)
        _heriter_annee(lus_r)
        els += ici
        lus += lus_r
        dossiers |= {joindre(racine, d) for d in ds}
        ill += [joindre(racine, d) for d in x]
    for e in lus:
        x = manuels.get(f"{e.nom}|{e.taille}")
        if x:
            s, ep, g, t = x
            e.fiche = replace(e.fiche, saison=s, episode=ep, genre=g, manuel=True, confiance=1.0, doutes=[], indices=max(2, e.fiche.indices), **(dict(titre=t, annee=None) if t else {}))
    for e in els:
        if e.cle in exclus:
            e.ensemble = "Laissé en place à votre demande."
    suivi("L'IA réunit les séries", 0.4)
    oeuvres = regroupement.regrouper(base, _titres(els), corrections)
    for i, o in enumerate(oeuvres):
        for t in o.titres:
            for j in t.fichiers:
                els[j].oeuvre = i
    a = Analyse(racines, els, oeuvres, n.nommer_oeuvres(oeuvres, els), dossiers, ill)
    a.accepte, a.versions, a.ignores, a.choisies = set(accepte), dict(versions or {}), ignores, len(racines)
    a.arrivee, a.occupes = arrivee
    if "video" in n.r["types"]:
        _ecouter(els, regarder, memoire, suivi)
    a.volumes = dict(espaces) if espaces else {r: (disques.volume(r), *disques.espace(r)) if regarder else (os.path.splitdrive(r)[0], 0, 0) for r in racines}
    placer(a, base, n, regarder, memoire.regles() if memoire else [], suivi)
    suivi("Terminé", 1.0)
    return a


def replacer(a, base, memoire, regarder, versions):
    """Refait seulement le plan après un choix de versions : ni les noms, ni les séries, ni les disques ne sont relus."""
    a.versions = dict(versions)
    placer(a, base, Nommeur(base, memoire.reglages()), regarder, memoire.regles())
    return a


def _ecouter(els, regarder, memoire, suivi):
    """Quelles vidéos ont plusieurs langues audio ? D'après leur nom, sinon d'après les pistes du fichier."""
    connus, neufs, muets = memoire.audio() if memoire else {}, {}, []
    for e in els:
        if e.role != "video" or e.ensemble or e.fiche is None or a_laisser(e):
            continue
        k = f"{e.taille}|{e.date}"
        x = pistes.selon_nom(e.nom)
        x = connus.get(k) if x is None else x
        if x is None:
            muets.append((e, k))
            continue
        e.multi = x
        if connus.get(k) != x:
            neufs[k] = x
    for i, (e, k) in enumerate(muets):
        if i % 10 == 0:
            suivi("Lecture des langues audio", 0.4 + 0.1 * i / len(muets))
        voix = _garder("voix", e, pistes.lire, e.cle)[0] if regarder else None
        e.multi = pistes.multi(voix, e.chemin)
        if voix is not None:
            neufs[k] = e.multi
    if memoire:
        memoire.retenir_audio(neufs)


def _ignores(racine, chemins):
    """{dossier relatif, en minuscules: raison} des dossiers que l'utilisateur a exclus de cette racine."""
    r = racine.rstrip("\\/") + "\\"
    return {c[len(r):].rstrip("\\/").lower(): "Dossier ignoré à votre demande." for c in chemins if dedans(c, racine) and len(c.rstrip("\\/")) > len(r) - 1}


def _titres(els):
    """Titres distincts des vidéos. Des années qui se suivent (2010, 2011, 2012...) désignent la même œuvre."""
    par = collections.defaultdict(lambda: collections.defaultdict(list))
    vids = [(i, e) for i, e in enumerate(els) if e.role in ("video", "inconnu") and e.fiche and e.fiche.titre and not e.ensemble and not a_laisser(e) and (e.role == "video" or e.fiche.episode)]
    cles = natif.cles([e.fiche.titre for _, e in vids])
    for (i, e), k in zip(vids, cles):
        par[k or e.fiche.titre][e.fiche.annee].append(i)
    out = []
    for k, ans in par.items():
        chaines, prec = [], None
        for a in sorted(x for x in ans if x):
            if prec is not None and a - prec <= 1 and any(els[i].fiche.episode for i in ans[a]):
                chaines[-1].append(a)
            else:
                chaines.append([a])
            prec = a
        blocs = [(c[0], [i for a in c for i in ans[a]]) for c in chaines]
        if None in ans:
            if len(blocs) == 1 and any(els[i].fiche.episode for i in blocs[0][1]) and any(els[i].fiche.episode for i in ans[None]):
                blocs[0][1].extend(ans[None])            # « Série 2026 » et « Série » : la même
            else:
                blocs.append((None, ans[None]))
        for a, ids in blocs:
            c = collections.Counter(els[i].fiche.titre for i in ids)
            t = regroupement.Titre(c.most_common(1)[0][0], a)
            for i in ids:
                f = els[i].fiche
                if f.saison:
                    t.saisons.add(f.saison)
                t.episodes += f.episode is not None or f.date is not None
                t.fansub += bool(f.groupe and f.brut.lstrip().startswith("[") and not lecture.LANGUE.search(f.groupe) and not lecture.SOURCE.search(f.groupe))
                if f.episode and not f.genre:
                    t.dernier = max(t.dernier, int(float(f.episode)))
                t.films += f.episode is None
                if f.genre:
                    t.genres.add(f.genre)
                t.dates.add(_annee(els[i].date))
                t.dossiers.add(els[i].lieu)
            t.fichiers = ids
            out.append(t)
    return out


def a_laisser(e):
    """Vidéos qui ne sont ni un épisode ni un film."""
    complet = e.fiche is not None and e.fiche.titre and e.fiche.indices >= 2
    if contexte.est_extrait(e.nom, "" if complet else e.dossier):   # « Bonus\\Série - Épisode EX [1080p] » est un vrai épisode
        return "Extrait, bande-annonce ou bonus : laissé en place."
    if contexte.est_personnel(e.nom[: len(e.nom) - len(e.ext)] if e.ext else e.nom):
        return "Vidéo personnelle ou capture d'écran : laissée en place."
    return ""


def _prefixes(a, n):
    """(œuvre, racine, dossier mère) -> dossier de catégorie déjà utilisé (« Séries\\Animés »), s'il y en a un."""
    vus = collections.defaultdict(collections.Counter)
    for e in a.elements:
        if e.role != "video" or e.oeuvre is None:
            continue
        pre, genre, mere = [], None, a.meres.get(e.lieu, "")
        for d in filter(None, e.dossier[len(mere):].split("\\")):
            c = contexte.categorie(d)
            if c not in ("film", "serie"):
                break
            pre.append(d)
            genre = c
        if pre and (genre == "film") == (e.fiche.episode is None and e.fiche.date is None):
            vus[(e.oeuvre, e.rac, mere)]["\\".join(pre)] += 1
    return {o: c.most_common(1)[0][0] for o, c in vus.items()} if n.r["categories"] else {}


def placer(a, base, n, regarder=False, mes_regles=(), suivi=lambda t, p: None):
    """Calcule l'état et la destination de chaque élément."""
    lieux.viser(a, dedans, lambda r: _ignores(r, n.r["ignores"]))
    types = set(n.r["types"])
    classeur = regles.Classeur(mes_regles)
    for e in a.elements:
        e.dest, e.raison, e.parent, e.etat, e.vers, e.lot, e.regle, e.identique, e.mere = "", "", None, IGNORE, e.rac, None, "", "", ""
        if e.role == "video":
            e.genre = "video"
        if e.ensemble or e.genre == "systeme":
            e.raison = e.ensemble or "Fichier du système."
        elif e.role == "video":
            e.raison = a_laisser(e)
            if e.raison:
                e.genre = "perso" if contexte.est_personnel(_stem(e)) else "video"
            elif "video" in types:
                _placer_video(a, base, n, e)
            else:
                e.raison = "Les vidéos ne sont pas cochées : laissée en place."
        elif e.role == "inconnu" and e.oeuvre is not None and "video" in types:
            e.etat, e.raison = VERIFIER, "Fichier sans extension connue : impossible de confirmer que c'est une vidéo."
    _placer_autres(a, n, regarder, types, classeur, suivi)
    if regarder:
        suivi("Recherche des copies identiques", 0.8)
        _identiques(a)
    _doublons(a, n, regarder)
    _repartir(a, n)
    lieux.choisir(a, base, n.r["lieu"], SUR, IGNORE)
    prefixes = _prefixes(a, n)
    for e in a.elements:
        if e.role == "video" and e.dest and e.genre == "video" and not e.regle:
            f = e.fiche
            e.dest = n.adapter(e.dest, prefixes.get((e.oeuvre, e.vers, e.mere), ""), joindre(a.racines[e.vers], e.mere), f.episode is None and not f.date)
        if e.dest and e.mere:
            e.dest = e.mere + "\\" + e.dest
    if "video" in types:
        if n.r["multi"]:
            _marquer(a)
    for e in a.elements:                                 # rien n'entre dans un dossier ignoré sans un « oui »
        if e.dest and e.etat == SUR and e.cle not in a.accepte and contexte.dans(e.dest.rpartition("\\")[0].lower(), a.ignores[e.vers]):
            e.etat, e.raison = VERIFIER, "Sa place serait dans un dossier que vous avez ignoré"
    if "video" in types:
        _accompagner(a, n)
    for e in a.elements:
        if e.etat == SUR and e.dest == e.chemin and e.vers == e.rac:
            e.etat = EN_PLACE
        elif e.etat == SUR and a.cible and e.vers == a.cible[0] and e.dest.lower() in a.occupes:
            e.etat, e.raison = VERIFIER, "Un autre fichier occupe déjà cette place dans le dossier d'arrivée"
    # Une place occupée par un fichier qui ne bouge pas : on demande. Chaque refus peut en entraîner d'autres.
    pris = {(e.rac, e.chemin.lower()): e for e in a.elements}
    change = True
    while change:
        change = False
        for e in a.elements:
            x = pris.get((e.vers, e.dest.lower())) if e.etat == SUR else None
            if x is not None and x is not e and x.etat != SUR:
                e.etat, e.raison, change = VERIFIER, "Un autre fichier occupe déjà cette place : " + x.nom, True
        vus = {}
        for e in a.elements:                             # deux fichiers pour une même place
            if e.etat in (SUR, EN_PLACE):
                x = vus.setdefault((e.vers, e.dest.lower()), e)
                if x is not e:
                    e.etat, e.raison, change = VERIFIER, "Un autre fichier irait à la même place : " + x.nom, True
    a.a_copier = collections.Counter()
    for e in a.elements:
        if e.etat == SUR and a.volumes[a.racines[e.vers]][0] != a.volumes[a.racines[e.rac]][0]:
            a.a_copier[a.racines[e.vers]] += e.taille


def _niveau(dest, nom):
    """Nombre de dossiers propres à l'œuvre : « Films » n'en est pas un, « Naruto\\Saison 01 » en fait deux."""
    ds = dest.split("\\")[:-1]
    return next((len(ds) - i for i, d in enumerate(ds) if nom.lower() in d.lower()), 0)


def _marquer(a):
    """« MULTi » à la fin du nom des vidéos à plusieurs langues audio, et des dossiers d'une œuvre qui n'ont que ça."""
    vids = [e for e in a.elements if e.role == "video" and e.genre == "video" and e.dest]
    propres = {}                                         # dossier d'une œuvre -> [vidéos sûres, vidéos en question]
    chemins = lambda e: ["\\".join(p[: i + 1]) for p in [e.dest.split("\\")[:-1]] for i in range(max(0, len(p) - e.niveau), len(p))] if e.regle != "écarté" else []
    for e in vids:
        for d in chemins(e):
            propres.setdefault((e.vers, d.lower()), ([], []))[e.etat != SUR].append(e.multi)
    tout = {d for d, (surs, autres) in propres.items() if all(surs or autres)}
    for e in vids:
        ds, p = {len(d.split("\\")) - 1 for d in chemins(e) if (e.vers, d.lower()) in tout}, e.dest.split("\\")
        if e.multi:
            t, _, x = p[-1].rpartition(".")
            p[-1] = f"{t}{pistes.MARQUE}.{x}"
        e.dest = "\\".join(x + pistes.MARQUE if i in ds else x for i, x in enumerate(p))


def _stem(e):
    return e.nom[: len(e.nom) - len(e.ext)] if e.ext else e.nom


def _placer_video(a, base, n, e):
    f = e.fiche
    if e.oeuvre is None:
        e.etat, e.raison = VERIFIER, "Aucun titre reconnu dans le nom."
        return
    o = a.oeuvres[e.oeuvre]
    e.lot = ("oeuvre", e.oeuvre)
    s = base.series[o.serie] if o.serie is not None else None
    dest, doute = n.destination(f, o, s, a.noms[e.oeuvre])
    e.dest = dest + (e.ext.lower() or e.ext_ajoutee) if dest else ""
    e.niveau = _niveau(dest, a.noms[e.oeuvre])
    doutes = ([o.raison] if not o.sur else []) + ([doute] if doute else []) + list(f.doutes)
    if s is None and not f.indices:
        doutes.append("Rien ne confirme que c'est une série ou un film")
    elif s is None and f.episode is None and not f.date and f.indices < 1 + bool(f.annee is None):
        doutes.append("Film ou vidéo personnelle ?")
    if f.confiance < 0.6:
        doutes.append("Lecture du nom peu sûre")
    if dest and e.cle in a.accepte:
        doutes = []
    e.etat, e.raison = (VERIFIER, " ; ".join(doutes)) if doutes or not dest else (SUR, "" if s else "Titre absent de la base : vérifiez qu'il n'existe pas sous un autre nom.")


def _placer_autres(a, n, regarder, types, classeur, suivi):
    """Tout ce qui n'est pas un épisode : livres, documents, photos... selon les cases cochées et les règles."""
    gs_regles = set()
    for r in classeur.regles:
        gs_regles |= set(r.genres or genres.GENRES)
    l = [e for e in a.elements if not e.ensemble and e.genre != "systeme" and e.role not in ("sous-titre", "info") and not (e.role == "inconnu" and e.etat == VERIFIER)]
    lus = []
    for i, e in enumerate(l):
        if e.genre not in types and e.genre not in gs_regles:
            if e.role != "video":
                e.raison = genres.GENRES[e.genre].nom + " : type non coché, laissé en place."
            continue
        if i % 50 == 0:
            suivi("Lecture des documents", 0.45 + 0.3 * i / len(l))
        if e.genre == "video" and e.role == "video":
            v = n.valeurs(a, e) if e.fiche else {}
        else:
            v = dict(_garder(("valeurs", e.genre, regarder, classeur.lit_texte), e, genres.valeurs, e, e.genre, a.racines[e.rac], regarder, classeur.lit_texte))
        t = " ".join(str(v.get(x) or "") for x in ("titre", "auteur")) + " " + v.get("texte", "")
        lus.append((e, v, t, regles.mots(_stem(e) + " " + e.dossier.replace("\\", " ") + " " + t) if classeur.apprises else []))
    classeur.preparer([x[3] for x in lus])
    pris = {}
    for e, v, t, sac in lus:
        r, sur, pourquoi = classeur.choisir(e.genre, e.ext, e.dossier, _stem(e), t, sac)
        if r is not None and e.genre == "video" and "video" not in r.genres:
            r = None                                     # une règle générale ne prend pas les séries par surprise
        if r is None and (e.genre not in types or e.genre == "video"):
            continue
        modele = r.modele if r else n.r["modeles"].get(e.genre) or genres.GENRES[e.genre].modele
        v["categorie"] = r.nom if r else ""
        e.regle = r.nom if r else ""
        volume = genres.VOLUME.match(e.nom)
        if volume:                                       # « film.part1.rar » : le nom de chaque volume est indispensable
            v["nom"] = volume[1]
        e.dest = modeles.remplir(modele, v, lambda x: valide(x, 120))
        if not e.dest:
            e.etat, e.raison = VERIFIER, "Le modèle de rangement ne donne aucun nom."
            continue
        if volume:
            d = e.dest.rpartition("\\")[0]
            e.dest = (d + "\\" if d else "") + e.nom
        else:
            e.niveau = _niveau(e.dest, a.noms[e.oeuvre]) if e.genre == "video" and e.oeuvre is not None else 0
            e.dest += e.ext.lower() if e.ext else ""
        doute = "" if sur else f"Peut-être « {r.nom} » : {pourquoi}"
        if v.get("devine"):
            doute = "Auteur et titre devinés d'après le nom"
        if e.cle in a.accepte:
            doute = ""
        e.etat, e.raison = (VERIFIER, doute) if doute else (SUR, f"Règle « {r.nom} » : {pourquoi}" if r else "")
        e.lot = ("dossier", "\\".join(e.dest.rpartition("\\")[0].split("\\")[:2]).lower())


def _identiques(a):
    """Fichiers au contenu identique, quels que soient leur nom, leur langue et leur disque."""
    par = collections.defaultdict(list)
    for e in a.elements:
        if e.taille > 0 and not e.ensemble and (e.dest or e.etat == VERIFIER) and e.role not in ("sous-titre", "info"):
            par[(e.taille, e.genre)].append(e)
    for l in par.values():
        if len(l) < 2:
            continue
        m = collections.defaultdict(list)
        for e in l:
            h = _garder("empreinte", e, natif.empreinte, e.cle)                   # début, milieu et fin ; en entier sous 3 Mo
            if h:
                m[h].append(e)
        for x in m.values():
            if len(x) > 1:
                for e in x:
                    e.identique = x[0].cle               # nom du groupe


def _doublons(a, n, regarder=False):
    a.groupes = {}
    par, cles = collections.defaultdict(list), collections.defaultdict(set)
    for i, e in enumerate(a.elements):
        if not e.dest or e.etat == VERIFIER and contexte.QUELLE in e.raison:      # pas un doublon tant que la saison n'est pas connue
            continue
        k = e.dest.rsplit(".", 1)[0].lower() if e.role == "video" else e.dest.lower()
        if e.identique and e.role != "video":            # même contenu sous un autre nom
            k = "=" + e.identique
        par[k].append(i)
        if e.identique:
            cles[e.identique].add(k)
    for e in a.elements:
        if e.identique and len(cles[e.identique]) > 1 and e.etat == SUR and e.cle not in a.accepte:
            x = next(x for x in a.elements if x.identique == e.identique and x is not e)
            e.etat, e.raison = VERIFIER, f"Même contenu que « {x.nom} », qui porte un autre titre ou un autre numéro"
    for k, ids in par.items():
        if len(ids) < 2:
            continue
        els = [a.elements[i] for i in ids]
        if els[0].role != "video" and not all(e.identique for e in els):
            pris = {}
            for e in sorted(els, key=lambda e: (e.rac, e.chemin)):   # deux « IMG_1.jpg » différentes : numérotées, pas en double
                t, p, x = e.dest.rpartition(".") if e.ext else (e.dest, "", "")
                c = pris[(e.vers, k)] = pris.get((e.vers, k), 0) + 1
                if c > 1 and not genres.VOLUME.match(e.nom):
                    e.dest = f"{t} ({c}){p}{x}"
            continue
        libres = []                                      # versions étiquetées lors d'un tri précédent : choix déjà fait
        for i in ids:
            e = a.elements[i]
            x = pistes.sans_marque(e.chemin)
            j = ("\\" + x.lower()).find("\\" + k + " [")
            if e.role == "video" and j >= 0 and re.search(r"\](?: \(\d+\))?(?: MULTi)?$", _stem(e)) and e.cle not in a.versions:
                e.dest, e.etat, e.raison = x[j:], SUR, "Autre version gardée."
            else:
                libres.append(i)
        ids = libres
        if len(ids) < 2:
            continue
        for i in ids:
            e = a.elements[i]
            if e.role == "video" and regarder:
                e.voix, e.abime = _garder("voix", e, pistes.lire, e.cle)
                e.multi = e.multi if e.voix is None else pistes.multi(e.voix, e.nom)
        ids.sort(key=lambda i: qualite(a.elements[i]), reverse=True)
        els = [a.elements[i] for i in ids]
        a.groupes[k] = ids
        if choisi(a, els):
            _appliquer_choix(a, els)
            continue
        disq = len({a.volumes[a.racines[e.rac]][0] for e in els})
        for e in els:
            if e.etat == SUR:
                quoi = "épisode" if e.role == "video" and e.fiche.episode else "film" if e.role == "video" else "fichier"
                e.etat, e.raison = DOUBLON, f"{len(ids)} versions du même {quoi}" + (f" sur {disq} disques" if disq > 1 else "")
                if e.identique:
                    e.raison += " (copie identique)" if e.taille <= 3 << 20 else " (copie identique probable)"


def choisi(a, els):
    """L'utilisateur a-t-il choisi pour ce doublon ? Une version arrivée ou disparue depuis repose la question."""
    return all(e.cle in a.versions for e in els) and any(a.versions[e.cle] == "principal" for e in els)


def _appliquer_choix(a, els):
    pris = set()
    for e in els:
        v = a.versions[e.cle]
        if v == "laisser":
            e.etat, e.raison, e.lot = IGNORE, "Autre version laissée en place à votre demande.", None
            continue
        e.etat, e.raison = SUR, ""
        if v in ("etiquette", "ecarter"):
            t, _, x = e.dest.rpartition(".")
            m = " ".join(z for z in (e.fiche.groupe, e.fiche.resolution) if z) if e.role == "video" else ""
            t += f" [{valide(m, 40)}]" if m or e.role == "video" and v == "etiquette" else ""
            t = t.replace("[Sans titre]", "[autre version]")
            if v == "ecarter":
                t, e.lot, e.raison = "_Doublons\\" + t, None, "Doublon mis de côté : à vous de le supprimer."
            d, c = t, 2
            while (e.rac if v == "ecarter" else None, d.lower()) in pris:
                d, c = f"{t} ({c})", c + 1
            pris.add((e.rac if v == "ecarter" else None, d.lower()))
            e.dest = f"{d}.{x}"
            e.regle = "écarté" if v == "ecarter" else e.regle


def _repartir(a, n):
    """Réunit sur un seul disque ce qui est éparpillé sur plusieurs."""
    a.conseils = []
    if a.choisies < 2 or a.cible or n.r["regrouper"] == "non":
        return
    vol = [a.volumes[r][0] for r in a.racines]
    lots, membres = collections.defaultdict(collections.Counter), collections.defaultdict(list)
    for e in a.elements:
        if e.etat == SUR and e.lot is not None:
            lots[e.lot][vol[e.rac]] += e.taille
            membres[e.lot].append(e)
    rac_de = lambda l, v: max((r for r in range(len(vol)) if vol[r] == v), key=lambda r: sum(e.rac == r for e in membres[l]))
    epars = {l: dict(c) for l, c in lots.items() if len(c) > 1}
    libres = {}
    for r, v in zip(a.racines, vol):
        libres[v] = a.volumes[r][1] - disques.reserve(a.volumes[r][2])
    s = n.r["regrouper"]
    if s not in ("espace", "copies"):
        s = next((v for r, v in zip(a.racines, vol) if r.lower().rstrip("\\") == s.lower().rstrip("\\")), "espace")
    choix, reste = disques.repartir(epars, libres, s)
    for l, m in membres.items():
        v = choix.get(l, next(iter(lots[l])) if len(lots[l]) == 1 else None)
        if v is not None:                                # aussi : deux dossiers choisis sur un même disque
            r = rac_de(l, v)
            for e in m:
                e.vers = r
    noms_v = {}
    for r, v in zip(a.racines, vol):
        noms_v.setdefault(v, os.path.splitdrive(r)[0] or r)
    en_double = collections.Counter()
    for ids in a.groupes.values():
        for i in ids[1:]:
            en_double[vol[a.elements[i].rac]] += a.elements[i].taille
    nom_lot = lambda l: f"« {a.noms[l[1]]} »" if l[0] == "oeuvre" else f"« {l[1]} »"
    a.conseils = disques.conseils(epars, choix, libres, reste, nom_lot, noms_v, en_double)


def cle_titre(texte, annee):
    """Clé sous laquelle une correction de titre est retenue."""
    return regroupement.cle_correction(regroupement.Titre(texte, annee, natif_cle(texte)))


def operations(a):
    """Déplacements à faire, en chemins complets : [(de, vers, taille, date)]."""
    return [(e.cle, joindre(a.racines[e.vers], e.dest), e.taille, e.date) for e in a.elements if e.etat == SUR and e.dest and (e.dest != e.chemin or e.vers != e.rac)]


def qualite(e):
    """La meilleure version d'abord : fichier sain, plusieurs langues à l'écoute, puis définition, version et poids."""
    f = e.fiche
    if f is None:
        return (0 if re.search(r"(_\d| \(\d+\)| - Copie(?: \(\d+\))?)$", _stem(e)) else 1, 0, 0, -len(e.nom))
    r = int(re.sub(r"\D", "", f.resolution) or 0)
    copie = bool(re.search(r"(_\d| \(\d\)|- Copie)$", f.brut))
    return (not e.abime, e.multi, 0 if copie else 1, r, f.version, e.taille)


def _accompagner(a, n):
    """Sous-titres et .nfo : suivent leur vidéo."""
    vids = [(i, e) for i, e in enumerate(a.elements) if e.role == "video"]
    par_dossier, par_num, par_sous = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for i, e in vids:
        par_dossier[e.lieu].append(i)
        if e.oeuvre is not None:
            f = e.fiche
            par_num[(e.oeuvre, f.saison if f.saison is not None else 1, f.episode, f.genre)].append(i)
            par_sous[(e.oeuvre, f.saison if f.saison is not None else 1)].append(i)
    titres = {}
    for i, e in vids:
        if e.oeuvre is not None:
            titres.setdefault((natif_cle(e.fiche.titre), e.fiche.annee), e.oeuvre)
            titres.setdefault((natif_cle(e.fiche.titre), None), e.oeuvre)
    groupes = collections.defaultdict(list)
    for e in a.elements:
        if e.role not in ("sous-titre", "info"):
            continue
        if e.fiche is None or e.ensemble:
            e.raison = e.ensemble or e.raison
            continue
        stem = (e.nom[: -len(e.ext)] if e.ext else e.nom).lower()
        v = None
        for d in (e.dossier, e.dossier.rpartition("\\")[0]):       # le plus proche d'abord, puis le nom commun le plus long
            for i in par_dossier.get((e.rac, d), ()):
                x = _stem(a.elements[i]).lower()
                if stem.startswith(x) and not stem[len(x):len(x) + 1].isalnum() and (v is None or len(x) > len(_stem(a.elements[v]))):
                    v = i
            if v is not None:
                break
            sans0 = lambda t: re.sub(r"0+(?=\d)", "", t)          # « Mushishi 1.srt » et « Mushishi 01.mkv »
            c = [i for i in par_dossier.get((e.rac, d), ()) if sans0(_stem(a.elements[i]).lower()) == sans0(stem)]
            if len(c) == 1:
                v = c[0]
                break
        f = e.fiche
        o = titres.get((natif_cle(f.titre), f.annee)) if f.titre else None
        s = f.saison if f.saison is not None else 1
        if v is None and o is not None:
            sans = [i for i, x in vids if x.oeuvre == o and x.fiche.episode is None] if f.episode is None else []
            c = par_num.get((o, s, f.episode, f.genre)) or (par_num.get((o, s, f.episode, None)) if f.episode else None) or sans
            if e.role == "sous-titre" or f.episode:
                v = _preferer(a, c, e)
            elif par_sous.get((o, s)):                    # .nfo d'une saison entière
                x = a.elements[par_sous[(o, s)][0]]
                if x.etat in (SUR, EN_PLACE, DOUBLON) and x.dest:
                    e.dest, e.etat, e.vers, e.mere = x.dest.rpartition("\\")[0] + "\\" + e.nom, SUR, x.vers, x.mere
                    continue
        if v is None and e.role == "info":                # .nfo au milieu d'une seule œuvre
            ici = [a.elements[i] for i in par_dossier.get(e.lieu, ())]
            if ici and len({x.oeuvre for x in ici}) == 1 and all(x.dest and x.etat in (SUR, EN_PLACE, DOUBLON) for x in ici):
                e.dest, e.etat, e.vers, e.mere = ici[0].dest.rpartition("\\")[0] + "\\" + e.nom, SUR, ici[0].vers, ici[0].mere
                continue
        if v is None and e.role == "sous-titre" and len(par_dossier.get(e.lieu, ())) == 1:
            v = par_dossier[e.lieu][0]
        if v is None:
            e.raison = "Aucune vidéo correspondante : laissé en place."
            continue
        x = a.elements[v]
        e.parent, e.oeuvre = v, x.oeuvre
        if x.etat not in (SUR, EN_PLACE) or not x.dest:
            e.etat, e.raison = x.etat, "Suit sa vidéo : " + x.nom
            continue
        e.etat, e.vers = SUR, x.vers
        groupes[(v, e.ext.lower())].append(e)
    # Même nom que la vidéo, à la lettre : c'est ainsi que les lecteurs et téléviseurs chargent les sous-titres.
    for (v, ext), l in groupes.items():
        base_d = a.elements[v].dest.rsplit(".", 1)[0]
        pris = set()
        for e in sorted(l, key=lambda e: (e.suffixe, _naturel(e.nom))):
            suf = "." + e.suffixe if e.suffixe and (len(l) > 1 or n.r["langue_sous_titre"]) else ""
            d, c = base_d + suf + ext, 2
            while d.lower() in pris:
                d, c = f"{base_d}{re.sub(r'[.][0-9]$', '', suf)}.{c}{ext}", c + 1
            pris.add(d.lower())
            e.dest = d


_lus = {}


def _garder(quoi, e, f, *args):
    """Résultat gardé tant que le fichier ne change pas : recalculer un plan ne relit pas les disques."""
    k = quoi, e.cle, e.taille, e.date
    if k not in _lus:
        _lus[k] = f(*args)
    return _lus[k]


_cles = {}


def _naturel(t):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t.lower())]


def natif_cle(t):
    if t not in _cles:
        _cles[t] = natif.cles([t])[0]
    return _cles[t]


def _preferer(a, ids, e):
    if not ids:
        return None
    return max(ids, key=lambda i: (a.elements[i].lieu == e.lieu, a.elements[i].rac == e.rac, a.elements[i].etat == SUR, qualite(a.elements[i])))
