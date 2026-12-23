"""Applique un plan : renommages sur un même disque, copies vérifiées d'un disque à l'autre.

plan.json est écrit avant la première action ; journal.jsonl note chaque étape avant
et après. Après une coupure, l'état réel se retrouve en comparant le journal et le disque.

Garanties :
- aucun fichier n'est écrasé ;
- d'un disque à l'autre, la copie est relue et comparée avant de toucher à l'original ;
- l'original transféré est gardé dans « _Originaux transférés » sur son disque : le tri
  reste annulable. Il n'est supprimé que par liberer(), à la demande de l'utilisateur.
"""
import collections
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

from . import disques
from .memoire import dossier as dossier_donnees

EPOQUE = 116444736000000000
RETENUE = "_Originaux transférés"
PARTIEL = ".trieur-partiel"
BLOC = 8 << 20


REFUSE = ("Windows ou l'antivirus empêche Trieur de modifier ce fichier. Si c'est le cas de tout le dossier, autorisez Trieur.exe "
          "dans la protection contre les rançongiciels (« ransomware ») de votre antivirus, puis recommencez.")


class ErreurPlan(RuntimeError):
    pass


def reel(p):
    """Chemin accepté par Windows au-delà de 260 caractères."""
    p = os.path.abspath(str(p))
    if os.name != "nt" or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def _etat(p):
    """(taille, date FILETIME) ou None."""
    try:
        s = os.stat(p)
    except (FileNotFoundError, NotADirectoryError):
        return None
    return s.st_size, s.st_mtime_ns // 100 + EPOQUE


def _copie(p, taille, date):
    """La copie faite sur un autre disque est-elle là ? exFAT et FAT32 arrondissent la date, jusqu'à 2 secondes."""
    e = _etat(p)
    return e is not None and e[0] == taille and abs(e[1] - date) <= 20_000_000


