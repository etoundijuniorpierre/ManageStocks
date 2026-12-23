"""Ce que l'application retient : réglages, corrections, historique des tris."""
import json
import os
import sqlite3
import time
from pathlib import Path


def dossier():
    d = Path(os.environ.get("TRIEUR_VIDEO_DONNEES") or Path.home() / ".trieur-video")
    d.mkdir(parents=True, exist_ok=True)
    return d


REGLAGES = {"langue": "romaji", "modele_serie": "{titre}\\Saison {saison}\\{titre} - S{saison}E{épisode}", "modele_film": "Films\\{titre} ({année})",
            "modele_special": "{titre}\\Spéciaux\\{titre} - {spécial}", "categories": True, "langue_sous_titre": False, "multi": True,
            "vides": True, "dossiers": [], "types": ["video"], "modeles": {}, "regrouper": "espace", "ignores": [], "affichages": {}, "lieu": "auto"}


class Memoire:
    def __init__(self, chemin=None):
        self.db = sqlite3.connect(chemin or dossier() / "memoire.sqlite3", check_same_thread=False)
        self.db.executescript("""
            create table if not exists titres(cle text primary key, genre text, valeur text, annee integer);
            create table if not exists fichiers(nom text primary key, saison integer, episode text, genre text, titre text);
            create table if not exists alias(nom text primary key, romaji text, annee integer);
            create table if not exists historique(id text primary key, date real, racine text, etat text, nombre integer);
            create table if not exists regles(id text primary key, ordre integer, valeur text);
            create table if not exists reglages(cle text primary key, valeur text);
            create table if not exists audio(cle text primary key, multi integer);
        """)

    def reglages(self):
        r = dict(REGLAGES)
        r.update({k: json.loads(v) for k, v in self.db.execute("select cle, valeur from reglages")})
        return r

    def regler(self, cle, valeur):
        with self.db:
            self.db.execute("insert or replace into reglages values(?,?)", (cle, json.dumps(valeur)))

    # -- corrections de titres : (« serie », romaji, année) ou (« nom », texte)
    def corriger_titre(self, cle, genre, valeur, annee=0):
        with self.db:
            self.db.execute("insert or replace into titres values(?,?,?,?)", (cle, genre, valeur, annee or 0))

    def corrections(self, base):
        r = {}
        for cle, g, v, a in self.db.execute("select cle, genre, valeur, annee from titres"):
            if g == "serie":
                i = base.par_romaji.get((v, a))
                if i is not None:
                    r[cle] = ("serie", i)
            else:
                r[cle] = ("nom", v)
        return r

    # -- corrections d'un seul fichier, reconnu à son nom et à sa taille
    def corriger_fichier(self, nom, taille, saison, episode, genre, titre=""):
        with self.db:
            self.db.execute("insert or replace into fichiers values(?,?,?,?,?)", (f"{nom}|{taille}", saison, episode, genre, titre))

    def fichiers(self):
        return {n: x for n, *x in self.db.execute("select nom, saison, episode, genre, titre from fichiers")}

    # -- vidéos à plusieurs langues audio, reconnues à leur taille et à leur date : un nouveau tri ne rouvre pas les fichiers
    def audio(self):
        return {k: bool(m) for k, m in self.db.execute("select cle, multi from audio")}

    def retenir_audio(self, d):
        if d:
            with self.db:
                self.db.executemany("insert or replace into audio values(?,?)", [(k, int(m)) for k, m in d.items()])

    def apprendre_alias(self, nom, romaji, annee):
        with self.db:
            self.db.execute("insert or replace into alias values(?,?,?)", (nom, romaji, annee))

    def alias(self, base):
        return [(n, base.par_romaji[(r, a)]) for n, r, a in self.db.execute("select nom, romaji, annee from alias") if (r, a) in base.par_romaji]

    # -- règles de rangement de l'utilisateur
    def regles(self):
        from .regles import Regle
        return [Regle(**json.loads(v)) for v, in self.db.execute("select valeur from regles order by ordre")]

    def enregistrer_regles(self, l):
        with self.db:
            self.db.execute("delete from regles")
            self.db.executemany("insert into regles values(?,?,?)", [(r.id, i, json.dumps(r.dict(), ensure_ascii=False)) for i, r in enumerate(l)])

    def noter(self, ident, racine, etat, nombre):
        with self.db:
            self.db.execute("insert into historique values(?,?,?,?,?) on conflict(id) do update set etat=excluded.etat, nombre=excluded.nombre",
                            (ident, time.time(), str(racine), etat, nombre))

    def historique(self):
        return self.db.execute("select id, date, racine, etat, nombre from historique order by date desc").fetchall()
