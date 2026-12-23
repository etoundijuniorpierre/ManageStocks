"""Entraîne l'arbitre (même œuvre ou non) sur des titres abîmés ou inconnus.

    python outils/apprendre_arbitre.py dossier_exemples donnees/arbitre.json   (demande scikit-learn)
"""
import collections, json, random, re, sys
from pathlib import Path

import numpy as np
from sklearn.neural_network import MLPClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trieur import natif
from trieur.titres import variables

R = random.Random(5)


def abimer(t):
    """Façons courantes d'écrire un titre autrement."""
    w = t.split(" ")
    x = R.random()
    if x < .40 and len(w) >= 3: return " ".join(w[: R.randint(2, max(2, min(5, len(w) - 1)))])
    if x < .52 and len(w) >= 4: i = R.randrange(len(w) - 2); return " ".join(w[i: i + R.randint(2, 3)])
    if x < .68 and len(w) >= 3: del w[R.randrange(len(w))]; return " ".join(w)
    if x < .84 and len(t) >= 6:
        i = R.randrange(1, len(t) - 1)
        return t[:i] + R.choice(["", t[i] * 2, R.choice("aeiounst")]) + t[i + 1:]
    if x < .92: return re.sub(r"[-' ]", "", t, count=R.randint(1, 2))
    return re.sub(r"\b(no|wa|ga|the|of|to|a|wo|o)\b ", "", t, count=1, flags=re.I)


def principal(dossier, sortie):
    P = collections.defaultdict(list)
    for l in open(Path(dossier) / "paires.txt", encoding="utf-8"):
        s, n = l.rstrip("\n").split("\t")
        P[int(s)].append(n)
    ids = list(P)
    absents = {i for i in ids if i % 12 == 5}            # séries retirées de la base
    index = [(i, n) for i in ids if i not in absents for n in P[i]]
    natif.charger_modele(), natif.indexer(index)
    q = []
    lat = lambda n: re.match(r"^[\x20-\u024f]{4,}$", n)
    for i in R.sample([i for i in ids if i not in absents], 9000):
        n = R.choice(P[i])
        if lat(n): q.append((abimer(n), i))
    for i in R.sample(sorted(absents), min(2200, len(absents))):
        n = R.choice(P[i])
        if lat(n): q.append((n if R.random() < .6 else abimer(n), -1))
    X, Y, G = [], [], []
    cles = natif.cles([t for t, _ in q])
    for g, ((t, vrai), c, k) in enumerate(zip(q, natif.chercher([t for t, _ in q], 25), cles)):
        noms_vrais = {x.lower() for x in P.get(vrai, [])}
        best = {}
        for j, m in c:
            s = index[j][0]
            v = m[0] + m[1] + m[2] + .5 * m[3]
            if s not in best or v > best[s][0]: best[s] = (v, m, index[j][1])
        for s, (v, m, nom) in sorted(best.items(), key=lambda z: -z[1][0])[:8]:
            if m[0] >= .999: continue                    # identique : pas besoin d'arbitre
            X.append(variables(m, len(k))); Y.append(int(s == vrai or nom.lower() in noms_vrais)); G.append(g)
    X, Y, G = np.array(X), np.array(Y), np.array(G)
    a = G % 5 != 0
    net = MLPClassifier((12,), alpha=1e-3, max_iter=60, batch_size=256, random_state=1).fit(X[a], Y[a])
    p = net.predict_proba(X[~a])[:, 1]; y = Y[~a]
    print(len(Y), "comparaisons,", int(Y.sum()), "justes")
    for s in (.5, .7, .8, .9, .95):
        k = p >= s
        print(f"seuil {s} : précision {y[k].mean():.3f}, rappel {y[k].sum() / y.sum():.3f}")
    r = lambda z: np.round(z, 4).tolist()
    Path(sortie).write_text(json.dumps(dict(a=r(net.coefs_[0].T), b=r(net.intercepts_[0]), c=r(net.coefs_[1][:, 0]),
                                            d=float(net.intercepts_[1][0]))), encoding="utf-8")


if __name__ == "__main__":
    principal(*sys.argv[1:3])
