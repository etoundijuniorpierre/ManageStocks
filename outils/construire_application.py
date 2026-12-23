"""Fabrique le dossier « Trieur » prêt à l'emploi : Trieur.exe + moteur. Aucun téléchargement.

python outils/construire_application.py [dossier de sortie]     (par défaut : livrable)
Prend ce qu'il faut dans le Python installé ici (3.13) : le résultat n'a plus besoin de Python.
"""
import modulefinder
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
PY = Path(sys.base_prefix)
LIB = PY / "Lib"
DATE_LANCEUR = "1798048924"                                 # fixe : tant que lanceur.cpp ne change pas, Trieur.exe reste le même fichier
# jamais utilisés par Trieur, et lourds
SANS = ["tkinter", "ssl", "_ssl", "_hashlib", "http", "email", "urllib.request", "asyncio", "multiprocessing", "unittest", "pydoc", "doctest", "pdb", "_pyrepl", "curses", "readline", "test", "distutils", "setuptools",
        "concurrent", "socket", "_socket", "ftplib", "socketserver", "xml.sax", "_decimal", "decimal", "_pydecimal", "fractions", "statistics", "numbers", "sqlite3.__main__", "sqlite3.dump"]
TOUJOURS = ["encodings", "encodings.utf_8", "encodings.cp1252", "encodings.latin_1", "encodings.ascii", "encodings.mbcs", "encodings.cp850", "encodings.cp437", "encodings.utf_16", "encodings.utf_16_le", "encodings.utf_8_sig", "encodings.aliases",
            "encodings.idna", "runpy", "codecs", "io", "abc", "site", "os", "ntpath", "stat", "importlib.resources", "sqlite3.dbapi2", "_strptime"]


def modules():
    f = modulefinder.ModuleFinder([str(ICI), str(LIB), str(PY / "DLLs")], excludes=SANS)
    for m in TOUJOURS:
        f.import_hook(m)
    for p in sorted((ICI / "trieur").glob("*.py")):
        f.import_hook("trieur." + p.stem if p.stem != "__init__" else "trieur")
    return {n: Path(m.__file__) for n, m in f.modules.items() if m.__file__ and not n.startswith("trieur")}


def fermee(dossier):
    """Windows refuse d'ouvrir en écriture un programme qui tourne."""
    for p in dossier.rglob("*"):
        if p.suffix in (".exe", ".dll", ".pyd"):
            try:
                open(p, "r+b").close()
            except OSError:
                sys.exit("Trieur est ouvert : fermez-le, puis recommencez. Rien n'a été modifié.")


def construire(sortie):
    finale, cible = sortie / "Trieur", sortie / "Trieur.nouveau"      # construite à côté : l'ancienne version reste entière jusqu'au bout
    if finale.exists():
        if not (finale / "moteur" / "python313.dll").exists():
            sys.exit(f"« {finale} » existe et n'est pas une ancienne version de Trieur : je n'y touche pas.")
        fermee(finale)
    if cible.exists():
        shutil.rmtree(cible)
    m = cible / "moteur"
    m.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        with zipfile.ZipFile(m / "python313.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n, p in sorted(modules().items()):
                if p.suffix == ".pyd":
                    shutil.copy2(p, m)
                elif p.suffix == ".py":
                    c = Path(t) / "x.pyc"
                    py_compile.compile(str(p), str(c), dfile=n, doraise=True, optimize=2)
                    z.write(c, p.relative_to(LIB).with_suffix(".pyc").as_posix())
        subprocess.run(["windres", "lanceur.rc", "-O", "coff", "-o", str(Path(t) / "lanceur.o")], cwd=ICI / "noyau", check=True)
        subprocess.run(["g++", "-std=c++20", "-O2", "-s", "-static", "-municode", "-mwindows", "-Wall", "-Wextra", "-o", str(cible / "Trieur.exe"), "lanceur.cpp", str(Path(t) / "lanceur.o")], cwd=ICI / "noyau", check=True, env={**os.environ, "SOURCE_DATE_EPOCH": DATE_LANCEUR})
    for n in ("python313.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(PY / n, m)
    for n in ("libffi-8.dll", "sqlite3.dll"):
        shutil.copy2(PY / "DLLs" / n, m)
    (m / "python313._pth").write_text("python313.zip\n.\n", encoding="ascii")
    (m / "trieur").mkdir()
    (m / "donnees").mkdir()
    for p in sorted((ICI / "trieur").glob("*.py")):
        shutil.copy2(p, m / "trieur")
        py_compile.compile(str(m / "trieur" / p.name), dfile="trieur/" + p.name, doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    shutil.copy2(ICI / "trieur" / "calcul.dll", m / "trieur")
    for n in ("lecteur.bin", "titres.xz", "arbitre.json", "page.html", "trieur.ico"):
        shutil.copy2(ICI / "donnees" / n, m / "donnees")
    shutil.copy2(ICI / "LICENCES.txt", cible)
    shutil.copy2(PY / "LICENSE.txt", m / "LICENCE-PYTHON.txt")
    if finale.exists():
        fermee(finale)
        shutil.rmtree(finale)
    cible.rename(finale)
    cible = finale
    archive = Path(shutil.make_archive(str(sortie / "Trieur"), "zip", sortie, "Trieur"))
    poids = sum(p.stat().st_size for p in cible.rglob("*") if p.is_file())
    print(f"{cible} : {poids / 1e6:.1f} Mo ; {archive.name} : {archive.stat().st_size / 1e6:.1f} Mo")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 13):
        sys.exit("Python 3.13 est nécessaire pour fabriquer l'application.")
    construire(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ICI / "livrable")
