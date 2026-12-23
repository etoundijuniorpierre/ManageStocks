"""Règles de l'utilisateur : quels fichiers, et où les ranger.

Une règle reconnaît un fichier par son genre, son extension, des mots, ou par
ressemblance avec des exemples montrés. L'apprentissage se fait sur place, en
quelques millisecondes : on compte les mots des exemples et on les compare à ceux
du reste du dossier. Rien ne sort de l'ordinateur.
"""
import collections
import math
import re
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field

from . import genres, modeles

SUR = 3.0            # rapport de vraisemblance (log) d'un classement accepté
PISTE = 1.2
MARGE = 1.5
VIDES = set("le la les un une des du de et en au aux pour par sur dans avec sans the a an of and to in for on at is are be this that il elle est sont ce cette son sa ses mon ma mes votre vos nos "
            "pdf doc docx txt copie copy final version document sans titre scan img image page www com http https".split())


@dataclass
class Regle:
    nom: str
    modele: str
    genres: list = field(default_factory=list)           # vide : tous
    extensions: list = field(default_factory=list)
    mots: list = field(default_factory=list)             # au moins un, dans le nom, le dossier ou le texte
    dossier: str = ""                                    # seulement les fichiers de ce dossier
    active: bool = True
    exemples: list = field(default_factory=list)         # [liste de mots de chaque exemple]
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def dict(self):
        return asdict(self)

    def valider(self):
        """Lève ErreurModele avec une explication si la règle ne peut pas fonctionner."""
        if not self.nom.strip():
            raise modeles.ErreurModele("Donnez un nom à la règle.")
        gs = self.genres or list(genres.GENRES)
        connus = set.intersection(*(set(genres.GENRES[g].champs) for g in gs))
        modeles.verifier(self.modele, connus)
        if not (self.genres or self.extensions or self.mots or self.exemples or self.dossier):
            raise modeles.ErreurModele("La règle prendrait tous les fichiers : ajoutez un genre, une extension, des mots ou des exemples.")


# Règles toutes prêtes, proposées dans l'interface. Rien n'est actif d'office.
PRETES = [
    ("Factures", r"Documents\Factures\{année}\{nom}", "facture, factures, invoice, reçu, receipt, bon de commande, order confirmation"),
    ("Contrats", r"Documents\Contrats\{nom}", "contrat, bail, avenant, convention, contract, agreement"),
    ("Banque", r"Documents\Banque\{année}\{nom}", "relevé de compte, relevé bancaire, bank statement, virement, RIB, IBAN"),
    ("Impôts", r"Documents\Impôts\{année}\{nom}", "impôt, impôts, avis d'imposition, déclaration de revenus, taxe foncière, tax return"),
    ("Salaire", r"Documents\Salaire\{année}\{nom}", "bulletin de paie, bulletin de salaire, fiche de paie, payslip"),
    ("Santé", r"Documents\Santé\{année}\{nom}", "ordonnance, mutuelle, analyse de sang, compte rendu médical, certificat médical, prescription"),
    ("CV et candidatures", r"Documents\Emploi\{nom}", "CV, curriculum vitae, lettre de motivation, resume, cover letter"),
    ("Cours", r"Documents\Cours\{dossier}\{nom}", "cours, TD, TP, chapitre, exercices, examen, lecture notes, syllabus"),
    ("Identité", r"Documents\Identité\{nom}", "passeport, carte d'identité, permis de conduire, acte de naissance, titre de séjour, passport"),
]


def norme(t):
    return unicodedata.normalize("NFD", t.lower()).encode("ascii", "ignore").decode()


def mots(t, maxi=1500):
    """Mots distincts d'un texte, accents et pluriels simples retirés."""
    r = {}
    t = re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", t)        # « FactureEDF » -> « Facture EDF »
    for m in re.findall(r"[^\W\d_]{2,}", norme(t)):
        if m not in VIDES and len(m) < 25:
            r[m[:-1] if len(m) > 4 and m[-1] in "sx" else m] = None
            if len(r) >= maxi:
                break
    return list(r)


def contient(texte, expressions):
    """Première expression présente en mots entiers, ou None."""
    t = " " + re.sub(r"[\W_]+", " ", norme(re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z])", " ", texte))) + " "
    for x in expressions:
        k = re.sub(r"[\W_]+", " ", norme(x)).strip()
        if k and (f" {k} " in t or f" {k}s " in t):
            return x
    return None


class Classeur:
    """Choisit une règle pour un fichier."""

    def __init__(self, regles):
        self.regles = [r for r in regles if r.active]
        self.apprises = [r for r in self.regles if r.exemples]
        self.fond, self.n = collections.Counter(), 0
        self.lit_texte = any(r.mots or r.exemples for r in self.regles)

    def preparer(self, documents):
        """documents : mots de chaque fichier du dossier, pour savoir lesquels sont banals."""
        for d in documents:
            self.fond.update(set(d))
            self.n += 1
        self.compte = {r.id: collections.Counter(m for x in r.exemples for m in set(x)) for r in self.apprises}

    def _admet(self, r, g, ext, dossier):
        return ((not r.genres or g in r.genres) and (not r.extensions or ext.lower().lstrip(".") in [x.lower().lstrip(".") for x in r.extensions])
                and (not r.dossier or norme(r.dossier).strip("\\") in norme(dossier).split("\\") or norme(dossier).startswith(norme(r.dossier).strip("\\"))))

    def choisir(self, g, ext, dossier, nom, texte, sac):
        """-> (règle, sûr, explication) ou (None, True, "")"""
        for r in self.regles:                            # d'abord ce qui est dit explicitement, dans l'ordre
            if not self._admet(r, g, ext, dossier):
                continue
            if r.mots:
                x = contient(nom, r.mots)
                if x:
                    return r, True, f"« {x} » dans le nom"
            elif not r.exemples:
                return r, True, "genre, extension ou dossier"
        for r in self.regles:
            if r.mots and self._admet(r, g, ext, dossier):
                x = contient(texte[:3000] + " " + dossier.replace("\\", " "), r.mots)
                if x:
                    return r, True, f"« {x} » dans le texte ou le dossier"
        notes = []
        for r in self.apprises:
            if self._admet(r, g, ext, dossier):
                c, n, s, preuves = self.compte[r.id], len(r.exemples), 0.0, []
                for m in sac:
                    fond = (self.fond[m] + 0.5) / (self.n + 1)
                    p = (c[m] + 2 * fond) / (n + 2)
                    d = math.log(p / fond)
                    if c[m]:
                        s += min(d, 2.5)
                        preuves.append((d, m))
                    else:
                        s += max(d, -0.05)               # un mot nouveau ne dit presque rien
                notes.append((s, r, [m for d, m in sorted(preuves, reverse=True)[:3]]))
        notes.sort(key=lambda x: -x[0])
        if notes and notes[0][0] >= PISTE:
            s, r, pr = notes[0]
            avance = s - (notes[1][0] if len(notes) > 1 else 0)
            return r, s >= SUR and avance >= MARGE, "ressemble à vos exemples : " + ", ".join(pr)
        return None, True, ""
