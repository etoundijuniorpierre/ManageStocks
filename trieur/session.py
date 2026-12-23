"""Ce que l'interface et la ligne de commande partagent : analyser, corriger, appliquer, annuler."""
import collections
import gc
import json
import re
import threading

from . import analyse, disques, execution, lieux, memoire, modeles, natif, regles, titres


class Session:
    def __init__(self, mem=None):
        self.mem = mem or memoire.Memoire()
        self._base, self._verrou = None, threading.Lock()
        self.a = None
        self.racines, self.liste, self.espaces = [], None, None
        self.accepte, self.versions, self.exclus = set(), {}, set()
        self.passe = []                                  # choix de versions précédents, pour revenir en arrière
        self.regarder = True
        self.arrivee, self.occupes = "", set()           # dossier où tout ranger, s'il est désigné ; vaut pour cette analyse

    @property
    def base(self):
        with self._verrou:
            if self._base is None:
                b = titres.BaseTitres()
                b.indexer(self.mem.alias(b))
                gc.freeze()                              # la base ne change plus : inutile de la parcourir sans cesse
                self._base = b
        return self._base

    # -- analyse
    def analyser(self, racines, suivi=lambda t, p: None, liste=None, regarder=True, espaces=None):
        if list(racines) != self.racines:
            self.arrivee, self.occupes = "", set()
        self.racines, self.liste, self.regarder, self.espaces = list(racines), liste, regarder, espaces
        self.accepte, self.versions, self.exclus, self.passe = set(), {}, set(), []
        self.mem.regler("dossiers", self.racines)
        return self.refaire(suivi, True)

    def refaire(self, suivi=lambda t, p: None, neuf=False):
        """Recalcule le plan après une correction. L'inventaire du disque n'est relu que si « neuf »."""
        if neuf and self.liste is None:
            inv = []
            rs = analyse._racines(self.racines)
            for i, r in enumerate(rs):
                suivi(f"Lecture de {r}", 0.2 * i / len(rs))
                x = natif.parcourir(r)
                inv.append(x)
            self._inv = (rs, inv)
            self.occupes = self._occupes(self.arrivee)
        elif neuf:
            self._inv = (self.racines, self.liste)
        self.a = analyse.analyser(self._inv[0], self.base, self.mem, None, self._inv[1], self.regarder, suivi, self.accepte, self.versions, self.espaces, self.exclus, (self.arrivee, self.occupes))
        return self.a

    def _occupes(self, p):
        """Fichiers déjà présents dans un dossier d'arrivée extérieur aux dossiers choisis : rien ne prendra leur place."""
        rs = self._inv[0]
        if not p or any(analyse.dedans(p, r) for r in rs):
            return set()
        chez = [r[len(p.rstrip("\\")) + 1:].lower().rstrip("\\") + "\\" for r in rs if analyse.dedans(r, p)]
        return {x[3].lower() for x in natif.parcourir(p) or () if x[0] == "F" and not x[3].lower().startswith(tuple(chez))}

    def viser(self, p):
        """Tout ranger dans le dossier p ; « » : dans les dossiers mères ou à la racine, selon le réglage."""
        self.occupes, self.arrivee = self._occupes(p), p
        self.a.arrivee, self.a.occupes = self.arrivee, self.occupes
        self.replacer()

    def actualiser(self, suivi=lambda t, p: None):
        """Relit les dossiers en gardant les réponses déjà données. -> (fichiers nouveaux ou modifiés, fichiers disparus)"""
        photo = lambda: {e.cle: (e.taille, e.date) for e in self.a.elements}
        avant = photo()
        self.refaire(suivi, True)
        apres = photo()
        return sum(avant.get(k) != v for k, v in apres.items()), sum(k not in apres for k in avant)

    def replacer(self):
        """Après un choix de versions : seul le plan change, la réponse est immédiate."""
        return analyse.replacer(self.a, self.base, self.mem, self.regarder, self.versions)

    # -- décisions
    def accepter(self, els):
        self.accepte |= {e.cle for e in els if e.dest}
        for e in els:                                    # accepter une œuvre proposée comme distincte : on le retient
            if e.oeuvre is not None and not self.a.oeuvres[e.oeuvre].sur:
                self.nommer(e.oeuvre, self.a.oeuvres[e.oeuvre].nom_local)

    def _cles(self, o):
        from .regroupement import cle_correction
        return [cle_correction(t) for t in self.a.oeuvres[o].titres]

    def nommer(self, o, nom):
        """Ces fichiers sont l'œuvre « nom ». Le même nom donné à deux œuvres les réunit."""
        nom = re.sub(r"\s+", " ", nom).strip()
        if not nom:
            raise ValueError("Le titre est vide.")
        for k in self._cles(o):
            self.mem.corriger_titre(k, "nom", nom)

    def rattacher(self, o, serie):
        """Ces fichiers sont la série n° « serie » de la base."""
        s = self.base.series[serie]
        for k in self._cles(o):
            self.mem.corriger_titre(k, "serie", s.romaji, s.annee)

    def reunir(self, o, avec):
        """« o » est la même œuvre que « avec »."""
        x = self.a.oeuvres[avec]
        if x.serie is not None:
            self.rattacher(o, x.serie)
        else:
            self.nommer(o, x.nom_local)
            self.nommer(avec, x.nom_local)

    def corriger_fichier(self, e, saison, episode, genre, titre=""):
        self.mem.corriger_fichier(e.nom, e.taille, saison, episode, genre, titre)

    def laisser(self, els):
        """Ne pas toucher à ces fichiers cette fois-ci."""
        self.exclus |= {e.cle for e in els}

    def choisir_versions(self, groupe, principal, autres):
        """principal : élément retenu ; autres : « etiquette », « ecarter » ou « laisser »."""
        if autres not in ("etiquette", "ecarter", "laisser"):
            raise ValueError(autres)
        for i in self.a.groupes[groupe]:
            e = self.a.elements[i]
            self.versions[e.cle] = "principal" if e is principal else autres

    def memoriser(self, titre):
        """À appeler avant de changer les choix de versions : « revenir en arrière » rendra ceux-ci."""
        self.passe = self.passe[-99:] + [(titre, dict(self.versions))]

    def revenir(self):
        if self.passe:
            self.versions = self.passe.pop()[1]
            self.replacer()

    def reprendre_choix(self, groupe):
        """Ce doublon est de nouveau à choisir."""
        for i in self.a.groupes[groupe]:
            self.versions.pop(self.a.elements[i].cle, None)

    def choisir_tout(self, autres):
        """Pour chaque doublon : garder la meilleure version, traiter les autres de la même façon."""
        for k, ids in self.a.groupes.items():
            els = [self.a.elements[i] for i in ids]
            if any(e.etat == analyse.DOUBLON for e in els):
                self.choisir_versions(k, els[0], autres)

    def chercher(self, texte, n=12):
        """Séries de la base et œuvres de l'analyse qui ressemblent au texte. -> [(libellé, genre, identifiant)]"""
        r, k = [], natif.cles([texte])[0] if texte.strip() else ""
        if not k:
            return r
        for i, nom in enumerate(self.a.noms if self.a else []):
            if k in natif.cles([nom])[0]:
                r.append((nom + "  (dans l'analyse)", "oeuvre", i))
        for c in self.base.candidats([texte])[0][:n]:
            s = self.base.series[c.serie]
            autre = f" / {s.anglais}" if s.anglais and s.anglais != s.romaji else ""
            r.append((f"{s.romaji}{autre} ({s.annee or '?'})", "serie", c.serie))
        return r[: n + 4]

    # -- règles
    def apprendre(self, regle, els):
        """Ajoute des fichiers comme exemples d'une règle."""
        from . import genres
        for e in els:
            v = genres.valeurs(e, e.genre, e.racine, self.regarder, True)
            t = " ".join(str(v.get(x) or "") for x in ("titre", "auteur", "texte"))
            m = regles.mots(analyse._stem(e) + " " + e.dossier.replace("\\", " ") + " " + t, 400)
            if m and m not in regle.exemples:
                regle.exemples.append(m)
        l = self.mem.regles()
        l = [regle if r.id == regle.id else r for r in l] + ([] if any(r.id == regle.id for r in l) else [regle])
        self.mem.enregistrer_regles(l)

    # -- exécution
    def preparer(self):
        l = self.lieux()
        return execution.Execution.creer(self.a.racines, analyse.operations(self.a), self.mem.reglages()["vides"], sorted(self.a.gardes), l[0][0] if l else "")

    def lieux(self):
        """[(dossier où les séries sont rangées, nombre de fichiers)], le plus rempli d'abord."""
        a = self.a
        return collections.Counter(analyse.joindre(a.racines[e.vers], e.mere).rstrip("\\") + ("\\" if not e.mere and lieux.est_disque(a.racines[e.vers]) else "") for e in a.elements
                                   if e.etat in (analyse.SUR, analyse.EN_PLACE) and e.dest and e.regle != "écarté" and e.role not in ("sous-titre", "info")).most_common()

    def appliquer(self, x, **k):
        etat = x.appliquer(**k)
        self._retenir()
        self.noter(x)
        return etat

    def _retenir(self):
        """Un titre raccourci par nous doit être reconnu au prochain passage."""
        if self.a is None:
            return
        connus = set(self.mem.corrections(self.base))
        for o, nom in zip(self.a.oeuvres, self.a.noms):
            if o.serie is not None and o.sur:
                s = self.base.series[o.serie]
                an = re.search(r" \((\d{4})\)$", nom)
                court = nom[: an.start()] if an else nom
                k = analyse.cle_titre(court, int(an[1]) if an else None)
                if k not in connus and natif.cles([s.romaji])[0] != natif.cles([court])[0]:
                    self.mem.corriger_titre(k, "serie", s.romaji, s.annee)

    def noter(self, x):
        self.mem.noter(x.ident, " + ".join(x.racines), x.etat, len(x.faits))

    # -- résumé
    def resume(self):
        a, r = self.a, {}
        for e in a.elements:
            r.setdefault(e.etat, []).append(e)
        n = lambda k: len(r.get(k, []))
        return dict(prets=n(analyse.SUR), en_place=n(analyse.EN_PLACE), verifier=n(analyse.VERIFIER), doublons=n(analyse.DOUBLON), laisses=n(analyse.IGNORE),
                    copier=sum(a.a_copier.values()), conseils=a.conseils, illisibles=len(a.illisibles))


def exporter(a, chemin):
    """Plan lisible : JSON complet, ou CSV pour un tableur selon l'extension."""
    lignes = [dict(etat=e.etat, avant=e.cle, apres=analyse.joindre(a.racines[e.vers], e.dest) if e.dest else "", raison=e.raison, octets=e.taille, genre=e.genre) for e in a.elements]
    if str(chemin).lower().endswith(".csv"):
        import csv
        with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, ["etat", "avant", "apres", "raison", "octets", "genre"], delimiter=";")
            w.writeheader()
            # un nom qui commence par = + - @ serait une formule pour le tableur
            w.writerows({k: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v for k, v in l.items()} for l in lignes)
    else:
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(lignes, f, ensure_ascii=False, indent=1)
