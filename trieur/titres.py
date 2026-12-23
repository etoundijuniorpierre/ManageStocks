"""Base de titres et arbitre : à quelle œuvre appartient un titre lu ?"""
import array
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import natif


@dataclass(slots=True)
class Serie:
    romaji: str
    anglais: str = ""
    francais: str = ""
    genre: str = "S"                    # S série, F film, O OAV ou spécial
    annee: int = 0
    saisons: dict = field(default_factory=dict)   # n° -> (année, nombre d'épisodes)
    poids: int = 1
    noms: list = field(default_factory=list)
    etranger: bool = False              # ni japonaise ni connue sous un nom japonais

    def annees(self):
        return {a for a, _ in self.saisons.values() if a} | ({self.annee} if self.annee else set())


@dataclass
class Candidat:
    serie: int
    p: float                            # probabilité donnée par l'arbitre
    nom: str
    mesures: tuple
    famille: bool = False               # d'autres entrées de la base sont des arcs de celle-ci


def variables(m, longueur):
    lev, cq, cc, pre = m
    return [lev, cq, cc, float(pre == 1), float(pre == 2), min(longueur, 30) / 30, lev * lev, cq * cc, min(cq, cc), max(cq, cc)]


class Arbitre:
    """Perceptron à une couche cachée : ressemblances -> probabilité « même œuvre »."""
    def __init__(self, chemin):
        d = json.loads(Path(chemin).read_text(encoding="utf-8"))
        self.a, self.b, self.c, self.d = d["a"], d["b"], d["c"], d["d"]

    def __call__(self, m, longueur):
        x = variables(m, longueur)
        h = [max(0.0, sum(w * v for w, v in zip(l, x)) + b) for l, b in zip(self.a, self.b)]
        z = sum(w * v for w, v in zip(self.c, h)) + self.d
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


class BaseTitres:
    def __init__(self, dossier=None, alias=()):
        d = Path(dossier or natif.DONNEES)
        natif.charger_modele(d)
        self.arbitre = Arbitre(d / "arbitre.json")
        self.series = []
        for l in natif.lire_xz(d / "titres.xz").split("\n"):
            c = l.split("\t")
            sa = {}
            for x in c[5].split(","):
                if x:
                    s, a, n = x.split(":")
                    sa[int(s)] = (int(a), int(n))
            self.series.append(Serie(c[0], c[1], c[2], c[3][0], int(c[4]), sa, int(c[6]), c[7:], "x" in c[3]))
        k = natif.cles([s.romaji for s in self.series] + [s.anglais or s.romaji for s in self.series])
        n = len(self.series)
        self.doublons = {}                               # paires déjà comparées par regroupement
        self.cles_titre = [(k[i], k[n + i]) for i in range(n)]
        self.par_romaji = {}
        for i, s in enumerate(self.series):
            self.par_romaji.setdefault((s.romaji, s.annee), i)
        self._homonymes = {}
        for i, s in enumerate(self.series):
            self._homonymes.setdefault(self.cles_titre[i][0], []).append(s)
        self.indexer(alias)

    def homonymes(self, romaji):
        """Séries qui portent exactement ce titre (un remake, par exemple)."""
        return self._homonymes.get(natif.cles([romaji])[0], [])

    def indexer(self, alias=()):
        """alias : [(nom, identifiant de série)] appris en ligne ou par correction."""
        alias = [(n, i) for n, i in alias if n and "\n" not in n and 0 <= i < len(self.series)]
        self.noms = [n for s in self.series for n in s.noms] + [n for n, _ in alias]
        self.serie_de = array.array("I", [i for i, s in enumerate(self.series) for _ in s.noms] + [i for _, i in alias])
        natif.indexer(self.noms)

    def candidats(self, titres, k=40):
        """Pour chaque titre, les séries possibles, la plus probable d'abord."""
        titres = list(titres)
        out = []
        for t, c, cle in zip(titres, natif.chercher(titres, k), natif.cles(titres)):
            m = {}
            for i, mes in c:
                s, nom = self.serie_de[i], self.noms[i]
                p = 0.995 if mes[0] >= 0.999 else min(0.99, self.arbitre(mes, len(cle)))
                if s not in m or p > m[s].p:
                    m[s] = Candidat(s, p, nom, mes)
            out.append(sorted(m.values(), key=lambda x: (-x.p, -self.series[x.serie].poids)))
        return out

    def meme_titre(self, paires):
        """Probabilité que deux titres quelconques désignent la même œuvre."""
        paires = list(paires)
        c = natif.cles([a for a, _ in paires])
        return [1.0 if m[0] >= 0.999 else self.arbitre(m, len(k)) for m, k in zip(natif.comparer(paires), c)]
