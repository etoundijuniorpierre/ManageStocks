"""Mesure l'application sur des contextes éloignés du disque de départ.

    python -X utf8 tests/contextes.py contextes_a.txt [-v]
"""
import collections
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]
import mesurer
from trieur import analyse, natif, titres

SUITE = re.compile(r"\{(\d+)\.\.(\d+)\}")


def charger(nom):
    """-> {contexte: [(chemin, titres acceptés, saison, épisode, genre)]}"""
    r, ctx = collections.OrderedDict(), ""
    for l in (ICI / "donnees" / nom).read_text(encoding="utf-8").splitlines():
        if l.startswith("=="):
            ctx = l[2:].strip()
        elif l and l[0] != "#":
            p, t, s, e, g = [x.strip() for x in l.rsplit("|", 4)]
            m = SUITE.search(p)
            for k in ([str(i).zfill(len(m[1])) for i in range(int(m[1]), int(m[2]) + 1)] if m else [""]):
                ep = None if e == "-" else str(int(e.replace("{}", k or "0")))
                r.setdefault(ctx, []).append((p[: m.start()] + k + p[m.end():] if m else p, [x.strip() for x in t.split(" = ")], None if s == "-" else int(s), ep, g))
    return r


def mesurer_contexte(base, cas):
    a = analyse.analyser("X:\\", base, liste=mesurer.liste_factice([c[0] for c in cas], 2024), regarder=False)
    par = {e.chemin: e for e in a.elements}
    r, err = collections.Counter(), []
    for p, ts, s, ep, g in cas:
        e = par[p]
        r["total"] += 1
        sur = e.etat in (analyse.SUR, analyse.DOUBLON, analyse.EN_PLACE)
        if g == "laisser":
            juste = not sur
        else:
            f = e.fiche
            num = f.episode == ep and (f.saison or 1) == (s or f.saison or 1)
            nom = a.noms[e.oeuvre] if e.oeuvre is not None else ""
            k = natif.cles(ts + [re.sub(r" \(\d{4}\)$", "", nom), nom])
            titre = nom and (k[-1] in k[:-2] or (k[-2] in k[:-2] and not re.search(r"\(\d{4}\)$", ts[0])))
            juste = bool(num and titre)
        r["juste"] += juste and (sur or g == "laisser")
        r["sur"] += sur
        r["sur_faux"] += sur and not juste
        r["demande"] += (not sur) and g != "laisser"
        if not juste or (not sur and g != "laisser"):
            err.append(("FAUX " if sur and not juste else "demande", p, e.dest or "-", e.raison, (e.fiche.titre, e.fiche.saison, e.fiche.episode, e.fiche.confiance) if e.fiche else None))
    return r, err


if __name__ == "__main__":
    b = titres.BaseTitres()
    tout = collections.Counter()
    for ctx, cas in charger(sys.argv[1]).items():
        r, err = mesurer_contexte(b, cas)
        tout += r
        print(f"{ctx:45} {r['total']:4} fichiers, justes {r['juste']:3}, rangés à tort {r['sur_faux']:3}, demandés {r['demande']:3}")
        if "-v" in sys.argv:
            for x in err:
                print("   ", *x, sep=" | ")
    print("TOTAL", dict(tout))
