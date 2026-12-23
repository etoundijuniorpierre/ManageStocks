"""Mesure l'application sur les vrais noms du disque (réponses attendues écrites à la main).

    python -X utf8 tests/mesurer.py

La liste (tests/donnees/noms_reels.txt, un chemin par ligne) et ses réponses (verite.py, verite.txt) sont
personnelles : elles ne sont pas publiées avec le programme.
"""
import collections
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]
try:
    import verite                                       # liste personnelle, non publiée
except ImportError:
    verite = None
from trieur import analyse, titres


def liste_factice(noms, annee=2026):
    date = (annee - 1601) * 31556952 * 10**7 + 10**14
    dossiers = {str(Path(n).parent) for n in noms} - {"."}
    dossiers |= {str(p) for d in dossiers for p in Path(d).parents} - {"."}
    return [("D", 0, 0, d) for d in sorted(dossiers)] + [("F", 1000 + i, date, n) for i, n in enumerate(noms)]


def mesurer(base):
    noms = [l for l in (ICI / "donnees" / "noms_reels.txt").read_text(encoding="utf-8").splitlines() if l]
    t = time.time()
    a = analyse.analyser("D:/Videos", base, liste=liste_factice(noms), regarder=False)
    duree = time.time() - t
    vids = [e for e in a.elements if e.role == "video"]
    att = [verite.attendu(e.nom.rsplit(".", 1)[0]) for e in vids]
    majoritaire = {}
    for o in {e.oeuvre for e in vids}:
        majoritaire[o] = collections.Counter(x["oeuvre"] for e, x in zip(vids, att) if e.oeuvre == o).most_common(1)[0][0]
    # Une œuvre éclatée en deux dossiers compte comme une erreur pour les fichiers du plus petit.
    principal = {}
    for x in {x["oeuvre"] for x in att}:
        principal[x] = collections.Counter(e.oeuvre for e, y in zip(vids, att) if y["oeuvre"] == x).most_common(1)[0][0]
    r = collections.Counter()
    erreurs = []
    for e, x in zip(vids, att):
        f = e.fiche
        num = f.episode == x["episode"] and (f.saison == x["saison"] or (x["saison"] in (1, None) and f.saison is None))
        oeuvre = e.oeuvre is not None and majoritaire[e.oeuvre] == x["oeuvre"] and principal[x["oeuvre"]] == e.oeuvre
        r["total"] += 1
        r["numeros"] += num
        r["oeuvre"] += oeuvre
        if e.etat in (analyse.SUR, analyse.DOUBLON, analyse.EN_PLACE):
            r["sur"] += 1
            r["sur_juste"] += num and oeuvre
            if not (num and oeuvre):
                erreurs.append(e.chemin)
    par = collections.defaultdict(set)
    for e, x in zip(vids, att):
        par[x["oeuvre"]].add(e.oeuvre)
    r["oeuvres"], r["entieres"] = len(par), sum(len(v) == 1 for v in par.values())
    return a, r, erreurs, duree, {k: v for k, v in par.items() if len(v) > 1}


if __name__ == "__main__":
    b = titres.BaseTitres()
    a, r, err, d, sep = mesurer(b)
    print(f"{r['total']} vidéos analysées en {d:.1f} s")
    print(f"saison et épisode justes : {r['numeros']} ({100 * r['numeros'] / r['total']:.1f} %)")
    print(f"bonne œuvre              : {r['oeuvre']} ({100 * r['oeuvre'] / r['total']:.1f} %)")
    print(f"classées sans demander   : {r['sur']}, dont justes {r['sur_juste']} ({100 * r['sur_juste'] / r['sur']:.2f} %)")
    print(f"œuvres réunies en entier : {r['entieres']} / {r['oeuvres']}")
    for e in err:
        print("  ERREUR", e)
    for k, v in sep.items():
        print("  SÉPARÉE", k, [a.noms[i] if i is not None else None for i in v])
