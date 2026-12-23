"""Ce que la page peut demander au programme. Chaque méthode publique répond par des données simples.

La page est seulement un affichage : toute vérification se fait ici ou plus bas.
"""
import collections
import os
import re
import sys
import time

from . import analyse, contexte, disques, en_ligne, execution, genres, lieux, modeles, natif, nommage, pistes, regles
from .session import Session, exporter

PAGE = 400                                               # lignes envoyées d'un coup
LANGUES = {"romaji": "Japonais romanisé", "anglais": "Anglais", "francais": "Français si connu"}
TYPES = {"episode": None, "film": "film", "special": "special", "ova": "ova"}


class Demande(ValueError):
    """Réponse impossible, avec une phrase à montrer telle quelle."""


# Façons de montrer chaque onglet ; la première est celle d'origine.
AFFICHAGES = {"etagere": ("etagere", "cartes", "liste"), "questions": ("toutes", "une"), "doublons": ("cote", "tableau", "resume"), "laisses": ("raison", "liste")}


def _voix(e):
    """Langues à l'écoute, en clair : « japonais, français »."""
    l = list(dict.fromkeys(x for x in e.voix or () if x))
    if len(l) > 4:
        return f"{len(l)} langues"
    return ", ".join(pistes.NOMS.get(x, x) for x in sorted(l, key=lambda x: x != "fr")) or ("plusieurs langues" if e.multi else "")


