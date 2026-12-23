"""Les disques : place libre, et choix de celui qui accueille une série éparpillée."""
import ctypes
import os
import shutil
from dataclasses import dataclass

GO = 1 << 30


@dataclass
class Disque:
    racine: str
    nom: str
    libre: int
    total: int


def volume(chemin):
    """Identifiant du volume : deux dossiers du même volume se renomment sans copie."""
    p = os.path.abspath(str(chemin))
    while not os.path.exists(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.stat(p).st_dev


def protege(chemin):
    """Raison pour laquelle ce dossier ne doit pas être rangé (Windows, programmes et leurs données), ou None."""
    p = os.path.normpath(os.path.abspath(str(chemin)))
    lettre, reste = os.path.splitdrive(p)
    parts = [x.lower() for x in reste.split("\\") if x]
    if not parts and lettre.lower() == os.environ.get("SystemDrive", "C:").lower():
        return "C'est le disque de Windows. Choisissez plutôt un dossier dedans, comme Vidéos ou Téléchargements."
    if parts and parts[0] in ("windows", "windows.old", "program files", "program files (x86)", "programdata", "recovery", "$recycle.bin", "system volume information", "windowsapps") or "appdata" in parts:
        return "Ce dossier appartient à Windows ou à des programmes : y déplacer des fichiers pourrait les casser. Choisissez un autre dossier."
    return None


def espace(chemin):
    u = shutil.disk_usage(str(chemin))
    return u.free, u.total


def lister():
    """Disques branchés et lisibles."""
    r = []
    if os.name != "nt":
        return r
    k = ctypes.windll.kernel32
    ancien = k.SetErrorMode(1)                           # pas de fenêtre « insérez un disque »
    try:
        m = k.GetLogicalDrives()
        for i in range(26):
            d = f"{chr(65 + i)}:\\"
            if m >> i & 1 and k.GetDriveTypeW(d) in (2, 3, 4, 6):
                b = ctypes.create_unicode_buffer(261)
                if k.GetVolumeInformationW(d, b, 261, None, None, None, None, 0):
                    try:
                        r.append(Disque(d, b.value or "Disque", *espace(d)))
                    except OSError:
                        pass
    finally:
        k.SetErrorMode(ancien)
    return r


def taille(n):
    for u in ("octets", "Ko", "Mo", "Go"):
        if abs(n) < 1024 or u == "Go":
            return (f"{n:.0f} {u}" if u in ("octets", "Ko", "Mo") else f"{n:.1f} {u}").replace(".", ",")
        n /= 1024


def reserve(total):
    """Place toujours laissée libre : un disque plein fonctionne mal."""
    return min(5 * GO, total // 50)


def repartir(lots, libres, strategie="espace"):
    """Choisit un volume pour chaque lot éparpillé.

    lots : {lot: {volume: octets déjà présents}} ; libres : {volume: octets utilisables}.
    strategie : « espace » (le disque qui a le plus de place), « copies » (celui qui a déjà
    presque tout), ou l'identifiant d'un volume imposé.
    -> ({lot: volume ou None}, {volume: octets restants})
    """
    reste, r = dict(libres), {}
    besoin = lambda l, v: sum(o for w, o in lots[l].items() if w != v)
    # Les plus petits d'abord : quand la place manque, on réunit le plus de séries possible.
    for l in sorted(lots, key=lambda l: (sum(lots[l].values()), str(l))):
        possibles = [v for v in reste if besoin(l, v) <= reste[v] and (strategie in ("espace", "copies") or v == strategie)]
        if not possibles:
            r[l] = None
            continue
        v = max(possibles, key=(lambda v: (-besoin(l, v), reste[v])) if strategie == "copies" else (lambda v: (reste[v], -besoin(l, v))))
        r[l] = v
        reste[v] -= besoin(l, v)
    return r, reste


def conseils(lots, choix, libres, reste, noms_lots, noms_volumes, doublons=None):
    """Quand la place manque : combien, où, et quoi faire. -> phrases à montrer."""
    rates = [l for l, v in choix.items() if v is None]
    if not rates:
        return []
    besoin = lambda l, v: sum(o for w, o in lots[l].items() if w != v)
    total = sum(sum(lots[l].values()) for l in rates)
    manque = {v: sum(besoin(l, v) for l in rates) - max(0, reste[v]) for v in reste}
    v = min(manque, key=manque.get)
    r = [f"Aucun disque n'a assez de place pour réunir {len(rates)} ensemble{'s' if len(rates) > 1 else ''} : "
         + ", ".join(noms_lots(l) for l in rates[:4]) + ("…" if len(rates) > 4 else "") + ". En attendant, chaque partie est rangée sur son disque.",
         f"Le plus simple : libérez {taille(max(manque[v], 1))} sur {noms_volumes[v]}, puis relancez l'analyse.",
         f"Ou ajoutez un disque avec au moins {taille(int(total * 1.02) + 5 * GO)} libres : tout y sera réuni."]
    if doublons:
        d = {w: o for w, o in doublons.items() if o > 0}
        if d:
            r.append("Les doublons occupent " + ", ".join(f"{taille(o)} sur {noms_volumes[w]}" for w, o in sorted(d.items(), key=lambda x: -x[1]))
                     + " : les traiter d'abord peut suffire.")
    petit = min(rates, key=lambda l: min(besoin(l, w) - reste[w] for w in reste))
    w = min(reste, key=lambda w: besoin(petit, w) - reste[w])
    if len(rates) > 1:
        r.append(f"Pour avancer petit à petit : {noms_lots(petit)} ne demande que {taille(max(besoin(petit, w) - reste[w], 1))} de plus sur {noms_volumes[w]}.")
    return r
