"""Ce que les dossiers et les fichiers voisins disent d'un fichier.

Le réseau lit un nom à la fois. Ici on regarde autour : dossier de saison, dossier au
nom de la série, catégories déjà en place, structures à ne pas démonter (DVD, logiciel).
"""
import collections
import re

from . import natif, saisons
from .saisons import nombre

SAISON = re.compile(r"^(?:season|saison|staffel|temporada|stagione|seizoen|sezon|serie|série|series|livre|book|volume|s)[\s._-]*(\d{1,2}|[ivx]+)\b(?!\s*\d)(.*)$", re.I)
QUELLE = "de quelle saison est ce fichier ?"
SAISON_LETTRES = re.compile(r"^(?:season|saison)[\s._-]*(" + "|".join(saisons.CARDINAUX) + r")\b", re.I)
PLUSIEURS = re.compile(r"\d\s*(?:-|–|à|a|et|and|&|\+|,|to)\s*(?:s|season|saison)?\s*\d{1,2}\b(?!\s*[ée]p)", re.I)     # « Saisons 1 à 3 » : ne dit pas laquelle
SPECIAUX = {"specials", "special", "speciaux", "spécial", "spéciaux", "ova", "ovas", "oav", "oad", "season 0", "season 00", "saison 0", "saison 00"}
FILMS = {"film", "films", "movie", "movies", "cinema", "cinéma", "peliculas", "filme", "filmes", "longs metrages", "films vf", "films vostfr"}
SERIES = {"serie", "série", "series", "séries", "tv", "tv shows", "tv series", "shows", "series tv", "séries tv", "anime", "animes", "animé", "animés", "mangas", "manga",
          "drama", "dramas", "kdrama", "kdramas", "k-drama", "k-dramas", "dessins animes", "dessins animés", "dessin anime", "cartoons", "cartoon", "documentaires", "documentaire",
          "documentaries", "emissions", "émissions", "webseries", "asian drama"}
VAGUES = {"video", "vidéo", "videos", "vidéos", "downloads", "download", "telechargements", "téléchargements", "nouveau dossier", "new folder", "vu", "vus", "a voir", "à voir", "a trier",
          "à trier", "divers", "temp", "tmp", "torrents", "torrent", "media", "medias", "médias", "documents", "desktop", "bureau", "data", "disque", "backup", "sauvegarde", "autres", "misc",
          "vf", "vostfr", "multi", "1080p", "720p", "dossier", "folder", "stream", "output", "fini", "finis", "en cours", "episodes", "épisodes", "subs", "subtitles", "sous-titres", "sous titres"}
DISQUES = {"video_ts", "audio_ts", "bdmv", "hvdvd_ts", "certificate"}
SYSTEME = {"$recycle.bin", "system volume information", "windows", "program files", "program files (x86)", "programdata", "appdata", "node_modules", ".git", ".venv", "venv", "__pycache__",
           "site-packages", "recovery", "$windows.~bt", "windowsapps"}
REGLAGES = re.compile(r"\.(?!hack)[a-z0-9][\w-]*$")                # « .ssh », « .vscode » ; pas « .hack », qui est une série
MARQUES_LOGICIEL = (".dll", ".pak", ".asar", ".unity3d", ".assets", ".sln", ".vcxproj", ".csproj", ".so", ".dylib", ".jar", ".uasset", ".prproj", ".aep")
NOMS_PROJET = {"metadata.db", "metadata.opf", "package.json", "pyproject.toml", "setup.py", "requirements.txt", "cmakelists.txt", "makefile", "cargo.toml", "go.mod", "pom.xml", ".gitignore", "unins000.exe", "docker-compose.yml"}
EXTRAIT = re.compile(r"(?:^|[\s._\-\[(])(?:sample|échantillon|trailers?|teasers?|bande[\s._-]?annonce|featurettes?|behind[\s._-]the[\s._-]scenes|making[\s._-]of|deleted[\s._-]scenes?|NCOP|NCED|creditless|clean[\s._-](?:op|ed))\d*[a-z]?(?:[\s._\-\])]|$)", re.I)
DOSSIER_EXTRAIT = {"sample", "samples", "trailer", "trailers", "extras", "featurettes", "bonus", "behind the scenes", "deleted scenes", "bandes-annonces", "bande-annonce"}
_DATE = r"(?:19|20)\d\d[-_. ]?(?:0[1-9]|1[0-2])[-_. ]?(?:0[1-9]|[12]\d|3[01])"
PERSONNEL = re.compile(rf"""^(?:
      (?:IMG|VID|MVI|MOV|DSC[NF]?|CIMG|PXL|DJI|REC|CAM|GMT|P\d{{3}}|WP|SAM|HPIM|100_|InShot|RPReplay|Snapchat|received|FB_VID|lv_\d|zoom)[-_ ]?\w*[\d_\-. ]{{2,}}\w*(?:\(\d+\))?
    | G[HXP]\d{{6}} | GOPR\d+ | GP\d{{6}}
    | {_DATE}(?:[-_. ]+(?:at|à)?[-_. ]*\d{{2}}[-_.: h]?\d{{2}}[-_.: m]?\d{{0,2}}\d*)?(?:\(\d+\))?
    | (?:WhatsApp|Screen[\s_-]?(?:record\w*|cast|shot)|Enregistrement|Capture|Bandicam|OBS|Replay|Webcam|Video[\s_]call|Vidéo[\s_]de|Desktop)\b.*\d{{2}}.*
    )$""", re.I | re.X)


