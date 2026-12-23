"""Combien de titres étrangers à la base seraient rebaptisés, et combien demanderaient une confirmation ?"""
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]
import mesurer
from trieur import analyse, natif, titres


def mesurer_titres(base, saison="S02E03"):
    noms = []
    for l in (ICI / "donnees" / "titres_occidentaux.txt").read_text(encoding="utf-8").splitlines():
        if l[0] in "SF" and l[1] == " ":
            for t in l[2:].split(";"):
                if l[0] == "S":
                    noms += [(t, f"{t.replace(' ', '.')}.{saison}.1080p.WEB-DL.x264-NTb.mkv")]
                else:
                    noms += [(t[:-7], re.sub(r"[ ()]+", ".", t) + "1080p.BluRay.x264-SPARKS.mkv")]
    a = analyse.analyser("X:\\", base, liste=mesurer.liste_factice([n for _, n in noms], 2024), regarder=False)
    par = {e.chemin: e for e in a.elements}
    faux, demande = [], []
    for t, n in noms:
        e = par[n]
        nom = re.sub(r" \(\d{4}\)$", "", a.noms[e.oeuvre]) if e.oeuvre is not None else ""
        k = natif.cles([t, nom])
        if e.etat not in (analyse.SUR, analyse.DOUBLON):
            demande.append((t, e.raison))
        elif k[0] != k[1]:
            faux.append((t, a.noms[e.oeuvre]))
    return len(noms), faux, demande


if __name__ == "__main__":
    b = titres.BaseTitres()
    for s in ("S01E03", "S02E03"):
        n, faux, demande = mesurer_titres(b, s)
        print(f"{s} : {n} titres, {len(faux)} rebaptisés à tort, {len(demande)} à vérifier")
        if "-v" in sys.argv:
            for x in faux:
                print("  FAUX", *x, sep=" | ")
            for x in demande:
                print("  demande", *x, sep=" | ")
