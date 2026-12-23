"""python -m trieur                      -> interface
python -m trieur DOSSIER [DOSSIER...] -> plan en texte, rien n'est déplacé
"""
import argparse
import collections
import os
import sys


def principal():
    p = argparse.ArgumentParser(prog="trieur", description="Trie et renomme les fichiers avec une petite IA locale.")
    p.add_argument("dossiers", nargs="*", help="un ou plusieurs dossiers ou disques ; sans dossier, ouvre l'interface")
    p.add_argument("--types", default=None, help="genres à trier, séparés par des virgules : video, livre, bd, document, image, musique, archive, programme, perso, autre")
    p.add_argument("--dans", default="auto", help="où ranger : auto (dossiers mères), racine, ou un dossier")
    p.add_argument("--plan", help="écrit le plan dans ce fichier .json ou .csv")
    p.add_argument("--appliquer", action="store_true", help="exécute le plan après confirmation")
    p.add_argument("--annuler", metavar="TRI", help="annule un tri (« dernier » pour le plus récent)")
    o = p.parse_args()
    if not o.dossiers and not o.annuler:
        try:
            from .interface import lancer
            from .natif import verifier
            verifier()
        except (ImportError, OSError, RuntimeError) as e:              # sans console, l'erreur ne se verrait pas
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Un fichier de Trieur manque ou a été bloqué, peut-être par l'antivirus.\n\nDécompressez à nouveau toute l'archive, puis ouvrez Trieur.exe.\n\n({e})", "Trieur", 0x30)
            return 1
        return lancer()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from . import disques, execution, session
    if o.annuler:
        l = execution.tris()
        x = next((x for x in l if x.ident == o.annuler or (o.annuler == "dernier" and x.faits)), None)
        if x is None:
            return print("Aucun tri à annuler.")
        print(f"Tri {x.ident} : {len(x.faits)} fichiers -> {x.annuler()}")
        for n, m in x.echecs_annulation.items():
            print("  ", x.etapes[n]["vers"], ":", m)
        return
    for d in o.dossiers:
        if m := disques.protege(d):
            p.error(f"{d} : {m}")
    s = session.Session()
    if o.types:
        from .genres import GENRES
        t = [x.strip() for x in o.types.split(",")]
        if set(t) - set(GENRES):
            p.error("genre inconnu : " + ", ".join(set(t) - set(GENRES)))
        garde = s.mem.reglages
        s.mem.reglages = lambda: {**garde(), "types": t}
    if o.dans not in ("auto", "racine") and (m := disques.protege(o.dans) or (None if os.path.isdir(o.dans) else "dossier introuvable")):
        p.error(f"{o.dans} : {m}")
    avant = s.mem.reglages
    s.mem.reglages = lambda: {**avant(), "lieu": o.dans if o.dans == "racine" else "auto"}
    a = s.analyser(o.dossiers)
    if o.dans not in ("auto", "racine"):
        s.viser(os.path.abspath(o.dans))
    r = s.resume()
    print(f"{r['prets']} prêts, {r['en_place']} déjà en place, {r['verifier']} à vérifier, {r['doublons']} doublons, {r['laisses']} laissés en place")
    if r["copier"]:
        print("À copier d'un disque à l'autre :", disques.taille(r["copier"]))
    for c in r["conseils"]:
        print("!", c)
    for k, l in collections.Counter((e.dest.rpartition("\\")[0], a.racines[e.vers]) for e in a.elements if e.etat == "sur").most_common(None):
        print(f"  {l:4}  {k[1]}  {k[0]}")
    for e in a.elements:
        if e.etat == "verifier":
            print("  ?   ", e.cle, ":", e.raison)
    if o.plan:
        session.exporter(a, o.plan)
        print("Plan écrit :", o.plan)
    if o.appliquer and r["prets"]:
        if input(f"Déplacer {r['prets']} fichiers ? Tapez oui : ").strip().lower() != "oui":
            return print("Rien n'a été déplacé.")
        x = s.preparer()
        print("État :", s.appliquer(x))
        for n, m in x.erreurs.items():
            print("  ", x.etapes[n]["de"], ":", m)


if __name__ == "__main__":
    principal()