def norme(d):
    return re.sub(r"(?<=\S) multi$", "", re.sub(r"\s+", " ", d.replace("_", " ")).strip().lower())      # « Spéciaux MULTi »


def _presque(a, b):
    """Une seule faute de frappe : lettre oubliée, ajoutée, changée, ou deux lettres inversées."""
    if len(a) == len(b):
        x = [i for i in range(len(a)) if a[i] != b[i]]
        return len(x) <= 1 or len(x) == 2 and x[1] == x[0] + 1 and a[x[0]] == b[x[1]] and a[x[1]] == b[x[0]]
    a, b = sorted((a, b), key=len)
    return len(b) - len(a) == 1 and any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def saison_dossier(d, sous_serie=False):
    """« Saison 2 », « 2nd season », « Book II - Earth » -> 2. « Spéciaux » -> 0. Sinon None.

    sous_serie : le dossier est dans celui d'une série ; « 2 » ou « Saion 2 » y suffisent."""
    n = norme(d)
    if n in SPECIAUX:
        return 0
    if PLUSIEURS.search(n):
        return None
    m = SAISON.match(d.strip()) or SAISON_LETTRES.match(n)
    if m:
        return nombre(m[1])
    m = saisons.SAISON.match(n)
    if m:
        return next((nombre(v) for v in m.groupdict().values() if v), None)
    if sous_serie:
        m = re.match(r"^([^\W\d_]+)[\s._-]*(\d{1,2})\b", n)
        if m and any(_presque(m[1], x) for x in ("saison", "season", "saisons", "seasons")):
            return int(m[2])
        if re.fullmatch(r"\d{1,2}", n) and 0 < int(n) <= 40:
            return int(n)
    return None


def categorie(d):
    """« Films » -> film, « Séries TV » -> serie, « Téléchargements » -> vague, sinon None."""
    n = norme(d)
    return "film" if n in FILMS else "serie" if n in SERIES else "vague" if n in VAGUES else None


def chaine(dossier, racine):
    """Dossiers du plus proche au plus lointain, avec le nom de la racine à la fin."""
    ds = [x for x in dossier.split("\\") if x][::-1]
    r = re.split(r"[\\/]", str(racine).rstrip("\\/"))[-1]
    return ds + ([r] if r and not r.endswith(":") else [])


def ensembles(noms_par_dossier):
    """Dossiers à laisser entiers : {dossier: raison}. La racine n'en fait jamais partie."""
    r = {}
    for d, noms in noms_par_dossier.items():
        parts = d.split("\\")
        for i, x in enumerate(parts):
            n = x.lower()
            if n in DISQUES:
                r["\\".join(parts[: i + 1])] = "Structure de DVD ou de Blu-ray : à garder entière."
            elif n.endswith(("_files", "_fichiers")):
                r["\\".join(parts[: i + 1])] = "Images d'une page web enregistrée."
            elif n in ("_originaux transférés", "_doublons"):
                r["\\".join(parts[: i + 1])] = "Mis de côté par un tri précédent."
            elif n in SYSTEME or REGLAGES.match(n):
                r["\\".join(parts[: i + 1])] = "Dossier du système ou d'un programme."
        if d and any(n in NOMS_PROJET or n.endswith(MARQUES_LOGICIEL) for n in noms):
            r[d] = "Dossier d'un logiciel, d'un jeu ou d'un projet : à garder entier."
    return r


def dans(dossier, ens):
    """Raison pour laquelle ce dossier ne doit pas être démonté, ou None."""
    while dossier:
        if dossier in ens:
            return ens[dossier]
        dossier = dossier.rpartition("\\")[0]
    return None


def est_extrait(nom, dossier):
    d = dossier.rpartition("\\")[2]
    return norme(d) in DOSSIER_EXTRAIT or bool(EXTRAIT.search(nom))


def est_personnel(nom):
    return bool(PERSONNEL.match(nom.strip()))


