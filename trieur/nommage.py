"""Noms des dossiers et des épisodes, valides sous Windows."""
import collections
import re

from . import contexte, modeles, pistes

INTERDITS = {":": " -", "/": "-", "\\": "-", "|": "-", "?": "", "*": "", "<": "", ">": "", '"': "'", "“": "'", "”": "'"}
RESERVES = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}
LONGUEUR = 70
CHAMPS = {"modele_serie": ("titre", "saison", "épisode", "titre_épisode", "année", "équipe", "résolution"),
          "modele_film": ("titre", "année", "titre_épisode", "équipe", "résolution"),
          "modele_special": ("titre", "spécial", "titre_épisode", "année", "équipe", "résolution")}
GENRES = {"ova": "OVA", "special": "Spécial", "mini": "Mini", "film": "Film"}


def valide(t, longueur=LONGUEUR):
    """Rend un texte utilisable comme nom de fichier Windows."""
    t = re.sub(r"\s*:\s+", " - ", t)
    t = re.sub(r"(?<=\w):(?=\w)", "-", t)                # Re:Zero -> Re-Zero
    for a, b in INTERDITS.items():
        t = t.replace(a, b)
    t = re.sub(r"[\x00-\x1f]", "", t)
    t = re.sub(r"\s+", " ", t).strip(" .-")
    if len(t) > longueur:
        c = re.split(r" - |, ", t)[0]
        t = c if 12 <= len(c) <= longueur else t[: longueur + 1].rsplit(" ", 1)[0] if " " in t[:longueur] else t[:longueur]
        t = re.sub(r"\s+(no|wa|ga|ni|wo|o|de|to|the|of|and|a|le|la|du)$", "", t).rstrip(" .-,;")
    if t.split(".")[0].lower() in RESERVES:
        t = "_" + t
    return t or "Sans titre"


def _cle(t):
    return re.sub(r"[\W_]+", "", t).lower()


