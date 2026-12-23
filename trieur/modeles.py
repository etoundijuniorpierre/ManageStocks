"""Modèles de rangement écrits par l'utilisateur : « {titre}\\Saison {saison}\\{titre} - S{saison}E{episode} ».

Un champ vide disparaît avec les signes qui l'entourent : « {titre} ({année}) » donne « Dune » si l'année manque.
"""
import re
import unicodedata

CHAMP = re.compile(r"\{([^{}]+)\}")
VIDE = "\x00"


def _norme(c):
    return unicodedata.normalize("NFD", c.strip().lower()).encode("ascii", "ignore").decode()


class ErreurModele(ValueError):
    pass


def champs(modele):
    return [_norme(c) for c in CHAMP.findall(modele)]


def verifier(modele, connus):
    """Lève ErreurModele avec une phrase claire si le modèle est inutilisable."""
    connus = {_norme(c) for c in connus}
    if not modele.strip():
        raise ErreurModele("Le modèle est vide.")
    if modele.count("{") != modele.count("}") or "{}" in modele:
        raise ErreurModele("Une accolade n'est pas fermée.")
    for c in CHAMP.findall(modele):
        if _norme(c) not in connus:
            raise ErreurModele(f"Champ inconnu : {{{c}}}. Champs possibles : " + ", ".join("{" + x + "}" for x in sorted(connus)))
    m = modele.replace("/", "\\")
    if re.match(r"^[A-Za-z]:|^\\", m) or ".." in m.split("\\"):
        raise ErreurModele("Le modèle doit rester dans le dossier trié : pas de lettre de disque ni de « .. ».")
    if re.search(r'[<>:"|?*]', CHAMP.sub("", m)):
        raise ErreurModele('Les signes < > : " | ? * sont interdits dans un nom Windows.')
    if m.endswith("\\") or not champs(m.split("\\")[-1]):
        raise ErreurModele("Le dernier morceau donne le nom du fichier : il doit contenir au moins un champ, par exemple {nom}.")


def remplir(modele, valeurs, valide):
    """-> chemin relatif sans extension. Chaque valeur est rendue valide séparément : elle ne peut pas créer de dossier."""
    v = {_norme(k): x for k, x in valeurs.items()}

    def champ(m):
        x = v.get(_norme(m[1]))
        x = "" if x is None else str(x).strip()
        return valide(x) if x else VIDE

    morceaux = []
    for part in modele.replace("/", "\\").split("\\"):
        t = CHAMP.sub(champ, part)
        if VIDE in t:
            t = re.sub(rf"\s*[(\[]\s*{VIDE}\s*[)\]]", "", t)
            t = re.sub(rf"(?:\s*[-–_,]\s*)?(?:\b[A-Za-zÀ-ÿ#°.]{{1,8}}\s?)?{VIDE}(?=\s*[-–_,]|\s*$)", "", t)
            t = t.replace(VIDE, "")
            t = re.sub(r"\s+", " ", t).strip(" -–_,")
        t = t.rstrip(" .")
        if re.match(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", t, re.I):
            t = "_" + t                                  # noms réservés par Windows
        if t:
            morceaux.append(t)
    return "\\".join(morceaux)
