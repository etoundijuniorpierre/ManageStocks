from pathlib import Path


def charger():
    r = []
    for l in (Path(__file__).parent / "donnees" / "autres_conventions.txt").read_text(encoding="utf-8").splitlines():
        if l and l[0] != "#":
            n, t, s, e, g = [x.strip() for x in l.rsplit("|", 4)]
            r.append((n, "" if t == "-" else t, None if s == "-" else int(s), None if e == "-" else e))
    return r


def erreurs():
    from trieur import lecture
    cas = charger()
    r = []
    for (n, t, s, e), f in zip(cas, lecture.lire([c[0] for c in cas])):
        if (f.titre.lower(), f.saison, f.episode) != (t.lower(), s, e):
            r.append((n, f.titre, f.saison, f.episode))
    return r
