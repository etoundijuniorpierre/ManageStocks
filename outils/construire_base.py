"""Réduit anime-offline-database (62 Mo) à une base compacte de séries.

    python outils/construire_base.py db.jsonl donnees/titres.xz

Une ligne par série : titre romanisé, anglais, français, genre, année,
saisons « n:année:épisodes », puis tous les noms connus, séparés par des tabulations.
"""
import collections, functools, json, lzma, math, os, re, sys, unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trieur.saisons import FINALE, separer

VOULU = re.compile(r"^[\x20-\u024f\u2010-\u203b\u2190-\u2bff\u3000-\u30ff\u3400-\u9fff\uff00-\uffef\uac00-\ud7a3½Ⅰ-Ⅹ♀♂]+$")
VIET = re.compile(r"[ăđơưẠ-ỹ]", re.I)
ETRANGER = {"chinese animation", "korean animation", "chinese production", "south korean production", "manhua", "manhwa", "chinese co-production"}
PINYIN = re.compile(r"^(zh|x[aeiu]|q[iu])|[aeiou]ng$|i(ao|an)$|uan$|[^aeiou]uo$", re.I)
PUB = re.compile(r"\b(PV|CM|CMs|commercials?|trailer|teaser|music video|MV|promo(tion)?|picture drama|recap|"
                 r"soushuuhen|digest|no more eiga|collab\w*)\b", re.I)
MOTS = {
    "en": set("the of and to in is my with a an from for i you are at on who by that wants me her his be can not".split()),
    "fr": set("le la les des du de et un une je moi mon ma dans sur au aux est pour quand avec l d qui en".split()),
    "x": set("el los las y del que mi una para con der die das und ich ein eine mit il gli di che per della o os "
             "um uma não não meu na w z i się do nie jest og på til och att från en van het een mijn är".split()),
}
SYLL = re.compile(r"^(?:(?:[kgsztdnhbpmr]?y?[aiueo])|sh[aiueo]|ch[aiueo]|ts?u|j[aiueo]|f[aiueo]|w[ao]|v[aiueo]|n|"
                  r"kk|ss|tt|pp|cch|ssh|tch)+$")


@functools.lru_cache(None)
def mots(t):
    t = unicodedata.normalize("NFKD", t.replace("½", " 1 2 ")).lower()
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("'", "").replace("’", "").replace("&", " and ")
    return re.findall(r"[^\W_]+", t)


@functools.lru_cache(None)
def cle(t):
    r = ""
    for c in "".join("o" if m == "wo" else m for m in mots(t)):
        if r and ((c == "u" and r[-1] in "ou") or (c == "o" and r[-1] == "o")):
            continue
        r += c
    return r


@functools.lru_cache(None)
def romanise(t):
    ms = [m for m in mots(t) if m.isalpha()]
    return sum(bool(SYLL.match(m)) for m in ms) / len(ms) if ms else 0


