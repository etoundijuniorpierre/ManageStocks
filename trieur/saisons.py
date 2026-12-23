"""Repère la marque de saison dans un titre : « 2nd Season », « S2 », « II », « 第2期 »..."""
import re

ROMAINS = {"ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
ORDINAUX = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10, "premiere": 1, "première": 1, "deuxieme": 2,
    "deuxième": 2, "troisieme": 3, "troisième": 3, "quatrieme": 4, "quatrième": 4, "cinquieme": 5, "cinquième": 5, "sixieme": 6, "sixième": 6,
}
CARDINAUX = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7}
_ORD = "|".join(ORDINAUX)
_MOTIFS = [
    rf"(?P<mot>{_ORD})[\s._-]+(?:season|saison|series)",
    r"(?P<n>\d{1,2})(?:st|nd|rd|th|e|ème|eme|er|ère|ere|re)?[\s._-]+(?:season|saison)",
    r"(?:season|saison|series|temporada|staffel|stagione)[\s._-]*(?P<n>\d{1,2})",
    r"(?:season|saison)[\s._-]*(?P<rom>ii|iii|iv|v|vi)",
    r"dai[\s-]*(?P<n>\d{1,2})[\s-]*(?:ki|shiizun)",
    r"第?(?P<n>\d{1,2})[期季]", r"(?:シーズン|시즌)\s*(?P<n>\d{1,2})", r"(?P<n>\d{1,2})기",
    r"\bs(?P<n>\d{1,2})",
]
SAISON = re.compile(r"[\s:.,\-–—~(\[]*(?:" + "|".join(
    re.sub(r"\?P<(\w+)>", lambda m, i=i: f"?P<{m[1]}{i}>", p) for i, p in enumerate(_MOTIFS)
) + r")(?!\w)[\s:.,\-–—~)\]]*", re.I)
FINALE = re.compile(r"[\s:,\-–—(]*(?:the\s+)?final\s+season[\s)]*$", re.I)
PARTIE = re.compile(r"[\s:.,\-–—~(\[]*(?:(?:part|partie|cour|arc)[\s._-]*(?P<n>\d{1,2}|ii|iii|iv)|第(?P<c>\d)クール"
                    r"|(?P<o>\d)(?:nd|rd|th)\s+cour)(?!\w)[\s)\]]*", re.I)
FIN_NOMBRE = re.compile(r"(?<!act)(?<!vol)(?<!vol\.)(?<!movie)(?<!film)(?<!chapter)(?<!no\.)[\s:\-–—]+(?P<n>[2-9]|1\d|ii|iii|iv|vi|vii|viii)$", re.I)
ANNEE = re.compile(r"[\s._]*[(\[]((?:19|20)\d\d)[)\]]")


def nombre(t: str):
    t = t.lower()
    if t.isdigit():
        return int(t)
    return ROMAINS.get(t) or ORDINAUX.get(t) or CARDINAUX.get(t)


def separer(titre: str, nombre_final: bool = True):
    """-> (titre sans marque, saison ou None, partie ou None, année ou None)"""
    t, saison, partie, annee = titre.strip(), None, None, None
    m = ANNEE.search(t)
    if m:
        annee, t = int(m[1]), (t[: m.start()] + " " + t[m.end():]).strip()
    m = PARTIE.search(t)
    if m and m.start() > 0:
        partie = nombre(m["n"] or m["c"] or m["o"])
        t = (t[: m.start()] + " " + t[m.end():]).strip()
    m = SAISON.search(t)
    if m and (m.start() > 0 or m.end() < len(t)):
        saison = next((nombre(v) for v in m.groupdict().values() if v), None)
        reste = (t[: m.start()] + " " + t[m.end():]).strip()
        if reste:
            t = reste
    elif nombre_final:
        m = FIN_NOMBRE.search(t)
        if m and m.start() > 1:
            saison, t = nombre(m["n"]), t[: m.start()].strip()
    return t.strip(" -–—:~,"), saison, partie, annee
