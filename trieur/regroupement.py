"""Réunit les titres lus sur le disque en œuvres.

Les titres distincts (quelques centaines) sont comparés à la base, puis entre eux.
L'arbitre donne une probabilité ; le contexte (année, saison, voisins de dossier,
autres titres du disque) la fait monter ou descendre. Dans le doute, on demande.
"""
import collections
import math
import re
from dataclasses import dataclass, field

from . import natif

SUR = 2.2          # score logarithmique d'un rattachement accepté
MARGE = 1.0        # avance exigée sur la deuxième œuvre possible
PISTE = -0.6       # au-dessus : proposé à l'utilisateur sans être appliqué
LOCAL_SUR = 0.93   # deux titres absents de la base
LOCAL_PISTE = 0.55
FRANCAIS = re.compile(r"\b(?:les?|la|du|des|de|et|une?)\b|\b[ld]['’]", re.I)
OUTILS = set("the a an of and le la les l un une de du des d et no wa ga ni wo".split())


@dataclass
class Titre:
    """Un titre tel qu'il apparaît sur le disque, avec le contexte de ses fichiers."""
    texte: str
    annee: int | None
    cle: str = ""
    saisons: set = field(default_factory=set)
    episodes: int = 0                   # nombre de fichiers numérotés
    films: int = 0
    genres: set = field(default_factory=set)
    dates: set = field(default_factory=set)
    dossiers: set = field(default_factory=set)
    fichiers: list = field(default_factory=list)
    fansub: int = 0                     # noms à la façon des équipes de sous-titrage d'animés
    dernier: int = 0                    # plus grand numéro d'épisode


@dataclass
class Oeuvre:
    nom_local: str
    serie: int | None = None
    annee: int | None = None            # précisée si elle sert à distinguer deux œuvres
    titres: list = field(default_factory=list)
    sur: bool = True
    raison: str = ""
    pistes: list = field(default_factory=list)   # [(texte, identifiant de série ou None, clé locale)]


def cle_correction(t):
    """« One Piece (2023) » et « One Piece » se corrigent séparément."""
    return f"{t.cle}|{t.annee}" if t.annee else t.cle


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def natif_mots(t):
    return re.findall(r"[^\W_]+", t)


def _appuis(base, t, s):
    """Ce qui, en dehors du titre, confirme que le fichier vient bien de cette série."""
    ans = s.annees()
    recente = max(t.dates) if t.dates else None
    hautes = {x for x in t.saisons if x > 1}
    return ((t.annee in ans if t.annee else bool(recente and ans and min(abs(recente - a) for a in ans) <= 1))
            + bool(hautes and s.genre == "S" and hautes <= set(s.saisons)) + bool(t.fansub)
            + (t.dernier >= 60 and max((n for _, n in s.saisons.values()), default=0) >= t.dernier))     # rares sont les séries aussi longues