class Langues:
    """Devine la langue d'un titre d'après ses lettres : la source ne la donne pas.

    Appris sur les titres dont les petits mots ne laissent pas de doute (« the », « les », « der »…).
    """
    SURS = {"en": set("the of and with my from for who is your".split()), "fr": set("les du une dans pour avec aux au sur est".split()), "x": MOTS["x"] - {"a", "o", "do", "in", "per", "men", "is", "on"}}

    def __init__(self, titres):
        self.n = {k: collections.Counter() for k in ("en", "fr", "x", "ja")}
        for t in titres:
            ms = [m for m in mots(t) if m.isalpha()]
            c = [k for k, v in self.SURS.items() if any(m in v for m in ms)]
            if not c and len(ms) > 2 and romanise(t) >= 0.99:
                c = ["ja"]
            if len(c) == 1 and len(ms) > 1:
                for m in ms:
                    if m not in self.SURS.get(c[0], ()):
                        self.n[c[0]].update(self.traits(m))
        self.total = {k: sum(c.values()) for k, c in self.n.items()}

    @staticmethod
    def traits(m):
        m = f"<{m}>"
        return [m[i:i + n] for n in (2, 3, 4) for i in range(len(m) - n + 1)]

    @functools.lru_cache(None)
    def mot(self, m):
        """Pour chaque langue, à quel point ce mot lui ressemble (logarithme, borné)."""
        g = self.traits(m)
        v = {k: sum(math.log((self.n[k][x] + 0.2) / (self.total[k] + 2e4)) for x in g) / len(g) for k in self.n}
        return {k: max(-1.5, min(1.5, v[k] - max(v[j] for j in v if j != k))) for k in v}

    def score(self, t, k):
        """> 0 : le titre semble écrit dans la langue k ; les petits mots pèsent le plus."""
        ms = [m for m in mots(t) if m.isalpha()]
        if not ms or not re.match(r"^[\x20-\x7eéèêëàâäçùûüôöîïœæÉÈÊËÀÂÇÙÛÔÎŒ’‘“”–—…½×★☆♪]+$", t):
            return -9
        petits = sum(m in self.SURS[k] for m in ms) - 1.5 * sum(m in self.SURS[j] and m not in self.SURS[k] for m in ms for j in self.SURS if j != k)
        fr = 0.6 * bool(re.search(r"\b[ldjnsm]['’][aeiouhéèêà]|qu['’]", t.lower())) if k == "fr" else 0
        return sum(self.mot(m)[k] for m in ms if m not in self.SURS[k]) / len(ms) + 0.5 * max(-2, min(1, petits)) + fr - (0.8 if k == "en" and not t.isascii() else 0)


def abrege(t):
    """« AoT TV », « JJBA 2012 », « FMA: B »."""
    ms = re.findall(r"[A-Za-z]+", t)
    return max(map(len, ms), default=0) < 3 or (not t.isupper() or len(t) < 9) and any(len(m) <= 5 and sum(c.isupper() for c in m) >= 2 for m in ms)