class Nommeur:
    def __init__(self, base, reglages):
        from .memoire import REGLAGES
        self.base, self.r = base, {**REGLAGES, **reglages}

    def titre(self, o, els):
        """Nom d'une œuvre selon la langue choisie."""
        locaux = collections.Counter()
        for t in o.titres:
            locaux[t.texte] += len(t.fichiers)
        courant = max(locaux, key=lambda t: (locaux[t], len(t))) if locaux else o.nom_local
        if o.serie is None:
            return _casse(o.nom_local)
        s = self.base.series[o.serie]
        l = self.r["langue"]
        if l == "frequent":
            return _casse(courant)
        if l == "anglais":
            return s.anglais or s.romaji
        if l == "francais":
            return s.francais or s.anglais or s.romaji
        if s.etranger:                                   # « Link Click » plutôt que « Shiguang Dailiren »
            return _casse(courant)
        rom = re.sub(r"\s*\((TV|ONA|\d{4})\)$", "", s.romaji)
        # Titre à rallonge : garder la forme courte si le disque l'utilise (« Honzuki no Gekokujou »).
        courts = [t for t in locaux if len(_cle(t)) >= 8 and _cle(rom).startswith(_cle(t)) and len(t) < len(rom)]
        if courts and (len(rom) > LONGUEUR or re.search(r": |~", rom[len(max(courts, key=len)) - 2:][:6])):
            return rom[: _fin_commune(rom, max(courts, key=len))].strip(" :~-,")
        return rom

    def nommer_oeuvres(self, oeuvres, els):
        noms = [valide(self.titre(o, els)) for o in oeuvres]
        par = collections.defaultdict(list)
        for i, n in enumerate(noms):
            par[n.lower()].append(i)
        for i, o in enumerate(oeuvres):
            an = o.annee
            if o.serie is not None:
                s = self.base.series[o.serie]
                freres = [x for x in self.base.homonymes(s.romaji) if x.genre == s.genre and x.annee != s.annee]
                an = s.annee if freres and len(s.romaji) < LONGUEUR else (s.annee if len(par[noms[i].lower()]) > 1 else None)
            if an and not noms[i].endswith(f"({an})") and str(an) not in noms[i]:
                noms[i] += f" ({an})"
        return noms

    def _range(self, modele, nom, **v):
        """« nom » peut contenir une année entre parenthèses : le modèle ne doit pas la répéter."""
        if v.get("annee") and str(v["annee"]) in nom:
            v["annee"] = None
        return modeles.remplir(self.r[modele], {"titre": nom, **v}, valide)

    def valeurs(self, a, e):
        """Champs d'une vidéo pour une règle écrite par l'utilisateur."""
        f = e.fiche
        an = f.annee or (a.oeuvres[e.oeuvre].annee if e.oeuvre is not None else None)
        return dict(titre=a.noms[e.oeuvre] if e.oeuvre is not None else f.titre, saison=f"{f.saison if f.saison is not None else 1:02d}", episode=_num(f.episode) if f.episode else "",
                    titre_episode=f.titre_ep, annee=an, equipe=f.groupe, resolution=f.resolution, nom=e.nom[: len(e.nom) - len(e.ext)] if e.ext else e.nom,
                    extension=e.ext.lstrip("."), dossier=e.dossier.rpartition("\\")[2])

    def destination(self, f, o, s, nom):
        """-> (chemin sans extension, doute éventuel)"""
        ep = f.episode
        commun = dict(annee=f.annee or (s.annee if s else None), equipe=f.groupe, resolution=f.resolution, titre_episode=f.titre_ep)
        cd = f" - CD{f.disque}" if f.disque else ""
        if f.date:                                       # émission quotidienne
            return self._range("modele_serie", nom, saison=f.date[:4], episode=f.date, **{**commun, "annee": None}).replace(f"S{f.date[:4]}E{f.date}", f.date) + cd, ""
        if ep is None and f.manuel and f.genre == "film" and any(t.episodes for t in o.titres):
            return f"{nom}\\{nom} - Film" + cd, ""         # l'utilisateur l'a dit : un film de cette série
        if ep is None and f.genre in (None, "film") and any(t.episodes for t in o.titres):
            return "", "Pas de numéro, alors que d'autres fichiers de cette œuvre en ont un"
        if ep is None and f.genre in (None, "film"):
            if s is not None and s.genre == "S" and f.genre != "film" and not f.annee:
                return "", "Pas de numéro d'épisode"
            if s is not None and s.genre == "S" and not (len(s.saisons) == 1 and 1 in s.saisons and s.saisons[1][1] == 1):
                return "", "Lié à une série mais sans numéro : film ou épisode spécial ?"
            if f.saison is not None:
                return "", f"Saison {f.saison} sans numéro d'épisode"
            return self._range("modele_film", nom, **commun) + cd, ""
        if f.genre in ("ova", "special", "mini") or f.saison == 0:
            local = valide(f.titre)
            # Une OAV qui porte son propre titre le garde : « Blue Seed Beyond - OVA 1 »
            t = local if f.genre == "ova" and len(_cle(local)) > len(_cle(nom)) and _cle(local).startswith(_cle(nom)) else nom
            if f.saison == 0 and ep is not None:
                fin = f"S00E{_num(ep)}"
            else:
                g = GENRES[f.genre or "special"]
                fin = g + (f" S{f.saison:02d}E{_num(ep)}" if f.genre == "mini" and f.saison else f" {_num(ep)}" if ep is not None else "")
                if f.genre == "special" and ep is None and f.titre_ep:
                    fin += " - " + valide(f.titre_ep, 40)
            d = self._range("modele_special", nom, special=fin, **commun)
            if t != nom and "\\" in d:
                d = d.rpartition("\\")[0] + "\\" + d.rpartition("\\")[2].replace(nom, t, 1)
            return d, ""
        if f.genre == "film":
            return f"{nom}\\{nom} - Film {_num(ep)}", ""
        sai, doute = f.saison if f.saison is not None else 1, ""
        if f.partie and f.partie > 1:
            doute = f"Partie {f.partie} : l'épisode {ep} est peut-être numéroté depuis le début de la partie"
        elif f.saison is None and s is not None and s.genre == "S" and len([x for x in s.saisons if x > 0]) > 1:
            n = s.saisons.get(1, (0, 0))[1]
            if n and float(ep) > n:
                doute = f"Épisode {ep} alors que la saison 1 en compte {n} : quelle saison ?"
        return self._range("modele_serie", nom, saison=f"{sai:02d}", episode=_num(ep) + (f"-E{_num(f.fin)}" if f.fin else ""), **commun), doute

    def adapter(self, dest, prefixe, racine, film):
        """Garde les catégories déjà en place et n'ajoute pas un dossier qui répète la racine."""
        if not dest:
            return dest
        tete, _, reste = dest.partition("\\")
        base = pistes.sans_marque(re.split(r"[\\/]", str(racine).rstrip("\\/"))[-1])
        if prefixe:
            fin = prefixe.rpartition("\\")[2]
            if film and contexte.categorie(fin) == "film" and contexte.categorie(tete) == "film" and reste:
                dest = reste
            return prefixe + "\\" + dest
        if reste and base and (_cle(base) == _cle(tete) or (film and contexte.categorie(base) == "film" and contexte.categorie(tete) == "film")):
            return reste
        return dest


def _num(ep):
    e, p, d = str(ep).partition(".")
    return e.zfill(2) + p + d


def _casse(t):
    """« NEEDY GIRL » -> « Needy Girl », sans toucher aux titres déjà bien écrits."""
    lettres = [c for c in t if c.isalpha()]
    if len(lettres) > 5 and all(c.isupper() for c in lettres):
        return " ".join(m.capitalize() for m in t.lower().split(" "))
    return t


def _fin_commune(long, court):
    """Position dans « long » où se termine « court », ponctuation ignorée."""
    n, i = len(_cle(court)), 0
    for i, c in enumerate(long):
        if re.match(r"[^\W_]", c):
            n -= 1
            if n == 0:
                return i + 1
    return len(long)