def _score(base, t, c, serie_locales, dossier_series, unique, principal):
    """Score d'un candidat, contexte compris.

    La base ne connaît que l'animation : « Loki » ou « The Shield » peuvent désigner
    tout autre chose. Un titre court, un simple synonyme ou un titre incomplet doivent
    donc être confirmés par autre chose que leur ressemblance."""
    s = base.series[c.serie]
    lev, cq, cc, pre = c.mesures
    exact = lev >= 0.999
    mots = [m for m in natif_mots(t.texte.lower()) if m not in OUTILS]
    appuis = _appuis(base, t, s) + c.famille
    voisin = c.serie in serie_locales or c.serie in dossier_series
    v = logit(c.p) + 0.15 * math.log(1 + s.poids) + (3 if exact else 0)
    titre = exact and t.cle in base.cles_titre[c.serie]
    if titre:
        v += 2 + (t.cle == base.cles_titre[c.serie][0])          # son titre principal, pas un simple synonyme
    if not exact and lev < 0.9 and cq < 0.85 and cc < 0.85:
        v -= 2.5                        # chacun a des mots que l'autre n'a pas
    if unique and cq >= 0.99 and len(mots) >= 2:
        v += 2                          # titre abrégé que contient une seule œuvre
    if exact and t.cle != base.cles_titre[c.serie][0] and not appuis and not voisin:
        if len(mots) <= 1:
            v -= 8.5
        elif not titre and not (FRANCAIS.search(t.texte) and s.poids >= 8):
            v = min(v - 6, SUR - 0.1)   # titre anglais secondaire : peut être une série ou un drama du même nom
    ans = s.annees()
    if t.annee and ans:
        e = min(abs(a - t.annee) for a in ans)
        v += 1.5 if e == 0 or (exact and e == 1) else -20   # remake ou adaptation
    recente = max(t.dates) if t.dates else None
    if recente and ans and not t.annee:
        ecart = min(abs(recente - a) for a in ans)
        v += 1.2 if ecart <= 1 else (-0.6 if not exact else 0)
    hautes = {x for x in t.saisons if x > 1}
    if hautes and s.genre == "S":
        finie = not recente or not ans or recente - max(ans) > 3      # plus de nouvelle saison à attendre
        v += 1.5 if hautes <= set(s.saisons) else -1.5 if not exact else -9 if finie and not c.famille else -0.3
    if t.episodes and s.genre == "F" and "film" not in t.genres:
        v -= 10
    elif s.genre == "O" and not t.genres and (hautes or t.episodes > 1 or (t.saisons and not appuis)):
        v -= 10 if hautes or not appuis and t.saisons else 2
    elif not t.episodes and t.films:
        v += 1 if s.genre == "F" else -4 if s.genre == "S" and max((n for _, n in s.saisons.values()), default=0) > 1 else 0
    longueur = max((n for _, n in s.saisons.values()), default=0)
    if t.dernier and s.genre == "S" and longueur and len(s.saisons) == 1 and t.dernier > longueur and s.annees() and recente and recente - max(s.annees()) > 0 and not c.famille:
        v -= 3                          # plus d'épisodes que cette série n'en a eu
    # Le voisinage n'aide que les abréviations : « Naruto Shippuden » n'est pas « Naruto ».
    if (exact or cq >= 0.9) and (titre or not principal):
        v += 2.0 * (c.serie in serie_locales) + 1.0 * (c.serie in dossier_series)
    datee = bool(t.annee and t.annee in ans) or bool(not t.annee and recente and ans and min(abs(recente - a) for a in ans) <= 1)
    if not exact and lev < 0.93 and not voisin and (len(mots) <= 1 or (len(mots) <= 3 and not (datee or t.fansub))):
        v = min(v, SUR - 0.1)           # titre incomplet et trop court : on demande
        if not (pre == 1 and (appuis or len(mots) > 1)):
            v = min(v, PISTE - 0.1)     # ressemblance sans intérêt : ne pas déranger
    if exact and not titre and not appuis and not voisin and len(mots) <= 1:
        v = min(v, PISTE - 0.1)         # « Dark » : simple synonyme d'un mot, le nom d'origine reste le bon
    return v


def _familles(base, t, l):
    """« Demon Slayer » nomme la série et chacun de ses arcs : garder la série."""
    exacts = [c for c in l if c.mesures[0] >= 0.999]
    for c in exacts:
        c.famille = False
    r = set()
    for c in exacts:
        k = base.cles_titre[c.serie][0]
        for x in exacts:
            q = base.cles_titre[x.serie][0]
            if t.cle in base.cles_titre[c.serie] or (t.annee and t.annee in base.series[c.serie].annees() and t.annee not in base.series[x.serie].annees()):
                continue                                 # c'est bien cet arc qui est nommé
            if x is not c and len(q) >= 5 and len(q) < len(k) and k.startswith(q) and base.series[x.serie].genre == "S":
                x.famille = True
                r.add(id(c))
    return [c for c in l if id(c) not in r]


def _voisins(titres):
    """Dossiers qui ne contiennent que peu de titres : ils disent quelque chose."""
    par = collections.defaultdict(set)
    for i, t in enumerate(titres):
        for d in t.dossiers:
            par[d].add(i)
    return {d: x for d, x in par.items() if len(x) <= 4}