def principal(source, sortie):
    lignes = [json.loads(l) for l in open(source, encoding="utf-8")][1:]
    E = []
    for e in lignes:
        titres = [e["title"]] + e["synonyms"]
        duree = (e.get("duration") or {}).get("value", 0)
        if e["type"] == "SPECIAL" and (PUB.search(e["title"]) or (e["episodes"] <= 1 and 0 < duree < 480)):
            continue
        if "music" in e["tags"] and e["type"] == "SPECIAL":
            continue
        titres = [t.strip() for t in titres if VOULU.match(t) and not VIET.search(t) and 1 < len(t) < 220]
        if not titres:
            continue
        noms, sais, ann = {}, collections.Counter(), collections.Counter()
        for i, t in enumerate(titres):
            film = e["type"] == "MOVIE"
            b, s, p, a = (t, None, None, None) if film else separer(t)
            k = cle(b)
            if not k:
                continue
            if s and not (i and s > 12):
                sais[s] += 3 if i == 0 else 1
            else:
                sais[0] += 3 if i == 0 else 1
            if a:
                ann[a] += 1
            noms.setdefault(k, b)
            f = FINALE.sub("", b)
            if f != b and cle(f):
                noms.setdefault(cle(b), b)
        if not noms:
            continue
        num = [(n, s) for s, n in sais.items() if s]
        s = max(num)[1] if num and max(num)[0] >= max(1, sais[0] * 0.34) else 1
        E.append(dict(t=titres[0] if film else separer(titres[0])[0], noms=noms, s=s, an=e["animeSeason"].get("year") or 0, ep=e["episodes"],
                      g=e["type"], n=len(e["sources"]), src=set(e["sources"]), lie=set(e["relatedAnime"]), hj=bool(ETRANGER & set(e["tags"]))))
    LANG = Langues({t for e in E for t in e["noms"].values()})
    # --- regroupement : chaque entrée rejoint au plus une série, jamais deux ---
    pere = list(range(len(E)))

    def racine(i):
        while pere[i] != i:
            pere[i] = pere[pere[i]]
            i = pere[i]
        return i

    def unir(a, b):
        a, b = racine(a), racine(b)
        if a != b:
            pere[max(a, b)] = min(a, b)

    par_cle = collections.defaultdict(list)
    for i, e in enumerate(E):
        for k in e["noms"]:
            par_cle[k].append(i)
    serie = lambda e: e["g"] in ("TV", "ONA", "UNKNOWN")
    sites = lambda e: {re.sub(r"^https?://(www\.)?|/.*", "", x) for x in e["src"]}
    lies = lambda a, b: bool(a["src"] & b["lie"] or b["src"] & a["lie"])
    base = lambda e: serie(e) and e["s"] == 1 and e["an"]
    # 1. la même entrée recopiée d'un site à l'autre (année à un an près)
    for k, ids in par_cle.items():
        for x, i in enumerate(ids):
            a = E[i]
            for j in ids[x + 1:]:
                b = E[j]
                if not (a["an"] and b["an"] and abs(a["an"] - b["an"]) <= 1 and a["s"] == b["s"]):
                    continue
                if not (base(a) and base(b) or a["g"] == b["g"] == "MOVIE"):
                    continue
                if cle(a["t"]) in b["noms"] or cle(b["t"]) in a["noms"] or len(k) >= 12 and not sites(a) & sites(b):      # deux fiches d'un même site : deux arcs, pas une copie
                    unir(i, j)
    # 2. suites, entrées sans année et OAV du même nom : vers la meilleure série de base
    orphelins = []
    for i, e in enumerate(E):
        if base(e) or e["g"] == "MOVIE":
            continue
        pts = collections.Counter()
        for k in e["noms"]:
            for j in par_cle[k]:
                b = E[j]
                if j == i or not base(b) or (e["an"] and b["an"] > e["an"]):
                    continue
                pts[j] += 1 + 2 * (k == cle(e["t"])) + 2 * (k == cle(b["t"])) if len(k) >= 5 else 0.5
        for j in pts:
            pts[j] += 3 * lies(e, E[j])
        if not serie(e):
            pts = collections.Counter({j: n for j, n in pts.items() if lies(e, E[j]) and cle(e["t"]) in E[j]["noms"]})
        if pts and max(pts.values()) >= 1:
            unir(max(pts, key=lambda j: (pts[j], E[j]["an"], E[j]["n"])), i)
        elif serie(e):
            orphelins.append(i)
    par_nom = {}
    for i in sorted(orphelins, key=lambda i: E[i]["an"] or 9999):
        for k in E[i]["noms"]:
            if k in par_nom and len(k) >= 5:
                unir(par_nom[k], i)
                break
        for k in E[i]["noms"]:
            par_nom.setdefault(k, i)
    # 3. séries encore recopiées : même titre principal et au moins une année commune
    ans = collections.defaultdict(set)
    for i, e in enumerate(E):
        if serie(e) and e["an"]:
            ans[racine(i)].add(e["an"])
    for i, e in enumerate(E):
        if serie(e):
            for j in par_cle[cle(e["t"])]:
                a, b = racine(i), racine(j)
                if a != b and serie(E[j]) and any(abs(x - y) <= 1 for x in ans[a] for y in ans[b]):
                    unir(a, b)
                    ans[racine(a)] = ans[a] | ans[b]
    groupes = collections.defaultdict(list)
    for i in range(len(E)):
        groupes[racine(i)].append(E[i])
    out, paires = [], []
    for g in groupes.values():
        g.sort(key=lambda e: (not serie(e), e["s"], -e["n"]))
        prem = [e for e in g if e["s"] == g[0]["s"] and serie(e) == serie(g[0])]
        chef = max(prem, key=lambda e: (e["n"], romanise(e["t"])))
        noms = {}
        for e in g:
            for k, b in e["noms"].items():
                noms.setdefault(k, b)
        rom = chef["t"]
        if romanise(rom) < 0.6:                          # titre anglais : préférer une forme romanisée courante
            c = collections.Counter(e["t"] for e in prem for _ in range(e["n"]) if romanise(e["t"]) >= 0.8)
            if c and c.most_common(1)[0][1] >= 1:
                rom = c.most_common(1)[0][0]
        vus = collections.Counter(k for e in prem for k in e["noms"])
        kr = cle(rom)
        titres = {noms[k]: 0 for k in vus}
        moities = {a.strip(): 0 for t in titres for x in [re.split(r"\s*[:–]\s+|\s+-\s+", t)] if len(x) == 2 for a, b in (x, x[::-1]) if cle(b) == kr}     # « Demon Slayer: Kimetsu no Yaiba »

        def choix(l, seuil):
            """Le titre le plus sûrement écrit dans cette langue, et le plus repris dans la famille ; rien si le doute est trop grand."""
            m, mieux = (LANG.score(rom, l) + 0.4, "") if l == "en" else (-9, "")
            for t in {**titres, **moities}:
                k = cle(t)
                if k in kr or len(k) < (4 if " " in t else 5) or l == "fr" and " " not in t or re.fullmatch(r"(the|le|la|les) (movie|film|animation|série|serie)", t.lower()) or abrege(t) or re.search(r"\bTV\b|\d{4}|[\[\]]", t):
                    continue
                v = LANG.score(t, l)
                if v < seuil:
                    continue
                reprises = sum(any(x.startswith(k) for x in e["noms"]) for e in g)
                v = min(v, 0.9) + 0.45 * math.log2(1 + min(reprises, 15)) - 0.5 * (len(kr) > 4 and kr in k) - 0.01 * len(t) - 0.3 * (t.isupper() and len(t) > 8)
                v -= 0.5 * (len(os.path.commonprefix([k, kr])) >= 0.6 * len(kr))      # simple variante du titre romanisé
                if v > m:
                    m, mieux = v, t
            return mieux
        en, fr = choix("en", 0.15), choix("fr", 0.45)
        sa = {}
        for e in g:
            if serie(e) or not any(serie(x) for x in g):
                v = sa.get(e["s"], (0, 0))
                sa[e["s"]] = (min(x for x in (v[0], e["an"]) if x) if v[0] or e["an"] else 0, max(v[1], e["ep"]))
        ans = [e["an"] for e in g if e["an"]]
        hj = any(e["hj"] for e in g) or 2 * sum(bool(PINYIN.search(m)) for m in rom.split()) >= max(2, len(rom.split()))
        genre = {"TV": "S", "ONA": "S", "UNKNOWN": "S", "MOVIE": "F"}.get(g[0]["g"], "O") + ("x" if hj else "")   # x : œuvre non japonaise
        # Fautes de provenance : retirer les tabulations éventuelles
        ligne = [rom, en, fr, genre, str(min(ans) if ans else 0),
                 ",".join(f"{s}:{a}:{n}" for s, (a, n) in sorted(sa.items())), str(sum(e["n"] for e in g))] + list(noms.values())
        out.append([x.replace("\t", " ").replace("\n", " ") for x in ligne])
    out.sort(key=lambda l: l[0].lower())
    texte = "\n".join("\t".join(l) for l in out)
    Path(sortie).write_bytes(lzma.compress(texte.encode("utf-8"), preset=9 | lzma.PRESET_EXTREME))
    print(len(E), "entrées ->", len(out), "séries,", sum(len(l) - 7 for l in out), "noms,",
          len(texte.encode()) // 1000, "ko ->", Path(sortie).stat().st_size // 1000, "ko")


if __name__ == "__main__":
    principal(sys.argv[1], sys.argv[2])