def _ecrire(chemin, texte):
    tmp = Path(str(chemin) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def _empreinte(p, avance=None):
    h = hashlib.blake2b(digest_size=20)
    with open(p, "rb", buffering=0) as f:
        while b := f.read(BLOC):
            h.update(b)
            if avance:
                avance(len(b))
    return h.hexdigest()


def ordonner(ops):
    """[(de, vers, taille, date)] -> étapes. Chaînes dans le bon ordre, échanges par un nom provisoire."""
    vers = collections.Counter(o[1].lower() for o in ops)
    double = [v for v, n in vers.items() if n > 1]
    if double or len({o[0].lower() for o in ops}) != len(ops):
        raise ErreurPlan("Deux fichiers iraient au même endroit : " + (double or ["source répétée"])[0])
    source = {o[0].lower(): i for i, o in enumerate(ops)}
    suivant = {}                                         # i doit attendre suivant[i]
    for i, o in enumerate(ops):
        j = source.get(o[1].lower())
        if j is not None and j != i:
            suivant[i] = j
    etape = lambda i: dict(de=ops[i][0], vers=ops[i][1], taille=ops[i][2], date=ops[i][3])
    etapes, vu = [], {}
    for i in range(len(ops)):
        pile = []
        while i is not None and i not in vu:
            vu[i] = "en cours"
            pile.append(i)
            i = suivant.get(i)
        if i is not None and vu[i] == "en cours":        # boucle : i passe par un nom provisoire
            de, dest, t, d = ops[i]
            tmp = de + f".{uuid.uuid4().hex[:8]}.trieur-tmp"
            etapes.append(dict(de=de, vers=tmp, taille=t, date=d))
            for j in reversed(pile[pile.index(i) + 1:]):
                etapes.append(etape(j))
                vu[j] = "fait"
            etapes.append(dict(de=tmp, vers=dest, taille=t, date=d, retour=de))
            vu[i] = "fait"
        for j in reversed(pile):
            if vu[j] != "fait":
                etapes.append(etape(j))
                vu[j] = "fait"
    return etapes


class Execution:
    """Un plan enregistré, avec son journal."""

    def __init__(self, rep):
        self.rep = Path(rep)
        self.plan = json.loads((self.rep / "plan.json").read_text(encoding="utf-8"))
        self.racines = self.plan["racines"]
        self.etapes = self.plan["etapes"]
        self.faits, self.crees, self.vides, self.casses, self.erreurs = set(), [], [], [], {}
        self.verifies, self.liberes, self.partiels = {}, set(), set()
        self.etat = "prêt"
        self._f = None
        j = self.rep / "journal.jsonl"
        if j.exists():
            for l in j.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    self._rejouer(json.loads(l))
                except (ValueError, KeyError):
                    continue                             # dernière ligne coupée par une panne

    @classmethod
    def creer(cls, racines, ops, vides=True, garder=(), lieu=""):
        """ops : [(de, vers, taille, date)], chemins complets, tous à l'intérieur des racines. garder : dossiers à ne pas retirer, même vides."""
        racines = [os.path.abspath(str(r)) for r in ([racines] if isinstance(racines, (str, Path)) else racines)]
        for o in ops:
            for p in o[:2]:
                if not any(_dans(p, r) for r in racines) or ".." in p.split("\\"):
                    raise ErreurPlan("Chemin en dehors des dossiers choisis : " + p)
        ident = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        rep = dossier_donnees() / "tris" / ident
        etapes = ordonner(ops)
        vol = {r: disques.volume(r) for r in racines}
        for e in etapes:
            a, b = next(r for r in racines if _dans(e["de"], r)), next(r for r in racines if _dans(e["vers"], r))
            if vol[a] != vol[b]:
                e["garde"] = os.path.join(a, RETENUE, ident, os.path.relpath(e["de"], a))
        rep.mkdir(parents=True)
        _ecrire(rep / "plan.json", json.dumps(dict(id=ident, racines=racines, date=time.time(), vides=vides, garder=list(garder), lieu=lieu, nombre=len(ops), etapes=etapes), ensure_ascii=False, indent=1))
        return cls(rep)

    @property
    def ident(self):
        return self.plan["id"]

    def transferts(self):
        """(octets à copier d'un disque à l'autre, octets d'originaux encore gardés)"""
        return (sum(e["taille"] for n, e in enumerate(self.etapes) if "garde" in e and n not in self.faits),
                sum(self.etapes[n]["taille"] for n in self.faits - self.liberes if "garde" in self.etapes[n]))

    def _rejouer(self, x):
        g = x["g"]
        if g == "fait":
            self.faits.add(x["n"])
            self.erreurs.pop(x["n"], None)
        elif g == "defait":
            self.faits.discard(x["n"])
            self.verifies.pop(x["n"], None)
            self.liberes.discard(x["n"])
        elif g == "verifie":
            self.verifies[x["n"]] = x["h"]
        elif g == "partiel":
            self.partiels.add(x["p"])
        elif g == "libere":
            self.liberes.add(x["n"])
        elif g == "erreur":
            self.erreurs[x["n"]] = x["m"]
        elif g == "cree":
            self.crees.append(x["d"])
        elif g == "vide":
            self.vides.append(x["d"])
        elif g == "casse":
            self.casses.append((x["de"], x["vers"]))
        elif g == "etat":
            self.etat = x["e"]

    def _noter(self, **x):
        if self._f is None:
            j = self.rep / "journal.jsonl"
            coupe = j.exists() and j.stat().st_size and not j.read_bytes().endswith(b"\n")
            self._f = open(j, "a", encoding="utf-8")
            if coupe:
                self._f.write("\n")
        self._f.write(json.dumps(x, ensure_ascii=False) + "\n")
        self._f.flush()
        os.fsync(self._f.fileno())
        self._rejouer(x)

    def fermer(self):
        if self._f:
            self._f.close()
            self._f = None

    def _racine(self, p):
        return next(r for r in self.racines if _dans(p, r))

    def _parents(self, p):
        """Dossiers entre la racine (exclue) et p (exclu), du plus haut au plus bas."""
        r, l = self._racine(p), []
        d = os.path.dirname(p)
        while len(d) > len(r.rstrip("\\")) and _dans(d, r) and d.rstrip("\\").lower() != r.rstrip("\\").lower():
            l.insert(0, d)
            d = os.path.dirname(d)
        return l

    def _verifier_racines(self):
        for r in self.racines:
            if not os.path.isdir(reel(r)):
                raise ErreurPlan(f"Le dossier {r} n'est plus accessible. Rebranchez le disque puis reprenez.")

    def _creer_dossiers(self, p):
        for d in self._parents(p):
            if not os.path.isdir(reel(d)):
                self._noter(g="cree", d=d)               # noté avant : une coupure ne laisse pas de dossier oublié
                os.mkdir(reel(d))

    def _deplacer(self, de, vers, taille, date):
        """Renomme après vérification. Rend un message d'erreur ou None."""
        a, b = reel(de), reel(vers)
        ea, eb = _etat(a), _etat(b)
        meme = de.lower() == vers.lower()                # seule la casse change
        if ea is None:
            if eb == (taille, date):
                return None                              # déjà fait avant une coupure
            self._verifier_racines()
            return "Le fichier a disparu ou a été déplacé."
        if ea != (taille, date):
            return "Le fichier a changé depuis l'analyse."
        if eb is not None and not meme:
            return "La place est déjà occupée ; rien n'a été écrasé."
        try:
            self._creer_dossiers(vers)
            os.rename(a, b)                              # refuse d'écraser et de changer de disque
        except OSError as e:
            return self._expliquer(e)
        return None

    def _expliquer(self, e):
        self._verifier_racines()
        if getattr(e, "winerror", 0) in (32, 33):
            return "Fichier ouvert dans un autre programme."
        if isinstance(e, PermissionError):
            return REFUSE
        if getattr(e, "winerror", 0) in (39, 112) or e.errno == 28:
            return "Le disque d'arrivée est plein."
        return e.strerror or str(e)

    def _copier(self, de, vers, taille, date, avance, arreter):
        """Copie vérifiée. Rend (empreinte, erreur)."""
        a, b, p = reel(de), reel(vers), vers + PARTIEL
        ea = _etat(a)
        if ea is None:
            self._verifier_racines()
            return None, "Le fichier a disparu ou a été déplacé."
        if not _copie(a, taille, date):
            return None, "Le fichier a changé depuis l'analyse."
        if _etat(b) is not None:
            return None, "La place est déjà occupée ; rien n'a été écrasé."
        try:
            if _etat(reel(p)) is not None:
                if p not in self.partiels:
                    return None, "Un fichier inconnu porte déjà le nom provisoire " + p
                os.remove(reel(p))                       # notre propre copie, interrompue
            libre, total = disques.espace(self._racine(vers))
            if libre - taille < disques.reserve(total):
                return None, f"Plus assez de place : il manque {disques.taille(taille + disques.reserve(total) - libre)} sur le disque d'arrivée."
            self._creer_dossiers(vers)
            self._noter(g="partiel", p=p)
            h = hashlib.blake2b(digest_size=20)
            with open(a, "rb", buffering=0) as f, open(reel(p), "xb", buffering=0) as g:
                while x := f.read(BLOC):
                    if arreter():
                        raise InterruptedError
                    h.update(x)
                    g.write(x)
                    avance(len(x))
                os.fsync(g.fileno())
            if _etat(a) != ea or _empreinte(reel(p)) != h.hexdigest():
                os.remove(reel(p))
                return None, "La copie ne correspond pas à l'original : elle a été retirée, l'original est intact."
            os.utime(reel(p), ns=(os.stat(a).st_atime_ns, (date - EPOQUE) * 100))
            return h.hexdigest(), None
        except InterruptedError:
            os.remove(reel(p))
            raise
        except OSError as e:
            try:
                if p in self.partiels and _etat(reel(p)) is not None:
                    os.remove(reel(p))
            except OSError:
                pass
            return None, self._expliquer(e)

    def _transferer(self, n, e, avance, arreter):
        """D'un disque à l'autre : copie, contrôle, puis original mis de côté sur son disque."""
        de, vers, t, d = e["de"], e["vers"], e["taille"], e["date"]
        if n not in self.verifies or not (_copie(reel(vers), t, d) or _copie(reel(vers + PARTIEL), t, d)):
            h, m = self._copier(de, vers, t, d, avance, arreter)
            if m:
                return m
            self._noter(g="verifie", n=n, h=h)
        if not _copie(reel(vers), t, d):
            try:
                os.rename(reel(vers + PARTIEL), reel(vers))
            except OSError as x:
                return self._expliquer(x)
        return self._deplacer(de, e["garde"], t, d)

    def appliquer(self, suivi=lambda i, n, nom: None, arreter=lambda: False, avance=lambda o: None):
        """Applique ou reprend le plan. Rend l'état : terminé, partiel, interrompu."""
        self._verifier_racines()
        if self.etat in ("annulé", "annulation"):
            raise ErreurPlan("Ce tri a été annulé.")
        self._noter(g="etat", e="en cours")
        try:
            for n, e in enumerate(self.etapes):
                if n in self.faits:
                    continue
                if arreter():
                    self._noter(g="etat", e="interrompu")
                    return self.etat
                suivi(n, len(self.etapes), e["vers"])
                try:
                    m = self._transferer(n, e, avance, arreter) if "garde" in e else self._deplacer(e["de"], e["vers"], e["taille"], e["date"])
                except InterruptedError:
                    self._noter(g="etat", e="interrompu")
                    return self.etat
                if m and e.get("retour"):                # ne pas laisser un nom provisoire
                    if self._deplacer(e["de"], e["retour"], e["taille"], e["date"]) is None:
                        self._noter(g="defait", n=next(i for i, x in enumerate(self.etapes) if x["vers"] == e["de"]))
                    else:
                        m += " Le fichier porte pour l'instant le nom provisoire " + e["de"]
                if m:
                    self._noter(g="erreur", n=n, m=m)
                else:
                    self._noter(g="fait", n=n)
            if self.erreurs:                             # pas de dossier vide pour un fichier qui n'est pas venu
                for d in sorted(set(self.crees), key=lambda x: -x.count("\\")):
                    try:
                        os.rmdir(reel(d))                # refuse un dossier qui contient quelque chose
                    except OSError:
                        pass
            self._casse()
            if self.plan["vides"]:
                self._retirer_vides()
            self._noter(g="etat", e="partiel" if self.erreurs else "terminé")
            return self.etat
        finally:
            self.fermer()

    def _casse(self):
        """Un dossier existant « one piece » prend l'orthographe prévue « One Piece »."""
        voulus = {d.lower(): d for n in self.faits for d in self._parents(self.etapes[n]["vers"])}
        for d in sorted(voulus.values(), key=lambda x: x.count("\\")):
            parent, nom = os.path.split(d)
            try:
                vrai = next((x for x in os.listdir(reel(parent)) if x.lower() == nom.lower()), nom)
                if vrai != nom:
                    avant = os.path.join(parent, vrai)
                    self._noter(g="casse", de=avant, vers=d)
                    os.rename(reel(avant), reel(d))
            except OSError:
                pass                                     # simple présentation : sans conséquence

    def _retirer_vides(self):
        garder = {d.lower() for d in self.plan.get("garder", ())}
        ds = {d for n in self.faits for d in self._parents(self.etapes[n]["de"]) if d.lower() not in garder}
        for d in sorted(ds, key=lambda x: -x.count("\\")):
            try:
                if os.path.isdir(reel(d)) and not os.listdir(reel(d)):
                    self._noter(g="vide", d=d)
                    os.rmdir(reel(d))                    # refuse un dossier qui contient quelque chose
            except OSError:
                pass

    def _defaire(self, n, e, avance, arreter):
        if "garde" not in e:
            return self._deplacer(e["vers"], e["de"], e["taille"], e["date"])
        t, d = e["taille"], e["date"]
        if n in self.liberes and _etat(reel(e["garde"])) is None and _etat(reel(e["de"])) != (t, d):
            h, m = self._copier(e["vers"], e["de"], t, d, avance, arreter)      # l'original n'existe plus : copie de retour
            if m:
                return m
            if h != self.verifies.get(n):
                os.remove(reel(e["de"] + PARTIEL))
                return "Le fichier transféré a été modifié depuis : laissé où il est."
            os.rename(reel(e["de"] + PARTIEL), reel(e["de"]))
        elif _etat(reel(e["de"])) != (t, d):
            m = self._deplacer(e["garde"], e["de"], t, d)
            if m:
                return m
        # l'original est de retour ; on ne retire la copie que si c'est bien la nôtre
        if _copie(reel(e["vers"]), t, d):
            try:
                os.remove(reel(e["vers"]))
            except OSError as x:
                return self._expliquer(x)
        return None

    def annuler(self, suivi=lambda i, n, nom: None, arreter=lambda: False, avance=lambda o: None):
        """Remet chaque fichier à sa place d'origine. Peut aussi être repris."""
        self._verifier_racines()
        self._noter(g="etat", e="annulation")
        echecs = {}
        try:
            # une coupure a pu séparer une action de sa ligne de journal
            for n, e in enumerate(self.etapes):
                if n in self.faits:
                    continue
                o = (e["taille"], e["date"])
                if "garde" in e:
                    p = reel(e["vers"] + PARTIEL)
                    if e["vers"] + PARTIEL in self.partiels and _etat(p) is not None:
                        os.remove(p)
                    if n in self.verifies and _copie(reel(e["vers"]), *o):
                        self._noter(g="fait", n=n)
                elif _etat(reel(e["de"])) is None and _etat(reel(e["vers"])) == o:
                    self._noter(g="fait", n=n)
            for d in sorted(set(self.vides), key=lambda x: x.count("\\")):
                if not os.path.isdir(reel(d)):
                    os.makedirs(reel(d), exist_ok=True)
            total = len(self.faits)
            for i, n in enumerate(sorted(self.faits, reverse=True)):
                if arreter():
                    return self.etat
                e = self.etapes[n]
                suivi(i, total, e["de"])
                try:
                    m = self._defaire(n, e, avance, arreter)
                except InterruptedError:
                    return self.etat
                if m:
                    echecs[n] = m
                else:
                    self._noter(g="defait", n=n)
            for d in sorted(set(self.crees), key=lambda x: -x.count("\\")):
                if d in self.vides:
                    continue
                try:
                    os.rmdir(reel(d))
                except OSError:
                    pass                                 # contient autre chose : on le garde
            for de, vers in reversed(self.casses):
                try:
                    os.rename(reel(vers), reel(de))
                except OSError:
                    pass
            self.echecs_annulation = echecs
            self._noter(g="etat", e="annulation" if echecs else "annulé")
            return self.etat
        finally:
            self.fermer()

    def liberer(self, suivi=lambda i, n, nom: None, arreter=lambda: False):
        """Supprime définitivement les originaux transférés, après nouvelle comparaison avec leur copie.

        Seule suppression du programme : uniquement à la demande explicite de l'utilisateur."""
        self._verifier_racines()
        l = [n for n in sorted(self.faits - self.liberes) if "garde" in self.etapes[n]]
        refus = {}
        try:
            for i, n in enumerate(l):
                if arreter():
                    break
                e = self.etapes[n]
                g, v = reel(e["garde"]), reel(e["vers"])
                suivi(i, len(l), e["vers"])
                try:
                    if _etat(g) is None:
                        self._noter(g="libere", n=n)     # déjà retiré par l'utilisateur
                    elif _copie(v, e["taille"], e["date"]) and _empreinte(v) == self.verifies.get(n) == _empreinte(g):
                        os.remove(g)
                        self._noter(g="libere", n=n)
                    else:
                        refus[n] = "La copie a changé ou a disparu : original conservé."
                except OSError as x:
                    refus[n] = self._expliquer(x)
            for d in sorted({d for n in self.liberes for d in self._parents(self.etapes[n]["garde"])}, key=lambda x: -x.count("\\")):
                try:
                    os.rmdir(reel(d))
                except OSError:
                    pass
            return refus
        finally:
            self.fermer()


def _dans(p, r):
    r = r.rstrip("\\/") + "\\"
    return p.lower().startswith(r.lower()) and len(p) > len(r)


def tris():
    """Tris enregistrés, du plus récent au plus ancien."""
    d = dossier_donnees() / "tris"
    r = []
    for p in sorted(d.iterdir(), reverse=True) if d.is_dir() else []:
        try:
            r.append(Execution(p))
        except (OSError, ValueError, KeyError):
            continue
    return r