def regrouper(base, titres, corrections=None):
    """-> [Oeuvre]. corrections : {clé du titre: ("serie", id) | ("nom", texte)}"""
    corrections = corrections or {}
    for t, k in zip(titres, natif.cles([t.texte for t in titres])):
        t.cle = k
    cands = [_familles(base, t, l) for t, l in zip(titres, base.candidats([t.texte for t in titres]))]
    choix, scores = {}, {}
    voisins = _voisins(titres)
    for i, t in enumerate(titres):
        k = cle_correction(t)
        if k in corrections:
            choix[i] = corrections[k]
    for tour in range(3):                                # chaque rattachement sûr aide les suivants
        locales = collections.Counter(v[1] for v in choix.values() if v[0] == "serie")
        change = False
        for i, t in enumerate(titres):
            if i in choix:
                continue
            autour = {choix[j][1] for d in t.dossiers for j in voisins.get(d, ()) if j != i and j in choix and choix[j][0] == "serie"}
            pleins = [c.serie for c in cands[i] if c.mesures[1] >= 0.9]
            unique = bool(pleins) and all(_doublon(base, pleins[0], s) for s in pleins[1:])
            principal = any(c.mesures[0] >= 0.999 and t.cle in base.cles_titre[c.serie] for c in cands[i])
            l = sorted(((_score(base, t, c, locales, autour, unique, principal), c) for c in cands[i][:20]), key=lambda x: -x[0])
            # la même œuvre peut figurer deux fois dans la base sous le même nom : ne pas la compter comme rivale
            scores[i] = l
            if not l:
                continue
            v, c = l[0]
            rivaux = [w for w, x in l[1:] if not _doublon(base, c.serie, x.serie)
                      and not (c.mesures[0] >= 0.999 and base.series[x.serie].poids * 3 <= base.series[c.serie].poids)]
            if v >= SUR and v - (rivaux[0] if rivaux else -9) >= MARGE:
                choix[i] = ("serie", c.serie)
                change = True
        if not change:
            break
    # --- œuvres ---
    oeuvres, par_serie, restants = [], {}, []
    for i, t in enumerate(titres):
        if i in choix and choix[i][0] == "serie":
            s = choix[i][1]
            r = next((x for x in par_serie if x == s or _doublon(base, x, s)), None)
            if r is None:
                par_serie[s] = Oeuvre(t.texte, serie=s)
                oeuvres.append(par_serie[s])
                r = s
            par_serie[r].titres.append(t)
        elif i in choix:
            nom = choix[i][1]
            o = next((x for x in oeuvres if x.serie is None and x.nom_local.lower() == nom.lower()), None)
            if not o:
                o = Oeuvre(nom, annee=t.annee)
                oeuvres.append(o)
            o.titres.append(t)
        else:
            restants.append(i)
    # --- titres absents de la base : comparés entre eux ---
    pere = {i: i for i in restants}

    def racine(i):
        while pere[i] != i:
            i = pere[i]
        return i

    paires = [(i, j) for x, i in enumerate(restants) for j in restants[x + 1:]
              if not (titres[i].annee and titres[j].annee and abs(titres[i].annee - titres[j].annee) > 1)]
    pistes = collections.defaultdict(list)
    if paires:
        txt = [(titres[i].texte, titres[j].texte) if len(titres[i].cle) <= len(titres[j].cle) else (titres[j].texte, titres[i].texte) for i, j in paires]
        for (i, j), p in zip(paires, base.meme_titre(txt)):
            if p >= LOCAL_SUR:
                pere[racine(j)] = racine(i)
            elif p >= LOCAL_PISTE:
                pistes[i].append((titres[j].texte, None, titres[j].cle))
                pistes[j].append((titres[i].texte, None, titres[i].cle))
    groupes = collections.defaultdict(list)
    for i in restants:
        groupes[racine(i)].append(i)
    for g in groupes.values():
        ts = [titres[i] for i in g]
        chef = max(ts, key=lambda t: (len(t.fichiers), len(t.texte)))
        o = Oeuvre(chef.texte, titres=ts, annee=next((t.annee for t in ts if t.annee), None))
        prop = []
        for i in g:
            for v, c in scores.get(i, [])[:3]:
                if t_exact(base, titres[i], c):
                    continue                             # même nom de toute façon : rien à demander
                if v >= PISTE and c.serie not in [p[1] for p in prop]:
                    prop.append((base.series[c.serie].romaji, c.serie, None))
            prop += [p for p in pistes[i] if p[2] not in {t.cle for t in ts}]
        if prop:
            o.sur, o.pistes = False, prop[:4]
            o.raison = "Titre proche d'une autre œuvre : " + prop[0][0]
        oeuvres.append(o)
    return oeuvres


def t_exact(base, t, c):
    return t.cle == base.cles_titre[c.serie][0]


def _doublon(base, a, b):
    """Deux entrées de la base qui décrivent la même œuvre (même nom, même époque)."""
    if a == b:
        return True
    k = (a, b) if a < b else (b, a)
    r = base.doublons.get(k)
    if r is None:
        r = base.doublons[k] = _meme_entree(base.series[a], base.series[b])
    return r


def _meme_entree(x, y):
    if (x.genre == "F") != (y.genre == "F") or (x.genre == "O") != (y.genre == "O"):
        return False
    ax, ay = x.annees(), y.annees()
    if ax and ay and not any(abs(a - b) <= 1 for a in ax for b in ay):
        return False
    norm = lambda n: re.sub(r"[\W_]+", "", n).lower()
    # Le titre principal de l'une doit figurer chez l'autre : deux arcs partagent souvent un simple surnom (« Demon Slayer »).
    return norm(x.romaji) in map(norm, y.noms) or norm(y.romaji) in map(norm, x.noms)