def completer(els, fiches_d, racine):
    """Corrige chaque fiche avec ses dossiers et ses voisins."""
    lus = [e for e in els if e.fiche is not None]
    cles = dict(zip([f"d{d}" for d in fiches_d] , natif.cles([f.titre or " " for f in fiches_d.values()])))
    cle_f = natif.cles([e.fiche.titre or " " for e in lus])
    textes = collections.defaultdict(collections.Counter)       # ce qui suit le numéro, par dossier
    videos = collections.Counter(e.dossier for e in lus if e.role == "video")
    connu = lambda d: categorie(d) is None and not d.isdigit() and fiches_d.get(d) is not None and bool(fiches_d[d].titre) and fiches_d[d].confiance >= 0.5
    sous = {}                                                   # dossier d'une série -> {saison: épisodes de ses sous-dossiers}
    for e in lus:
        haut, _, d = e.dossier.rpartition("\\")
        s = saison_dossier(d, True) if d and e.role == "video" and connu(chaine(haut, racine)[0] if chaine(haut, racine) else "") else None
        if s:
            sous.setdefault(haut, collections.defaultdict(set))[s].add(e.fiche.episode)
    for e in lus:
        f = e.fiche
        if f.numero_devant:
            textes[e.dossier][(f.titre or f.titre_ep).lower()] += 1
    for e, k in zip(lus, cle_f):
        f = e.fiche
        ch = chaine(e.dossier, racine)
        saison = titre = None
        cle = ""
        for i, d in enumerate(ch):
            s = saison_dossier(d, i + 1 < len(ch) and connu(ch[i + 1]))
            if s and d.isdigit() and i == 0 and videos[e.dossier] == 1 and f.episode in (None, str(s)):
                if f.episode is None:                    # un dossier numéroté par épisode : « Naruto\\12\\video.mkv »
                    f.episode = str(s)
                continue
            if s is not None:
                saison = s if saison is None else saison
            elif categorie(d) is None:
                g = fiches_d.get(d)
                if g is not None and g.titre and g.confiance >= 0.5 and i <= 2:
                    titre, cle = g, cles[f"d{d}"]
                    proche = i == 0
                break
        if saison is not None:
            f.indices += 1
        devant = f.numero_devant and (f.titre or f.titre_ep)
        if devant:
            t = textes[e.dossier]
            commun = t[(f.titre or f.titre_ep).lower()] > 1 and len(t) == 1
            if commun and f.titre and not (saison is not None and titre):
                devant = False                           # « 01 - Naruto », « 02 - Naruto »
            elif titre and k and (k == cle):
                devant = False
        faible = not f.titre or devant or (f.confiance < 0.5 and f.episode is None)
        if faible and titre:
            seul = proche and videos[e.dossier] == 1
            if f.titre and devant:
                f.titre_ep = f.titre
            f.titre, f.annee = titre.titre, f.annee or titre.annee
            if saison is None and f.saison is None:
                f.saison = titre.saison
            if titre.episode is not None and (f.episode is None or (seul and not f.sxe)):
                f.episode = titre.episode                # un dossier par épisode
            f.genre = f.genre or (titre.genre if proche else None)
            f.partie = f.partie or titre.partie
            f.confiance = min(titre.confiance, 0.95)
            f.indices += titre.indices + (titre.annee is not None)
        elif devant and saison is None:
            f.doutes.append("Le nom commence par un numéro et le dossier ne donne pas la série")
        elif titre and k and (k == cle or cle.startswith(k) and len(k) >= 5):
            f.annee = f.annee or titre.annee             # « Intouchables (2011)\\Intouchables.mkv »
            f.indices += titre.indices + 1
            if f.saison is None and saison is None:
                f.saison = titre.saison
            if f.episode is None and titre.episode is not None and proche and videos[e.dossier] == 1:
                f.episode = titre.episode
        if saison is not None and f.saison is None and not (saison == 0 and f.genre):
            f.saison = saison
        # Fichiers restés à côté des dossiers de saison : la première, sauf si elle a déjà son dossier et qu'une autre manque
        if e.dossier in sous and saison is None and f.saison is None and f.episode is not None and not f.genre:
            f.indices += 1
            la = sous[e.dossier]
            manque = next((x for x in range(1, max(la)) if x not in la), None)
            if manque and manque > 1 and f.episode in la[1]:
                f.doutes.append(f"La saison 1 a déjà son dossier et la saison {manque} manque : {QUELLE}")
        # « 203 » dans un dossier « Saison 2 » : épisode 3
        s = saison if saison is not None else titre.saison if titre else None
        if s and f.saison == s and not f.sxe and f.episode and f.episode.isdigit() and len(f.episode) == 3 and int(f.episode) // 100 == s and int(f.episode) % 100:
            f.episode = str(int(f.episode) % 100)
