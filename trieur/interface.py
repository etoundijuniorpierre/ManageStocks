"""Ouvre l'application : relie la fenêtre, la page et le moteur."""
import gc
import json
import queue
import threading
import traceback

from . import fenetre, installation
from .memoire import dossier
from .natif import DONNEES
from .pont import Demande, Pont


class Application:
    def __init__(self, session=None):
        self.taches = queue.Queue()
        icone = DONNEES / "trieur.ico"
        self.f = fenetre.Fenetre("Trieur", (DONNEES / "page.html").read_text(encoding="utf-8"), dossier() / "fenetre", self.recevoir, self.peut_fermer, icone if icone.exists() else None)
        self.pont = Pont(session, self.emettre, self.f)
        self.quitter = False

    def emettre(self, nom, **k):
        self.f.dire(json.dumps({"evt": nom, **k}, ensure_ascii=False))

    def recevoir(self, texte):
        """Dans le fil de la fenêtre : on met en file, sauf ce qui doit agir tout de suite."""
        m = json.loads(texte)
        if m["f"] == "arreter":
            self.pont.arreter()
        elif m["f"] == "quitter":
            self.quitter = True
            self.pont.arreter()
            self.taches.put(None)
        else:
            self.taches.put(m)

    def peut_fermer(self):
        if self.pont.travail == "tri" and not self.quitter:
            self.emettre("fermer")                       # la page demande confirmation
            return False
        self.pont.arreter()
        return True

    def travailler(self):
        """Un seul fil fait tout le travail, dans l'ordre des demandes."""
        gc.freeze()
        while (m := self.taches.get()) is not None:
            try:
                r = dict(n=m["n"], r=self.pont.appeler(m["f"], m.get("a", [])))
            except Demande as e:
                r = dict(n=m["n"], e=str(e))
            except Exception as e:                       # imprévu : noté dans un journal local, et montré
                with open(dossier() / "erreurs.txt", "a", encoding="utf-8") as f:
                    f.write(traceback.format_exc() + "\n")
                r = dict(n=m["n"], e=f"Un problème inattendu est survenu : {e or type(e).__name__}")
            self.f.dire(json.dumps(r, ensure_ascii=False))
            if self.quitter:
                break
        self.f.fermer()

    def ouvrir(self):
        t = threading.Thread(target=self.travailler)
        t.start()
        threading.Thread(target=lambda: self.pont.s.base, daemon=True).start()       # la base se charge pendant que l'utilisateur choisit
        try:
            self.f.ouvrir()
        finally:
            self.pont.arreter()
            self.taches.put(None)
            t.join()


def lancer():
    if not fenetre.seul(dossier()):
        return
    try:
        if installation.preparer():
            Application().ouvrir()
    except (fenetre.SansWebView2, OSError) as e:
        fenetre.message(str(e))