class Pont:
    def __init__(self, session=None, emettre=lambda nom, **k: None, fenetre=None):
        self.s = session or Session()
        self.emettre, self.fenetre = emettre, fenetre
        self.stop, self.travail = False, ""
        self._dernier, self.heure = 0.0, ""

    # ---------- appels ----------
    def appeler(self, nom, args):
        if nom.startswith("_") or nom in ("appeler", "arreter", "emettre", "s", "fenetre") or not callable(getattr(self, nom, None)):
            raise Demande("Demande inconnue.")
        return getattr(self, nom)(*args)

    def arreter(self):
        """Appelée tout de suite, sans attendre la fin du travail en cours."""
        self.stop = True

    def _suivi(self, texte, part, force=False):
        if self.stop and self.travail == "analyse":
            raise Demande("Analyse arrêtée. Rien n'a été modifié.")
        t = time.monotonic()
        if force or t - self._dernier > 0.08:
            self._dernier = t
            self.emettre("suivi", texte=texte, part=part)

    # ---------- accueil ----------
    def etat(self):
        r = self.s.mem.reglages()
        x = next((x for x in execution.tris() if x.etat in ("en cours", "interrompu", "annulation")), None)
        sys_ = os.environ.get("SystemDrive", "C:").lower()
        return dict(dossiers=[self._dossier(p) for p in r["dossiers"] if os.path.isdir(p) and not disques.protege(p)], types=[dict(id=k, nom=g.nom, aide=g.aide, actif=k in r["types"]) for k, g in genres.GENRES.items()],
                    disques=[dict(racine=d.racine, nom=d.nom, libre=disques.taille(d.libre), part=1 - d.libre / max(1, d.total), systeme=d.racine.lower().startswith(sys_)) for d in disques.lister()],
                    interrompu=self._tri(x) if x else None, affichages=self._affichages(r))

    def _affichages(self, r):
        return {k: r["affichages"].get(k) if r["affichages"].get(k) in v else v[0] for k, v in AFFICHAGES.items()}

    def affichage(self, onglet, vue):
        """Façon de montrer un onglet, retenue d'une fois sur l'autre."""
        r = self.s.mem.reglages()
        if vue not in AFFICHAGES.get(onglet, ()):
            raise Demande("Affichage inconnu.")
        self.s.mem.regler("affichages", {**r["affichages"], onglet: vue})

    def _dossier(self, p):
        try:
            l, _ = disques.espace(p)
        except OSError:
            raise Demande(f"« {p} » n'est pas accessible.")
        ign = [x for x in self.s.mem.reglages()["ignores"] if analyse.dedans(x, p) and not analyse.dedans(p, x)]
        return dict(chemin=p, nom=os.path.basename(p.rstrip("\\")) or p, libre=disques.taille(l), ignores=sorted(ign, key=analyse._naturel))

    # ---------- dossiers ignorés ----------
    def sous_dossiers(self, p):
        """Dossiers contenus dans p, pour choisir ceux à ignorer."""
        ign = self.s.mem.reglages()["ignores"]
        try:
            with os.scandir(execution.reel(p)) as it:
                noms = [x.name for x in it if x.is_dir(follow_symlinks=False)]
        except OSError:
            raise Demande(f"« {p} » n'est pas accessible.")
        noms = [x for x in noms if x.lower() not in contexte.SYSTEME and not contexte.REGLAGES.match(x.lower()) and x.lower() not in ("_doublons", "_originaux transférés")]
        return [dict(chemin=c, nom=x, ignore=any(analyse.dedans(c, y) for y in ign), contient=any(analyse.dedans(y, c) for y in ign)) for x in sorted(noms, key=analyse._naturel) for c in [analyse.joindre(p, x)]]

    def ignorer(self, p, oui):
        """Ajoute ou retire un dossier ignoré. Ignorer un dossier rend inutiles ceux qu'il contient."""
        p = os.path.normpath(str(p))
        r = self.s.mem.reglages()
        if oui and not any(analyse.dedans(p, x) and not analyse.dedans(x, p) for x in r["dossiers"]):
            raise Demande("Choisissez un dossier contenu dans ceux à analyser.")
        l = [x for x in r["ignores"] if not analyse.dedans(x, p)]
        self.s.mem.regler("ignores", l + [p] if oui else l)
        return [self._dossier(x) for x in r["dossiers"] if os.path.isdir(x)]

    def dossiers(self, l, nouveau=""):
        """nouveau : dossier qui vient d'être choisi. Il remplace le disque ou le dossier qui le contient."""
        l = [os.path.normpath(str(x)) for x in l]
        if nouveau:
            nouveau = os.path.normpath(str(nouveau))
            l = [x for x in l if not analyse.dedans(nouveau, x)] + [nouveau]
        l = analyse._racines(l)
        for p in l:
            if m := disques.protege(p):
                raise Demande(f"« {p} » : {m}")
        r = [self._dossier(p) for p in l]
        self.s.mem.regler("dossiers", l)
        return r

    def choisir_dossier(self, titre="Choisissez un dossier à ranger"):
        p = self.fenetre.choisir(str(titre)) if self.fenetre else ""
        return os.path.normpath(p) if p else ""

    def types(self, l):
        self.s.mem.regler("types", [k for k in l if k in genres.GENRES])

    # ---------- analyse ----------
    def analyser(self):
        l = self.s.mem.reglages()["dossiers"]
        if not l:
            raise Demande("Choisissez d'abord un dossier.")
        self._lire(l, lambda: self.s.analyser(l, self._suivi))
        return self.resume()

    def actualiser(self):
        """Relit les mêmes dossiers : prend les fichiers ajoutés depuis, garde les réponses déjà données."""
        self._exiger()
        nouveaux, disparus = self._lire(self.s.racines + [self.s.arrivee] * bool(self.s.arrivee), lambda: self.s.actualiser(self._suivi))
        return dict(self.resume(), nouveaux=nouveaux, disparus=disparus)

    def _lire(self, l, f):
        for p in l:
            if not os.path.isdir(p):
                raise Demande(f"« {p} » n'est plus accessible. Rebranchez le disque ou retirez ce dossier.")
            if m := disques.protege(p):
                raise Demande(f"« {p} » : {m}")
        self.travail, self.stop = "analyse", False
        try:
            r = f()
        finally:
            self.travail = ""
        self.heure = time.strftime("%H:%M")
        return r

    def lieu(self, mode, p=""):
        """Où ranger : « auto » (dossiers mères), « racine », ou « choisi » avec un dossier."""
        self._exiger()
        if mode == "choisi":
            p = os.path.normpath(str(p))
            if not os.path.isdir(p):
                raise Demande(f"« {p} » n'est pas accessible.")
            if m := disques.protege(p):
                raise Demande(f"« {p} » : {m}")
            if any(analyse.dedans(p, x) for x in self.s.mem.reglages()["ignores"]):
                raise Demande(f"« {p} » : vous avez choisi d'ignorer ce dossier.")
            if {"_doublons", "_originaux transférés"} & set(p.lower().split("\\")):
                raise Demande("Ce dossier sert à mettre des fichiers de côté. Choisissez-en un autre.")
        elif mode in ("auto", "racine"):
            self.s.mem.regler("lieu", mode)
            p = ""
        else:
            raise Demande("Choix inconnu.")
        self.s.viser(p)
        return self.resume()

    def _refaire(self):
        self.s.refaire()
        return self.resume()

    def resume(self):
        if not self.s.a:
            return None
        r, a = self.s.resume(), self.s.a
        q = self.questions()
        faits = sum(self._choisi(ids) for ids in a.groupes.values())
        return dict(heure=self.heure, racines=a.racines[:a.choisies], lieu="choisi" if a.cible else self.s.mem.reglages()["lieu"], disque=any(map(lieux.est_disque, a.racines[:a.choisies])),
                    lieux=[dict(chemin=p, n=n) for p, n in self.s.lieux()], choisis=faits, retour=self.s.passe[-1][0] if self.s.passe else "", prets=r["prets"], en_place=r["en_place"], questions=len(q), a_verifier=r["verifier"], doublons=sum(any(a.elements[i].etat == "doublon" for i in ids) for ids in a.groupes.values()),
                    laisses=r["laisses"], copier=disques.taille(r["copier"]) if r["copier"] else "", conseils=r["conseils"], illisibles=r["illisibles"], total=len(a.elements), disques=len(a.racines) > 1)

    def _vers(self, e):
        a = self.s.a
        return "" if not e.dest else analyse.joindre(a.racines[e.vers], e.dest) if len(a.racines) > 1 else e.dest

    def _ligne(self, i, e):
        f = e.fiche
        return dict(i=i, avant=e.cle if len(self.s.a.racines) > 1 else e.chemin, apres=self._vers(e), taille=disques.taille(e.taille), note=e.raison, role=e.role,
                    video=bool(e.role == "video" and f), episode=(f.episode or "") if f else "", saison=f.saison if f and f.saison is not None else "")

    def _groupe(self, e):
        """Un groupe par œuvre, sinon par dossier d'arrivée."""
        if e.oeuvre is not None and e.role != "autre" and not e.regle:
            return f"o{e.oeuvre}"
        if e.role in ("sous-titre", "info") and e.parent is not None:
            return self._groupe(self.s.a.elements[e.parent])
        if e.regle == "écarté":
            return "d_Doublons"
        dedans = e.dest[len(e.mere):].lstrip("\\") if e.mere else e.dest
        return "d" + "\\".join([e.mere] * bool(e.mere) + dedans.split("\\")[:-1][:2])

    def etagere(self, filtre=""):
        """Ce qui est prêt ou déjà en place, une tranche par œuvre ou par dossier."""
        self._exiger()
        f, g = filtre.lower().strip(), collections.OrderedDict()
        for e in self.s.a.elements:
            if e.etat in ("sur", "en_place") and e.dest and (not f or f in e.cle.lower() or f in e.dest.lower()):
                g.setdefault(self._groupe(e), []).append(e)
        r = []
        for k, l in g.items():
            v = [e for e in l if e.role == "video"]
            film = bool(v) and all(e.fiche and e.fiche.episode is None and not e.fiche.date for e in v)
            if k[0] == "o":
                titre, rayon = self.s.a.noms[int(k[1:])], "Films" if film else "Séries"
            else:
                titre = "Doublons mis de côté" if l[0].regle == "écarté" else k[1:].rpartition("\\")[2] or "À la racine"
                rayon = "Mis de côté" if l[0].regle == "écarté" else genres.GENRES.get(l[0].genre, genres.GENRES["autre"]).nom if not l[0].regle else "Mes règles"
            n = len(v) or len(l)
            r.append(dict(id=k, titre=titre, rayon=rayon, n=n, quoi="film" if film else "épisode" if v and k[0] == "o" else "fichier", taille=disques.taille(sum(e.taille for e in l)),
                          bouge=sum(e.etat == "sur" for e in l), saisons=len({e.fiche.saison or 1 for e in v if e.fiche and e.fiche.episode})))
        ordre = ["Séries", "Films", "Mes règles"] + [x.nom for x in genres.GENRES.values()] + ["Mis de côté"]
        return sorted(r, key=lambda x: (ordre.index(x["rayon"]), nommage._cle(x["titre"])))

    def detail(self, groupe, debut=0):
        self._exiger()
        l = [(i, e) for i, e in enumerate(self.s.a.elements) if e.etat in ("sur", "en_place") and e.dest and self._groupe(e) == groupe]
        l.sort(key=lambda x: analyse._naturel(x[1].dest))
        return dict(total=len(l), lignes=[self._ligne(i, e) for i, e in l[debut: debut + PAGE]])

    def laisses(self, raison=None, debut=0):
        """Fichiers non touchés, par raison ; puis le détail d'une raison."""
        self._exiger()
        l = [(i, e) for i, e in enumerate(self.s.a.elements) if e.etat == "ignore"]
        if raison is None:
            actifs = set(self.s.mem.reglages()["types"])
            c = collections.Counter((e.raison or "Laissé en place", e.genre if "non coché" in e.raison and e.genre not in actifs else "") for _, e in l)
            return [dict(raison=k, n=n, type=t) for (k, t), n in c.most_common()]
        if raison:                                       # « » : tous, à la suite
            l = [(i, e) for i, e in l if (e.raison or "Laissé en place") == raison]
        return dict(total=len(l), lignes=[self._ligne(i, e) for i, e in l[debut: debut + PAGE]])

    def ajouter_type(self, t):
        l = self.s.mem.reglages()["types"]
        if t in genres.GENRES and t not in l:
            self.s.mem.regler("types", l + [t])
        return self._refaire()

    # ---------- questions ----------
    def _groupes_questions(self):
        g = collections.OrderedDict()
        for i, e in enumerate(self.s.a.elements):
            if e.etat != "verifier" or (e.role in ("sous-titre", "info") and e.parent is not None):
                continue
            g.setdefault((e.oeuvre if e.oeuvre is not None else -1 - (hash(e.dossier) % 10**6), bool(e.dest), re.sub(r"\d+", "0", e.raison)), []).append(i)
        return g

    def questions(self):
        self._exiger()
        r, a = [], self.s.a
        for q, ((o, _, _), ids) in enumerate(self._groupes_questions().items()):
            e = a.elements[ids[0]]
            ov = a.oeuvres[o] if o >= 0 else None
            nom = a.noms[o] if ov else ""
            x = dict(id=q, n=len(ids), titre=nom, raison=e.raison, fichiers=[self._ligne(i, a.elements[i]) for i in ids[:12]], pistes=[])
            if ov and not ov.sur and ov.pistes:
                x["genre"] = "titre"
                for p, (texte, serie, _) in enumerate(ov.pistes[:3]):
                    s = self.s.base.series[serie] if serie is not None else None
                    x["pistes"].append(dict(p=p, texte=texte, autre=s.anglais if s and s.anglais != s.romaji else "", annee=s.annee if s else None))
            elif e.role == "video" and not e.dest:
                x["genre"] = "numero"
            else:
                x["genre"] = "doute"
            r.append(x)
        return r

    def repondre(self, q, choix, valeur=None):
        """choix : piste, distincte, oui, laisser."""
        self._exiger()
        l = list(self._groupes_questions().items())
        if not 0 <= q < len(l):
            raise Demande("Cette question n'existe plus.")
        (o, _, _), ids = l[q]
        els = [self.s.a.elements[i] for i in ids]
        if choix == "laisser":
            self.s.laisser(els)
        elif choix == "piste":
            _, serie, cle = self.s.a.oeuvres[o].pistes[int(valeur)]
            if serie is not None:
                self.s.rattacher(o, serie)
            else:
                self.s.reunir(o, next(i for i, x in enumerate(self.s.a.oeuvres) if any(t.cle == cle for t in x.titres)))
        elif choix in ("distincte", "oui"):
            self.s.accepter(els)
        else:
            raise Demande("Réponse inconnue.")
        return self._refaire()

    # ---------- corrections ----------
    def chercher(self, texte):
        self._exiger()
        return [dict(texte=t, genre=g, valeur=v) for t, g, v in self.s.chercher(texte)]

    def internet(self, texte):
        try:
            r = en_ligne.chercher(texte.strip()) if texte.strip() else []
        except en_ligne.HorsLigne as e:
            raise Demande(str(e))
        vus = []
        for x in r:
            for n in dict.fromkeys((x["fr"], x["en"])):
                vus.append(dict(texte=n, aide=x["description"], genre="nom", valeur=n))
        return vus

    def _elements(self, ids):
        self._exiger()
        return [self.s.a.elements[int(i)] for i in ids if 0 <= int(i) < len(self.s.a.elements)]

    def nommer(self, groupe, genre, valeur):
        """groupe : « o12 », ou « n5 » pour l'œuvre du fichier 5. genre : nom, serie ou oeuvre."""
        self._exiger()
        if re.fullmatch(r"n\d+", groupe):
            groupe = f"o{self._elements([groupe[1:]])[0].oeuvre}"
        if not re.fullmatch(r"o\d+", groupe) or int(groupe[1:]) >= len(self.s.a.oeuvres):
            raise Demande("Ce groupe n'a pas de titre à changer.")
        o = int(groupe[1:])
        els = [e for e in self.s.a.elements if e.oeuvre == o]
        if genre == "nom":                               # le titre d'une œuvre déjà là : les réunir, plutôt que d'en faire deux du même nom
            k, *noms = natif.cles([str(valeur)] + self.s.a.noms)
            deja = next((i for i, x in enumerate(noms) if k and x == k and i != o), None)
            if deja is not None:
                genre, valeur = "oeuvre", deja
        if genre == "serie":
            self.s.rattacher(o, int(valeur))
        elif genre == "oeuvre":
            if int(valeur) != o:
                self.s.reunir(o, int(valeur))
        else:
            try:
                self.s.nommer(o, str(valeur))
            except ValueError as e:
                raise Demande(str(e))
        self.s.accepte |= {e.cle for e in els}
        return self._refaire()

    def changer_saison(self, n, groupe=None, dossier=None, question=None):
        """Met d'un coup dans la saison n les épisodes d'une question, ou d'un dossier d'arrivée d'une œuvre."""
        self._exiger()
        if not re.fullmatch(r"[1-9]\d?", str(n).strip()):
            raise Demande("Écrivez le numéro de la saison, par exemple 2.")
        if question is not None:
            l = list(self._groupes_questions().values())
            if not 0 <= int(question) < len(l):
                raise Demande("Cette question n'existe plus.")
            els = self._elements(l[int(question)])
        else:
            els = [e for e in self.s.a.elements if e.dest and self._groupe(e) == groupe and self._vers(e).rpartition("\\")[0] == dossier]
        els = [e for e in els if e.role == "video" and e.fiche and e.fiche.episode]
        if not els:
            raise Demande("Il n'y a pas d'épisode ici.")
        deja = self.s.mem.fichiers()
        for e in els:
            self.s.corriger_fichier(e, int(n), e.fiche.episode, None, deja.get(f"{e.nom}|{e.taille}", [""])[-1])
            self.s.accepte.add(e.cle)
        return self._refaire()

    def corriger(self, i, titre, type_, saison, episode):
        e = self._elements([i])[0]
        if type_ not in TYPES or e.fiche is None:
            raise Demande("Type inconnu.")
        s, ep, titre = str(saison).strip(), str(episode).strip().replace(",", "."), re.sub(r"\s+", " ", titre).strip()
        if type_ == "film":
            s = ep = None
        else:
            if not re.fullmatch(r"\d{1,4}(\.5)?", ep) or not re.fullmatch(r"\d{0,2}", s):
                raise Demande("Écrivez des nombres, par exemple saison 1, épisode 12.")
            ep, s = str(int(ep.split(".")[0])) + (".5" if ep.endswith(".5") else ""), int(s) if s else None
        if not titre:
            raise Demande("Écrivez un titre.")
        avant = self.s.a.noms[e.oeuvre] if e.oeuvre is not None else ""
        deja = self.s.mem.fichiers().get(f"{e.nom}|{e.taille}", [""])[-1]           # titre écrit à la main une fois précédente
        self.s.corriger_fichier(e, s, ep, TYPES[type_], "" if titre == avant and not deja else titre)
        self.s.accepte.add(e.cle)
        return self._refaire()

    def fichier(self, i):
        e = self._elements([i])[0]
        f = e.fiche
        if f is None:
            raise Demande("Ce fichier n'est pas une vidéo.")
        return dict(i=i, nom=e.nom, titre=self.s.a.noms[e.oeuvre] if e.oeuvre is not None else f.titre, saison="" if f.saison is None else f.saison, episode=f.episode or "",
                    type="film" if f.episode is None else "ova" if f.genre == "ova" else "special" if f.genre in ("special", "mini") else "episode")

    def laisser(self, groupe=None, ids=()):
        els = self._elements(ids) if groupe is None else [e for e in self.s.a.elements if e.etat == "sur" and self._groupe(e) == groupe]
        self.s.laisser(els)
        return self._refaire()

    # ---------- doublons ----------
    def doublons(self, debut=0):
        self._exiger()
        a, l = self.s.a, []
        for k, ids in a.groupes.items():
            if any(a.elements[i].etat == "doublon" for i in ids):
                l.append((k, ids))
        r = []
        for k, ids in l[debut: debut + 100]:
            els = [a.elements[i] for i in ids]
            v = []
            for i, e in zip(ids, els):
                f = e.fiche
                v.append(dict(i=i, nom=e.nom, dossier=os.path.dirname(e.cle), taille=disques.taille(e.taille), resolution=f.resolution if f else "", equipe=f.groupe if f else "", identique=bool(e.identique), voix=_voix(e), abime=e.abime))
            r.append(dict(cle=k, titre=self._titre(els[0]), versions=v))
        faits = []                                       # les 200 premiers : au-delà, « revenir en arrière » suffit
        for k, ids in a.groupes.items():
            if len(faits) < 200 and self._choisi(ids):
                g = next(a.elements[i] for i in ids if a.versions[a.elements[i].cle] == "principal")
                faits.append(dict(cle=k, titre=self._titre(g), garde=g.nom, n=len(ids) - 1, autres=next((v for i in ids if (v := a.versions[a.elements[i].cle]) != "principal"), "")))
        return dict(total=len(l), groupes=r, faits=faits)

    def _titre(self, e):
        return pistes.sans_marque(e.dest.rpartition("\\")[2]).rpartition(".")[0] or e.nom

    def _choisi(self, ids):
        a = self.s.a
        return analyse.choisi(a, [a.elements[i] for i in ids])

    def revenir(self):
        """Marche arrière : annule le dernier choix de versions."""
        self._exiger()
        self.s.revenir()
        return self.resume()

    def reprendre_choix(self, cle):
        """Repose la question pour un seul doublon."""
        self._exiger()
        if cle not in self.s.a.groupes:
            raise Demande("Ce doublon n'existe plus.")
        self.s.memoriser(self._titre(self.s.a.elements[self.s.a.groupes[cle][0]]))
        self.s.reprendre_choix(cle)
        self.s.replacer()
        return self.resume()

    def versions(self, cle, i, autres):
        """cle None : tous les doublons d'un coup, en gardant la meilleure version."""
        self._exiger()
        if autres not in ("ecarter", "etiquette", "laisser"):
            raise Demande("Choix inconnu.")
        if cle is not None and not (cle in self.s.a.groupes and int(i) in self.s.a.groupes[cle]):
            raise Demande("Ce doublon n'existe plus.")
        self.s.memoriser("tous les doublons d'un coup" if cle is None else self._titre(self.s.a.elements[int(i)]))
        if cle is None:
            self.s.choisir_tout(autres)
        else:
            self.s.choisir_versions(cle, self.s.a.elements[int(i)], autres)
        self.s.replacer()
        return self.resume()

    # ---------- ranger, annuler ----------
    def _executer(self, x, f):
        self.travail, self.stop = "tri", False
        total, copie, debut = max(1, x.transferts()[0]), [0], time.monotonic()

        def avance(n):
            copie[0] += n
            v = copie[0] / max(0.1, time.monotonic() - debut)
            reste = int((total - copie[0]) / max(1, v) / 60)
            self._suivi(f"Copie de {disques.taille(copie[0])} sur {disques.taille(total)}, " + (f"encore {reste} min environ" if reste > 0 else "bientôt fini"), min(1, copie[0] / total))
        try:
            return f(suivi=lambda i, n, nom: self._suivi(f"{i + 1} sur {n} : {os.path.basename(nom)}", i / max(1, n)), arreter=lambda: self.stop, avance=avance)
        except execution.ErreurPlan as e:
            raise Demande(str(e))
        finally:
            self.travail = ""

    def ranger(self):
        self._exiger()
        if not self.s.resume()["prets"]:
            raise Demande("Il n'y a rien à ranger.")
        try:
            x = self.s.preparer()
        except execution.ErreurPlan as e:
            raise Demande(str(e))
        self._executer(x, lambda **k: self.s.appliquer(x, **k))
        self.s.a = None
        return self._bilan(x)

    def _bilan(self, x):
        return dict(self._tri(x), erreurs=[dict(fichier=x.etapes[n]["de"], raison=m) for n, m in list(x.erreurs.items())[:200]])

    def _tri(self, x):
        return dict(id=x.ident, date=time.strftime("%d/%m/%Y à %H:%M", time.localtime(x.plan["date"])), dossiers=x.racines, ouvrir=x.plan.get("lieu") or x.racines[0], etat=x.etat, faits=len(x.faits), total=len(x.etapes),
                    gardes=disques.taille(x.transferts()[1]) if x.transferts()[1] else "", annulable=bool(x.faits) or x.etat in ("en cours", "interrompu", "annulation"), reprenable=x.etat in ("prêt", "en cours", "interrompu", "partiel"))

    def _trouver(self, ident):
        x = next((x for x in execution.tris() if x.ident == ident), None)
        if x is None:
            raise Demande("Ce tri n'existe plus.")
        return x

    def historique(self):
        return [self._tri(x) for x in execution.tris()[:60]]

    def detail_tri(self, ident):
        x = self._trouver(ident)
        return [dict(avant=e["de"], apres=e["vers"], note="" if n in x.faits else x.erreurs.get(n, "Pas fait")) for n, e in enumerate(x.etapes[:2000])]

    def annuler(self, ident):
        x = self._trouver(ident)
        x.erreurs = {}
        self._executer(x, x.annuler)
        self.s.noter(x)
        self.s.a = None
        x.erreurs = getattr(x, "echecs_annulation", {})
        return self._bilan(x)

    def reprendre(self, ident):
        x = self._trouver(ident)
        x.erreurs = {}
        self._executer(x, x.appliquer)
        self.s.noter(x)
        self.s.a = None
        return self._bilan(x)

    def liberer(self, ident):
        x = self._trouver(ident)
        refus = self._executer(x, lambda avance, **k: x.liberer(**k))
        x.erreurs = refus
        return self._bilan(x)

    # ---------- réglages ----------
    def reglages(self):
        r = self.s.mem.reglages()
        return dict(langue=r["langue"], langues=LANGUES, regrouper=r["regrouper"], dossiers=r["dossiers"], exe=bool(self._exe()), categories=r["categories"], langue_sous_titre=r["langue_sous_titre"], multi=r["multi"], vides=r["vides"],
                    modeles=[dict(id=k, nom=n, valeur=r[k], champs=nommage.CHAMPS[k]) for k, n in (("modele_serie", "Séries"), ("modele_film", "Films"), ("modele_special", "Spéciaux et OVA"))]
                    + [dict(id=k, nom=g.nom, valeur=r["modeles"].get(k, g.modele), champs=g.champs) for k, g in genres.GENRES.items() if k != "video"])

    EXEMPLE = dict(titre="Frieren", saison="01", episode="03", annee="2023", equipe="Équipe", resolution="1080p", titre_episode="Le départ", special="OVA 01", numero="01", nom="Mon fichier", extension="pdf", mois="04",
                   jour="12", dossier="Téléchargements", categorie="Factures", auteur="Victor Hugo", serie="", artiste="Daft Punk", album="Discovery", piste="03", contenu="photos")

    def apercu(self, ident, modele):
        champs = nommage.CHAMPS.get(ident) or genres.GENRES[ident].champs
        try:
            modeles.verifier(modele, champs)
        except modeles.ErreurModele as e:
            return dict(ok=False, texte=str(e))
        return dict(ok=True, texte=modeles.remplir(modele, self.EXEMPLE, nommage.valide))

    def regler(self, d):
        m = self.s.mem
        if d["langue"] not in LANGUES or not (d["regrouper"] in ("espace", "copies", "non") or d["regrouper"] in m.reglages()["dossiers"]):
            raise Demande("Réglage inconnu.")
        autres = {}
        for k, v in d["modeles"].items():
            a = self.apercu(k, v)
            if not a["ok"]:
                raise Demande(a["texte"])
            if k in nommage.CHAMPS:
                m.regler(k, v.strip())
            elif v.strip() != genres.GENRES[k].modele:
                autres[k] = v.strip()
        m.regler("modeles", autres)
        m.regler("langue", d["langue"])
        m.regler("regrouper", d["regrouper"])
        for k in ("categories", "langue_sous_titre", "multi", "vides"):
            m.regler(k, bool(d[k]))
        return self._refaire() if self.s.a else None

    # ---------- règles ----------
    def regles(self):
        l = self.s.mem.regles()
        return dict(regles=[dict(id=r.id, nom=r.nom, modele=r.modele, genres=r.genres, extensions=r.extensions, mots=r.mots, dossier=r.dossier, active=r.active, exemples=len(r.exemples)) for r in l],
                    pretes=[dict(nom=n, modele=m, mots=[y.strip() for y in x.split(",")]) for n, m, x in regles.PRETES if n not in [r.nom for r in l]],
                    genres=[dict(id=k, nom=g.nom, champs=g.champs) for k, g in genres.GENRES.items()])

    def regle(self, d, exemples=()):
        """Crée ou modifie une règle ; « exemples » : fichiers de l'analyse à imiter."""
        l = self.s.mem.regles()
        ancienne = next((r for r in l if r.id == d.get("id")), None)
        texte = lambda k: [str(x).strip() for x in d.get(k, []) if str(x).strip()]
        r = regles.Regle(str(d["nom"]).strip(), str(d["modele"]).strip(), [g for g in d.get("genres", []) if g in genres.GENRES], texte("extensions"), texte("mots"), str(d.get("dossier", "")).strip(), bool(d.get("active", True)))
        if ancienne:
            r.id, r.exemples = ancienne.id, list(ancienne.exemples)
        els = self._elements(exemples) if exemples else []
        essai = regles.Regle(**{**r.dict(), "exemples": r.exemples or ([["x"]] if els else [])})
        try:
            essai.valider()
        except modeles.ErreurModele as e:
            raise Demande(str(e))
        if els:
            self.s.apprendre(r, els)
            self.s.accepte |= {e.cle for e in els}
        else:
            self.s.mem.enregistrer_regles([r if x.id == r.id else x for x in l] + ([] if ancienne else [r]))
        return self._refaire() if self.s.a else None

    def ordre_regles(self, ids):
        """Garde les règles citées, dans cet ordre ; les autres sont supprimées."""
        l = {r.id: r for r in self.s.mem.regles()}
        self.s.mem.enregistrer_regles([l[i] for i in ids if i in l])
        return self._refaire() if self.s.a else None

    # ---------- divers ----------
    @staticmethod
    def _exe():
        """Chemin de Trieur.exe, ou "" quand on lance le code avec Python."""
        return "" if os.path.basename(sys.executable).lower().startswith("python") else sys.executable

    def raccourci(self):
        from .fenetre import raccourci
        if not self._exe():
            raise Demande("Le raccourci se crée depuis Trieur.exe.")
        raccourci(self._exe())

    def exporter(self):
        self._exiger()
        p = self.fenetre.choisir("Enregistrer le plan", "plan.csv") if self.fenetre else ""
        if p:
            exporter(self.s.a, p if p.lower().endswith((".csv", ".json")) else p + ".csv")
        return p

    def ouvrir(self, chemin):
        """Ouvre dans l'Explorateur un des dossiers choisis, jamais un fichier."""
        p = os.path.normpath(str(chemin))
        connus = self.s.mem.reglages()["dossiers"] + [r for x in execution.tris()[:60] for r in x.racines]
        if os.path.isdir(p) and any((p + "\\").lower().startswith(r.rstrip("\\").lower() + "\\") for r in connus):
            os.startfile(p, "explore")
        else:
            raise Demande("Ce dossier n'est plus accessible.")

    def _exiger(self):
        if not self.s.a:
            raise Demande("Lancez d'abord une analyse.")
