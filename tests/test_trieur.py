"""Tests automatiques, sur des arborescences factices créées dans le dossier temporaire.

    python -X utf8 -m unittest discover -s tests
"""
import json
import ctypes as C
import time
import zlib
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]
_TMP = tempfile.mkdtemp(prefix="trieur-tests-")
os.environ["TRIEUR_VIDEO_DONNEES"] = str(Path(_TMP) / "reglages")

import lire_conventions
import mesurer
try:
    import verite                                       # liste personnelle, non publiée
except ImportError:
    verite = None
from trieur import analyse, disques, en_ligne, execution, fenetre, genres, installation, lecture, lieux, modeles, natif, nommage, pistes, pont, regles, session, titres
from trieur.memoire import Memoire, REGLAGES

MKV = b"\x1a\x45\xdf\xa3"
PROTEGE = disques.protege                                # les dossiers d'essai sont dans AppData, normalement protégé
disques.protege = lambda p: None if str(p).lower().startswith(_TMP.lower()) else PROTEGE(p)
BASE = titres.BaseTitres()


def ebml(i, *c):
    c = b"".join(c)
    return i.to_bytes((i.bit_length() + 7) // 8, "big") + (len(c) | 1 << 56).to_bytes(8, "big") + c


def mkv(*voix, poids=0, sous_titres=("fr",), code=0x22B59C, loin=False):
    """Début d'un vrai MKV. voix : langues des pistes audio, None pour une piste sans langue, « x!Nom » pour une piste nommée."""
    piste = lambda t, l: ebml(0xAE, ebml(0x83, bytes([t])), ebml(code, l.split("!")[0].encode()) if l else b"", ebml(0x536E, l.split("!")[1].encode()) if l and "!" in l else b"")
    p = ebml(0x1654AE6B, piste(1, "und"), *[piste(2, l) for l in voix], *[piste(17, l) for l in sous_titres])
    images = ebml(0x1F43B675, b"\xaa" * (100 + poids))
    if loin:
        renvoi = lambda n: ebml(0x114D9B74, ebml(0x4DBB, ebml(0x53AB, b"\x16\x54\xae\x6b"), ebml(0x53AC, n.to_bytes(4, "big"))))
        p = renvoi(len(renvoi(0)) + len(images)) + images + p
    else:
        p += images
    return ebml(0x1A45DFA3, b"\x42\x82\x84webm") + ebml(0x18538067, p)


def mp4(*voix, fin=True):
    b = lambda n, *c: (8 + sum(map(len, c))).to_bytes(4, "big") + n + b"".join(c)
    code = lambda l: sum((ord(x) - 96) << s for x, s in zip(l, (10, 5, 0))).to_bytes(2, "big")
    piste = lambda t, l: b(b"trak", b(b"tkhd", b"\0" * 84), b(b"mdia", b(b"mdhd", b"\0" * 20 + code(l) + b"\0\0"), b(b"hdlr", b"\0" * 8 + t + b"\0" * 13)))
    moov, mdat = b(b"moov", b(b"mvhd", b"\0" * 100), piste(b"vide", "und"), *[piste(b"soun", l) for l in voix]), b(b"mdat", b"\xaa" * 5000)
    return b(b"ftyp", b"isom\0\0\0\0") + (mdat + moov if fin else moov + mdat)


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


class Disque(unittest.TestCase):
    """Fournit un disque factice et la comparaison avant / après."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=_TMP))

    def creer(self, *noms, contenu=None):
        for n in noms:
            p = self.d / n
            os.makedirs(execution.reel(p.parent), exist_ok=True)
            with open(execution.reel(p), "wb") as f:
                f.write(contenu if contenu is not None else MKV + n.encode("utf-8"))

    def photo(self):
        """{chemin: contenu} et dossiers, pour prouver que rien n'est perdu."""
        f, ds, r = {}, set(), execution.reel(self.d)
        for dp, dn, fn in os.walk(r):
            for x in dn:
                ds.add(os.path.relpath(os.path.join(dp, x), r))
            for x in fn:
                p = os.path.join(dp, x)
                with open(p, "rb") as g:
                    f[os.path.relpath(p, r)] = (g.read(), os.stat(p).st_mtime_ns)
        return f, ds

    def analyser(self, **k):
        return analyse.analyser(self.d, BASE, **k)

    def trier(self, a=None):
        x = execution.Execution.creer(self.d, analyse.operations(a or self.analyser()))
        x.appliquer()
        return x

    def p(self, rel):
        return str(self.d / rel)

    def dest(self, a):
        return {e.chemin: e.dest for e in a.elements}

    def etat(self, a):
        return {e.chemin: e.etat for e in a.elements}


class Lecture(unittest.TestCase):
    @unittest.skipUnless((ICI / "donnees" / "noms_reels.txt").exists(), "liste personnelle, non publiée")
    def test_noms_reels(self):
        """Saison et épisode des vraies vidéos du disque."""
        v = [Path(x).stem if x.lower().endswith(verite.VIDEO) else x for x in (l.rsplit("\\", 1)[-1] for l in verite.videos())]
        faux = []
        for n, f in zip(v, lecture.lire(v)):
            x = verite.attendu(n)
            if f.episode != x["episode"] or (f.saison or 1) != (x["saison"] or 1):
                faux.append(n)
        self.assertEqual(faux, [])
        self.assertGreater(len(v), 1700)

    def test_autres_conventions(self):
        self.assertEqual(lire_conventions.erreurs(), [])

    def test_filing_for_love(self):
        a, b = lecture.lire(["Watch Filing for Love Episode 12 Finale English Sub - KissAsian", "Filing.for.Love.2026.E09"])
        self.assertEqual((a.titre, a.episode), ("Filing for Love", "12"))
        self.assertEqual((b.titre, b.episode, b.annee), ("Filing for Love", "9", 2026))

    def test_noms_etranges(self):
        for n in ("", " ", "....", "[]", "1", "2026", "S01E01", "é" * 300, "\u202e abc", "a\tb\nc", "😀 - 03", "\ud800x - 01"):
            lecture.lire([n])


class Regroupement(Disque):
    def oeuvres(self, *noms):
        self.creer(*noms)
        a = self.analyser()
        return a, {e.chemin: e.oeuvre for e in a.elements}

    def separes(self, x, y):
        a, o = self.oeuvres(x, y)
        self.assertNotEqual(o[x], o[y])
        self.assertNotEqual(a.noms[o[x]], a.noms[o[y]])

    def reunis(self, *noms):
        a, o = self.oeuvres(*noms)
        self.assertEqual(len(set(o.values())), 1, [(n, a.noms[i]) for n, i in o.items()])

    def test_filing_for_love(self):
        """Cas imposé : fichiers et dossiers, avec et sans extension."""
        A, B = "Watch Filing for Love Episode 12 Finale English Sub - KissAsian", "Filing.for.Love.2026.E09"
        for cas in ([A + ".mp4", B + ".mkv"], [A, B], [A + "\\video.mkv", B + "\\" + B + ".mkv"], [A + "\\" + A, B + "\\1.mkv"]):
            with self.subTest(cas=cas):
                self.setUp()
                self.creer(*cas)
                a = self.analyser()
                self.assertEqual(set(self.etat(a).values()), {analyse.SUR}, [(e.chemin, e.raison) for e in a.elements])
                d = self.dest(a)
                self.assertRegex(d[cas[0]], r"^Filing for Love( \(2026\))?\\Saison 01\\Filing for Love( \(2026\))? - S01E12\.(mkv|mp4)$")
                self.assertRegex(d[cas[1]], r"S01E09\.mkv$")
                self.assertEqual(d[cas[0]].split("\\")[0], d[cas[1]].split("\\")[0])

    def test_langues(self):
        self.reunis("[SubsPlease] Boku no Hero Academia - 01 (1080p).mkv", "My.Hero.Academia.S01E02.1080p.WEB-DL.mkv")
        self.setUp()
        self.reunis("Shingeki no Kyojin - 01.mkv", "Attack on Titan S01E02.mkv", "L'Attaque des Titans S01E03 VOSTFR.mkv")

    def test_faux_positifs(self):
        for x, y in (("Naruto - 01.mkv", "Naruto Shippuden - 01.mkv"),
                     ("Bungou Stray Dogs - 01.mkv", "Bungou Stray Dogs Wan! - 01.mkv"),
                     ("Dragon Ball - 01.mkv", "Dragon Ball Z - 01.mkv"),
                     ("Fullmetal Alchemist - 01.mkv", "Fullmetal Alchemist Brotherhood - 01.mkv"),
                     ("Fruits Basket (2001) - 01.mkv", "Fruits Basket (2019) - 01.mkv"),
                     ("Hunter x Hunter (1999) - 01.mkv", "Hunter x Hunter (2011) - 01.mkv"),
                     ("One Piece - 0900.mkv", "ONE.PIECE.2023.S01E01.1080p.mkv"),
                     ("The Boys S01E01.mkv", "The Boyz S01E01.mkv")):
            with self.subTest(x=x, y=y):
                self.setUp()
                self.separes(x, y)

    @unittest.skipUnless((ICI / "donnees" / "noms_reels.txt").exists(), "liste personnelle, non publiée")
    def test_disque_reel(self):
        _, r, erreurs, _, separees = mesurer.mesurer(BASE)
        self.assertGreaterEqual(r["sur_juste"] / r["sur"], 0.995, erreurs)
        self.assertLessEqual(len(separees), 4, separees)


class Plan(Disque):
    def test_noms_windows(self):
        v = nommage.valide
        self.assertEqual(v("Re:Zero: a/b?"), "Re-Zero - a-b")
        self.assertEqual(v("CON"), "_CON")
        self.assertEqual(v("fin..."), "fin")
        self.assertEqual(v("???"), "Sans titre")
        self.assertLessEqual(len(v("mot " * 100)), nommage.LONGUEUR)

    def test_accompagnants(self):
        self.creer("Mushishi - 03.mkv", "Mushishi - 03.fr.srt", "Mushishi - 03.nfo", "livre.epub", "app.py", "archive.rar")
        a = self.analyser()
        d, e = self.dest(a), self.etat(a)
        self.assertEqual(d["Mushishi - 03.fr.srt"], "Mushishi\\Saison 01\\Mushishi - S01E03.srt")     # exactement le nom de la vidéo
        self.assertEqual(d["Mushishi - 03.nfo"], "Mushishi\\Saison 01\\Mushishi - S01E03.nfo")
        for x in ("livre.epub", "app.py", "archive.rar"):
            self.assertEqual((d[x], e[x]), ("", analyse.IGNORE))

    def test_sous_titres(self):
        """Plusieurs langues, autre convention de nom, autre dossier : toujours le nom de l'épisode."""
        self.creer("Mushishi - 03.mkv", "Mushishi - 03.fr.srt", "Mushishi - 03.en.srt", "Mushishi - 03.fr.forced.srt",
                   "[X] Mushishi - 04 [1080p].mkv", "subs\\Mushishi S01E04 VOSTFR.ass",
                   "Mushishi S01E05.mkv", "Mushishi S01E05_track3_[eng].srt", "Mushishi S01E05_track4_[eng].srt")
        d = self.dest(self.analyser())
        p = "Mushishi\\Saison 01\\Mushishi - S01E0"
        self.assertEqual([d[x] for x in ("Mushishi - 03.fr.srt", "Mushishi - 03.en.srt", "Mushishi - 03.fr.forced.srt", "subs\\Mushishi S01E04 VOSTFR.ass",
                                         "Mushishi S01E05_track3_[eng].srt", "Mushishi S01E05_track4_[eng].srt")],
                         [p + x for x in ("3.fr.srt", "3.en.srt", "3.fr.forced.srt", "4.ass", "5.eng.srt", "5.eng.2.srt")])
        self.trier()
        self.assertEqual(analyse.operations(self.analyser()), [])

    def test_doublons(self):
        n = ["[AAA] Mushishi - 03 [720p].mkv", "[BBB] Mushishi - 03 [1080p].mkv"]
        self.creer(*n)
        a = self.analyser()
        self.assertEqual(set(self.etat(a).values()), {analyse.DOUBLON})
        self.assertEqual(analyse.operations(a), [])      # rien ne bouge sans choix
        a = self.analyser(versions={self.p(n[0]): "etiquette", self.p(n[1]): "principal"})
        self.assertEqual(self.dest(a), {n[0]: "Mushishi\\Saison 01\\Mushishi - S01E03 [AAA 720p].mkv", n[1]: "Mushishi\\Saison 01\\Mushishi - S01E03.mkv"})
        a = self.analyser(versions={self.p(n[0]): "laisser", self.p(n[1]): "principal"})
        self.assertEqual([o[0] for o in analyse.operations(a)], [self.p(n[1])])

    def test_copie_identique(self):
        self.creer("Mushishi - 03.mkv", "Mushishi - 03_1.mkv", contenu=MKV + b"x" * 5000)
        self.assertTrue(all("identique" in e.raison for e in self.analyser().elements))

    def test_place_occupee(self):
        """Un dossier déjà rangé contient cet épisode sous une autre extension ou le même nom."""
        self.creer("Mushishi\\Saison 01\\Mushishi - S01E03.mkv", "[X] Mushishi - 03.mkv")
        a = self.analyser()
        self.assertEqual(analyse.operations(a), [])

    @unittest.skipUnless((ICI / "donnees" / "noms_reels.txt").exists(), "liste personnelle, non publiée")
    def test_deja_range(self):
        """Trier deux fois ne change plus rien, dans les vrais noms du disque."""
        noms = [l for l in (ICI / "donnees" / "noms_reels.txt").read_text(encoding="utf-8").splitlines() if l]
        a = analyse.analyser("X:\\", BASE, liste=mesurer.liste_factice(noms), regarder=False)
        a = analyse.analyser("X:\\", BASE, liste=mesurer.liste_factice(noms), regarder=False, versions={a.elements[i].cle: "etiquette" for ids in a.groupes.values() for i in ids})
        rangs = [e.dest for e in a.elements if e.etat == analyse.SUR and e.dest]
        self.assertGreater(len(rangs), 1690)
        b = analyse.analyser("X:\\", BASE, liste=mesurer.liste_factice(rangs), regarder=False)
        self.assertEqual([(e.chemin, e.dest, e.raison) for e in b.elements if e.etat not in (analyse.EN_PLACE, analyse.VERIFIER)], [])

    def test_corrections_retenues(self):
        m = Memoire(self.d / "m.sqlite3")
        self.d = self.d / "v"
        self.creer("Zorglub Machin - 01.mkv", "Truc Bidule - 02.mkv")
        a = self.analyser(memoire=m)
        self.assertEqual(len(set(self.dest(a)[x].split("\\")[0] for x in self.dest(a))), 2)
        m.corriger_titre(analyse.cle_titre("Truc Bidule", None), "nom", "Zorglub Machin")
        m.corriger_titre(analyse.cle_titre("Zorglub Machin", None), "nom", "Zorglub Machin")
        m.corriger_fichier("Zorglub Machin - 01.mkv", os.path.getsize(self.d / "Zorglub Machin - 01.mkv"), 2, "7", None)
        d = self.dest(self.analyser(memoire=m))
        self.assertEqual(d["Truc Bidule - 02.mkv"], "Zorglub Machin\\Saison 01\\Zorglub Machin - S01E02.mkv")
        self.assertEqual(d["Zorglub Machin - 01.mkv"], "Zorglub Machin\\Saison 02\\Zorglub Machin - S02E07.mkv")
        m.db.close()


class Execution(Disque):
    NOMS = ["[X] Mushishi - 01.mkv", "sac\\Mushishi - 02.mkv", "sac\\Mushishi - 02.srt", "Bleach S01E05.mp4", "notes.txt", "sac2\\livre.epub", "sac2\\Naruto S01E06.mp4"]

    def test_tri_puis_annulation(self):
        self.creer(*self.NOMS)
        (self.d / "vide au départ").mkdir()
        avant = self.photo()
        x = self.trier()
        self.assertEqual(x.etat, "terminé")
        f, ds = self.photo()
        self.assertIn("Mushishi\\Saison 01\\Mushishi - S01E02.srt", f)
        self.assertIn("notes.txt", f)
        self.assertIn("sac2\\livre.epub", f)
        self.assertNotIn("sac", ds)                      # vidé par le tri
        self.assertIn("vide au départ", ds)              # pas vidé par nous
        self.assertEqual(sorted(v for v in f.values()), sorted(v for v in avant[0].values()))
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def test_reprise_a_chaque_instant(self):
        """Coupure brutale à chaque appel à rename, avant puis après : reprise ou annulation toujours justes."""
        vrai = os.rename

        class Coupure(BaseException):
            pass

        for apres in (False, True):
            for k in range(6):
                for suite in ("reprendre", "annuler"):
                    with self.subTest(apres=apres, k=k, suite=suite):
                        self.setUp()
                        self.creer(*self.NOMS)
                        avant = self.photo()
                        x = execution.Execution.creer(self.d, analyse.operations(self.analyser()))
                        n, total = [0], len(x.etapes)
                        if k >= total:
                            continue

                        def coupe(a, b):
                            n[0] += 1
                            if n[0] == k + 1:
                                if apres:
                                    vrai(a, b)
                                raise Coupure
                            vrai(a, b)
                        os.rename = coupe
                        try:
                            with self.assertRaises(Coupure):
                                x.appliquer()
                        finally:
                            os.rename = vrai
                        with open(x.rep / "journal.jsonl", "ab") as f:
                            f.write(b'{"g": "fa')               # ligne coupée
                        y = execution.Execution(x.rep)
                        self.assertEqual(y.etat, "en cours")
                        if suite == "reprendre":
                            self.assertEqual(y.appliquer(), "terminé")
                            self.assertEqual(sorted(self.photo()[0].values()), sorted(avant[0].values()))
                            y = execution.Execution(x.rep)
                        self.assertEqual(y.annuler(), "annulé")
                        self.assertEqual(self.photo(), avant)

    def ops(self, *couples):
        r = []
        for a, b in couples:
            t, d = execution._etat(execution.reel(self.d / a))
            r.append((str(self.d / a), str(self.d / b), t, d))
        return r

    def test_echange_et_chaine(self):
        self.creer("a.mkv", "b.mkv", "c.mkv", "1.mkv", "2.mkv")
        avant = self.photo()
        x = execution.Execution.creer(self.d, self.ops(("a.mkv", "b.mkv"), ("b.mkv", "c.mkv"), ("c.mkv", "a.mkv"), ("1.mkv", "2.mkv"), ("2.mkv", "3.mkv")))
        self.assertEqual(x.appliquer(), "terminé")
        f = self.photo()[0]
        self.assertEqual(f["b.mkv"], avant[0]["a.mkv"])
        self.assertEqual(f["a.mkv"], avant[0]["c.mkv"])
        self.assertEqual(f["3.mkv"], avant[0]["2.mkv"])
        x.annuler()
        self.assertEqual(self.photo(), avant)

    def test_jamais_ecraser(self):
        self.creer("a.mkv")
        x = execution.Execution.creer(self.d, self.ops(("a.mkv", "S\\b.mkv")))
        self.creer("S\\b.mkv")                          # arrivé après l'analyse
        avant = self.photo()
        self.assertEqual(x.appliquer(), "partiel")
        self.assertIn("occupée", x.erreurs[0])
        self.assertEqual(self.photo()[0], avant[0])
        with self.assertRaises(execution.ErreurPlan):
            execution.ordonner([("X:\\a", "X:\\c", 1, 1), ("X:\\b", "X:\\C", 1, 1)])

    def test_fichier_change_disparu_ouvert(self):
        self.creer("a.mkv", "b.mkv", "c.mkv", "d.mkv")
        x = execution.Execution.creer(self.d, self.ops(*[(n + ".mkv", "S\\" + n + ".mkv") for n in "abcd"]))
        self.creer("a.mkv", contenu=b"autre chose")
        os.remove(self.d / "b.mkv")
        with open(self.d / "c.mkv", "rb"):
            self.assertEqual(x.appliquer(), "partiel")
        self.assertEqual(set(x.erreurs), {0, 1, 2})
        self.assertTrue((self.d / "S" / "d.mkv").exists())
        y = execution.Execution(x.rep)                   # fichier refermé : la reprise le range
        y.appliquer()
        self.assertTrue((self.d / "S" / "c.mkv").exists())

    def test_dossier_protege_par_l_antivirus(self):
        """Tous les renommages sont refusés : raison claire, rien de changé, pas de dossier vide laissé ; puis ça marche une fois autorisé."""
        self.creer("Mushishi 01.mkv", "Mushishi 02.mkv")
        avant = self.photo()
        with mock.patch.object(os, "rename", side_effect=PermissionError(13, "Accès refusé", "x", 5)):
            x = self.trier()
        self.assertEqual((x.etat, set(x.erreurs.values())), ("partiel", {execution.REFUSE}))
        self.assertEqual(self.photo(), avant)
        y = execution.Execution(x.rep)
        self.assertEqual((y.appliquer(), y.erreurs), ("terminé", {}))
        self.assertEqual(len(self.photo()[0]), 2)
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def test_disque_debranche(self):
        self.creer("a.mkv")
        x = execution.Execution.creer(self.d, self.ops(("a.mkv", "S\\a.mkv")))
        os.rename(self.d, str(self.d) + "-parti")
        with self.assertRaises(execution.ErreurPlan):
            x.appliquer()

    def test_casse_et_chemins_longs(self):
        long = "x" * 120 + "\\" + "y" * 120 + "\\Mushishi - 04.mkv"
        self.creer("MUSHISHI\\saison 01\\Mushishi - S01E03.mkv", long)
        avant = self.photo()
        x = self.trier()
        self.assertEqual(x.etat, "terminé")
        self.assertEqual(set(self.photo()[0]), {"Mushishi\\Saison 01\\Mushishi - S01E03.mkv", "Mushishi\\Saison 01\\Mushishi - S01E04.mkv"})
        x.annuler()
        self.assertEqual(self.photo(), avant)

    def test_chemins_hors_du_dossier(self):
        for p in ("C:\\Windows\\x.mkv", str(self.d) + "\\..\\x.mkv", str(self.d) + "-autre\\x.mkv"):
            with self.assertRaises(execution.ErreurPlan):
                execution.Execution.creer(self.d, [(str(self.d / "a.mkv"), p, 1, 1)])


class PlusieursDisques(Disque):
    """Deux ou trois dossiers traités comme des disques différents, place libre simulée."""

    def setUp(self):
        Disque.setUp(self)
        self.r = [str(self.d / x) for x in ("E", "F", "G")]
        for x in self.r:
            os.mkdir(x)
        self.libre = {self.r[0]: 50 << 30, self.r[1]: 500 << 30, self.r[2]: 6 << 30}
        self.vrais = disques.volume, disques.espace
        disques.volume = lambda p: next((r for r in self.r if str(p).lower().startswith(r.lower())), str(p))
        disques.espace = lambda p: (self.libre[next(r for r in self.r if str(p).lower().startswith(r.lower()))], 1000 << 30)

    def tearDown(self):
        disques.volume, disques.espace = self.vrais

    def analyser(self, **k):
        return analyse.analyser(k.pop("racines", self.r), BASE, **k)

    EPARS = ["E\\Shingeki no Kyojin - 01.mkv", "F\\Attack on Titan S01E02.mkv", "G\\sac\\L'Attaque des Titans S01E03 VOSTFR.mkv", "G\\sac\\L'Attaque des Titans S01E03 VOSTFR.srt",
             "E\\Mushishi - 05.mkv"]

    def lancer(self, a):
        x = execution.Execution.creer(self.r, analyse.operations(a))
        x.appliquer()
        return x

    def test_reunir_sur_le_plus_grand(self):
        """Une série en trois langues sur trois disques finit entière sur celui qui a le plus de place."""
        self.creer(*self.EPARS)
        avant = self.photo()
        a = self.analyser()
        self.assertEqual(a.conseils, [])
        self.assertEqual(sum(a.a_copier.values()), sum(e.taille for e in a.elements if "01.mkv" in e.nom or "S01E03" in e.nom))
        x = self.lancer(a)
        self.assertEqual((x.etat, x.erreurs), ("terminé", {}))
        f = self.photo()[0]
        t = "F\\Shingeki no Kyojin\\Saison 01\\Shingeki no Kyojin - S01E0"
        for n, o in (("1.mkv", 0), ("2.mkv", 1), ("3.mkv", 2), ("3.srt", 3)):
            self.assertEqual(f[t + n], avant[0][self.EPARS[o]])
        self.assertIn("E\\Mushishi\\Saison 01\\Mushishi - S01E05.mkv", f)     # rien d'éparpillé : reste sur son disque
        self.assertTrue(any(execution.RETENUE in p for p in f))          # originaux gardés
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def test_dates_arrondies(self):
        """exFAT et FAT32 arrondissent les dates : annuler ne laisse rien en trop, et les originaux se libèrent."""
        vrai = os.utime
        for pas in (10**7, 2 * 10**9):
            for liberer in (False, True):
                with self.subTest(pas=pas, liberer=liberer), mock.patch.object(os, "utime", lambda p, ns: vrai(p, ns=(ns[0], ns[1] // pas * pas if "\\F\\" in str(p) else ns[1]))):
                    self.creer(*self.EPARS)
                    avant = self.photo()
                    x = self.lancer(self.analyser())
                    self.assertEqual((x.etat, x.erreurs), ("terminé", {}))
                    if liberer:
                        self.assertEqual(execution.Execution(x.rep).liberer(), {})
                        self.assertFalse(any(execution.RETENUE in p for p in self.photo()[0]))
                    self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
                    self.assertEqual(self.photo(), avant)

    def test_liberer_puis_annuler(self):
        self.creer(*self.EPARS)
        avant = self.photo()
        x = self.lancer(self.analyser())
        self.assertEqual(x.liberer(), {})
        self.assertFalse(any(execution.RETENUE in p for p in self.photo()[0]))
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def test_liberer_refuse_si_copie_modifiee(self):
        self.creer(*self.EPARS)
        x = self.lancer(self.analyser())
        n = next(i for i, e in enumerate(x.etapes) if "garde" in e)
        t, _ = execution._etat(x.etapes[n]["vers"])
        s = os.stat(x.etapes[n]["vers"])
        with open(x.etapes[n]["vers"], "wb") as f:
            f.write(b"z" * t)
        os.utime(x.etapes[n]["vers"], ns=(s.st_atime_ns, s.st_mtime_ns))     # même taille, même date, autre contenu
        self.assertEqual(set(x.liberer()), {n})
        self.assertTrue(os.path.exists(x.etapes[n]["garde"]))

    def test_aucun_disque_assez_grand(self):
        """Pas de place : rien n'est copié, et l'utilisateur sait quoi faire."""
        self.libre = {r: 1 << 30 for r in self.r}
        self.creer(*self.EPARS)
        a = self.analyser()
        self.assertEqual(sum(a.a_copier.values()), 0)
        self.assertTrue(all(o[0].split("\\")[len(str(self.d).split("\\"))] == o[1].split("\\")[len(str(self.d).split("\\"))] for o in analyse.operations(a)))
        c = " ".join(a.conseils)
        self.assertIn("Shingeki no Kyojin", c)
        self.assertRegex(c, r"libérez .+ sur")
        self.assertIn("ajoutez un disque", c)

    def test_repartition(self):
        G = disques.GO
        lots = {"a": {"E": 100 * G, "F": 10 * G}, "b": {"E": 5 * G, "F": 5 * G}}
        self.assertEqual(disques.repartir(lots, {"E": 50 * G, "F": 200 * G})[0], {"a": "F", "b": "F"})
        self.assertEqual(disques.repartir(lots, {"E": 50 * G, "F": 200 * G}, "copies")[0]["a"], "E")
        self.assertEqual(disques.repartir(lots, {"E": 6 * G, "F": 0})[0], {"a": None, "b": "E"})      # le petit passe, le gros attend
        self.assertEqual(disques.repartir(lots, {"E": 50 * G, "F": 200 * G}, "E")[0], {"a": "E", "b": "E"})

    def test_doublon_autre_langue_autre_disque(self):
        n = ["E\\Shingeki no Kyojin - 05 [1080p].mkv", "F\\Attack on Titan S01E05 720p.mkv"]
        self.creer(*n)
        a = self.analyser()
        self.assertEqual({e.etat for e in a.elements}, {analyse.DOUBLON})
        self.assertIn("2 disques", a.elements[0].raison)
        a = self.analyser(versions={self.p(n[0]): "principal", self.p(n[1]): "ecarter"})
        x = self.lancer(a)
        self.assertEqual(x.etat, "terminé")
        f = self.photo()[0]
        self.assertIn("E\\Shingeki no Kyojin\\Saison 01\\Shingeki no Kyojin - S01E05.mkv", f)
        self.assertTrue(any(p.startswith("F\\_Doublons\\") for p in f))      # mis de côté, pas supprimé

    def test_meme_contenu_autre_nom(self):
        c = b"%PDF-1.4 " + b"facture" * 100
        self.creer("E\\scan001.pdf", "F\\Facture EDF.pdf", "G\\copie de facture.pdf", contenu=c)
        self.creer("G\\autre.pdf", contenu=c[:-1] + b"X")                    # même taille, contenu différent
        a = self.analyser(reglages={"types": ["document"]})
        self.assertEqual(sorted(e.nom for e in a.elements if e.etat == analyse.DOUBLON), ["Facture EDF.pdf", "copie de facture.pdf", "scan001.pdf"])

    def test_coupure_pendant_un_transfert(self):
        """Coupure à chaque appel système important d'un transfert entre disques."""
        class Coupure(BaseException):
            pass
        for nom in ("rename", "utime", "fsync"):
            for k in range(1, 40):
                for suite in ("reprendre", "annuler"):
                    with self.subTest(nom=nom, k=k, suite=suite):
                        self.tearDown()
                        self.setUp()
                        self.creer(*self.EPARS[:3])
                        avant = self.photo()
                        x = execution.Execution.creer(self.r, analyse.operations(self.PLANS(avant)))
                        vrai, n = getattr(os, nom), [0]

                        def coupe(*a, **b):
                            n[0] += 1
                            if n[0] == k:
                                raise Coupure
                            return vrai(*a, **b)
                        setattr(os, nom, coupe)
                        try:
                            x.appliquer()
                            fini = True
                        except Coupure:
                            fini = False
                        finally:
                            setattr(os, nom, vrai)
                            x.fermer()
                        y = execution.Execution(x.rep)
                        if suite == "reprendre":
                            self.assertEqual(y.appliquer(), "terminé")
                            f = self.photo()[0]
                            self.assertEqual({v[0] for p, v in f.items() if execution.RETENUE not in p}, {v[0] for v in avant[0].values()})
                            self.assertFalse([p for p in f if p.endswith(execution.PARTIEL)])
                            y = execution.Execution(x.rep)
                        self.assertEqual(y.annuler(), "annulé")
                        self.assertEqual(self.photo(), avant)
                if fini:
                    break

    def PLANS(self, _):
        return self.analyser()


class AutresFichiers(Disque):
    def epub(self, nom, titre, auteur):
        p = self.d / nom
        os.makedirs(p.parent, exist_ok=True)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
            z.writestr("c.opf", f'<package xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>{titre}</dc:title><dc:creator>{auteur}</dc:creator></metadata></package>')

    def test_rien_sans_demande(self):
        self.creer("a.pdf", "b.zip", "c.jpg", "d.mp3", "e.xyz")
        self.assertEqual(analyse.operations(self.analyser()), [])

    def test_livres_bd_photos_archives(self):
        self.epub("truc123.epub", "Les Misérables", "Victor Hugo")
        self.creer("One Piece T12 [FR].cbz", "IMG_20210714_120000.jpg", "sauvegarde.part1.rar", "sauvegarde.part2.rar", "03 - Daft Punk - Aerodynamic.mp3")
        d = self.dest(self.analyser(reglages={"types": ["livre", "bd", "image", "archive", "musique"]}))
        self.assertEqual(d["truc123.epub"], "Livres\\Victor Hugo\\Les Misérables.epub")
        self.assertEqual(d["One Piece T12 [FR].cbz"], "BD\\One Piece\\One Piece - T12.cbz")
        self.assertEqual(d["IMG_20210714_120000.jpg"], "Images\\2021\\2021-07\\IMG_20210714_120000.jpg")
        self.assertEqual([d[f"sauvegarde.part{i}.rar"] for i in (1, 2)], [f"Archives\\sauvegarde.part{i}.rar" for i in (1, 2)])
        self.assertEqual(d["03 - Daft Punk - Aerodynamic.mp3"], "Musique\\Daft Punk\\03 - Aerodynamic.mp3")

    def test_noms_identiques_non_identiques(self):
        self.creer("a\\notes.txt", "b\\notes.txt")
        d = self.dest(self.analyser(reglages={"types": ["document"]}))
        self.assertEqual(sorted(d.values()), ["Documents\\notes (2).txt", "Documents\\notes.txt"])

    def test_projet_garde_entier(self):
        self.creer("site\\package.json", "site\\doc\\notes.txt", "jeu\\moteur.dll", "jeu\\intro.mp4", "DVD\\VIDEO_TS\\VTS_01_1.VOB")
        a = self.analyser(reglages={"types": list(genres.GENRES)})
        self.assertEqual(analyse.operations(a), [])

    def test_regles_par_mots(self):
        m = Memoire(self.d / "m.sqlite3")
        self.d = self.d / "v"
        m.enregistrer_regles([regles.Regle("Factures", "Papiers\\Factures\\{année}\\{nom}", ["document"], mots=["facture", "invoice"])])
        self.creer("FactureEDF_2023-05-01.pdf", "scan.txt", "roman.txt")
        (self.d / "scan.txt").write_text("INVOICE n° 12, total due", encoding="utf-8")
        d = self.dest(self.analyser(memoire=m))
        self.assertEqual(d["FactureEDF_2023-05-01.pdf"], "Papiers\\Factures\\2023\\FactureEDF_2023-05-01.pdf")
        self.assertRegex(d["scan.txt"], r"^Papiers\\Factures\\\d{4}\\scan\.txt$")
        self.assertEqual(d["roman.txt"], "")                              # documents non cochés : la règle seule agit
        m.db.close()

    def test_apprendre_par_exemples(self):
        """Trois exemples de recettes : une quatrième est reconnue, le reste non."""
        ex = ["Recette tarte aux pommes farine beurre sucre four", "Recette gâteau chocolat beurre sucre oeufs four", "Recette quiche lorraine farine oeufs crème four"]
        r = regles.Regle("Recettes", "Cuisine\\{nom}", ["document"], exemples=[regles.mots(x) for x in ex])
        m = Memoire(self.d / "m.sqlite3")
        m.enregistrer_regles([r])
        self.d = self.d / "v"
        textes = {"p1.txt": "crêpes : farine, oeufs, sucre, beurre, puis au four", "p2.txt": "compte rendu de la réunion du conseil syndical", "p3.txt": "liste des participants au tournoi de tennis",
                  "p4.txt": "mode d'emploi du lave-linge, garantie deux ans", "p5.txt": "lettre au propriétaire pour la fuite d'eau", "p6.txt": "planning des vacances et billets de train"}
        self.creer(*textes)
        for n, t in textes.items():
            (self.d / n).write_text(t, encoding="utf-8")
        d = self.dest(self.analyser(memoire=m))
        self.assertEqual({n for n in textes if d[n]}, {"p1.txt"})
        m.db.close()

    def test_modeles(self):
        r = lambda m, **v: modeles.remplir(m, v, nommage.valide)
        self.assertEqual(r("Films\\{titre} ({année})", titre="Dune"), "Films\\Dune")
        self.assertEqual(r("Films\\{titre} ({année})", titre="Dune", annee=2021), "Films\\Dune (2021)")
        self.assertEqual(r("{artiste}\\{album}\\{piste} - {titre}", artiste="A", titre="T"), "A\\T")
        self.assertEqual(r("BD\\{titre}\\{titre} - T{numéro}", titre="Akira"), "BD\\Akira\\Akira")
        self.assertEqual(r("{titre}", titre="..\\..\\x"), "x")              # une valeur ne crée jamais de dossier
        for mauvais in ("C:\\{nom}", "..\\{nom}", "Docs\\{inconnu}", "Docs\\", "Docs", "{nom", "a|{nom}"):
            with self.assertRaises(modeles.ErreurModele, msg=mauvais):
                modeles.verifier(mauvais, ("nom",))

    def test_fichiers_pieges(self):
        """Contenus abîmés ou hostiles : aucun plantage."""
        with zipfile.ZipFile(self.d / "bombe.epub", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/container.xml", b"<a>" + b" " * 5_000_000 + b"</a>")
        with zipfile.ZipFile(self.d / "entites.epub", "w") as z:
            z.writestr("META-INF/container.xml", '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')
        for n in ("vide.epub", "faux.docx", "faux.pdf", "faux.mp3", "faux.flac", "faux.jpg", "faux.zip"):
            self.creer(n, contenu={"faux.mp3": b"ID3\x04\0\0\x7f\x7f\x7f\x7fTIT2\xff\xff\xff\xff", "faux.flac": b"fLaC\x84\xff\xff\xff\xff\xff", "faux.pdf": b"%PDF-1.4 stream\n\xff\xffendstream"}.get(n, b""))
        a = self.analyser(reglages={"types": list(genres.GENRES)})
        self.assertEqual(len(a.elements), 9)

    def test_regle_sur_des_videos(self):
        """Une règle qui vise les vidéos passe avant le rangement en séries ; une règle générale non."""
        m = Memoire(self.d / "m.sqlite3")
        self.d = self.d / "v"
        m.enregistrer_regles([regles.Regle("Formation", "Formation\\{dossier}\\{nom}", ["video"], dossier="Cours"), regles.Regle("Tout", "Divers\\{nom}", mots=["mushishi"])])
        self.creer("Cours\\Python\\01 - Introduction.mp4", "Mushishi - 05.mkv", "mushishi.pdf")
        d = self.dest(self.analyser(memoire=m))
        self.assertEqual(d["Cours\\Python\\01 - Introduction.mp4"], "Formation\\Python\\01 - Introduction.mp4")
        self.assertEqual(d["Mushishi - 05.mkv"], "Mushishi\\Saison 01\\Mushishi - S01E05.mkv")
        self.assertEqual(d["mushishi.pdf"], "Divers\\mushishi.pdf")
        m.db.close()

    def test_noms_impossibles(self):
        """Noms tirés au hasard, y compris absurdes : pas de plantage, et toujours un chemin Windows valide."""
        r = random.Random(7)
        bouts = ["Naruto", "S01E05", " - ", "05", "[X]", "(2020)", ".", "..", "é", "東京", "🎬", "CON", "nul", "'", "&", "%", "{titre}", "[", ")", "1080p", "x" * 90, "\u202e", "\u200b", " ", "_", "-", "#", "E", "Saison 2", "tome 3", "½", "~", "+", "=", ";", "99999999999", "0", "S99E999", "\u0301"]
        noms = {"".join(r.choices(bouts, k=r.randint(1, 7))) + r.choice([".mkv", ".mp4", ".srt", ".pdf", ".cbz", "", ".zip", ".xyz"]) for _ in range(1500)}
        l = [("F", 1000 + i, 133_000_000_000_000_000, n) for i, n in enumerate(sorted(noms))]
        a = analyse.analyser(str(self.d), BASE, liste=l, regarder=False, reglages={"types": list(genres.GENRES)})
        for e in a.elements:
            for m in e.dest.split("\\") if e.dest else []:
                self.assertNotRegex(m, r'[<>:"/|?*\x00-\x1f]|[ .]$|^$', (e.chemin, e.dest))
                self.assertNotIn(m.split(".")[0].lower(), nommage.RESERVES, (e.chemin, e.dest))
            self.assertLess(len(e.dest), 240, (e.chemin, e.dest))
        execution.ordonner(analyse.operations(a))                         # jamais deux fichiers au même endroit


class UneSession(Disque):
    """Le parcours complet, comme dans la fenêtre."""

    def session(self):
        s = session.Session(Memoire(self.d.parent / (self.d.name + ".sqlite3")))
        s._base = BASE
        self.addCleanup(lambda: (s.mem.db.close(), os.remove(self.d.parent / (self.d.name + ".sqlite3"))))
        return s

    def test_parcours(self):
        n = ["[S] Honzuki no Gekokujou S4 - 21.mkv", "[S] Honzuki no Gekokujou S4 - 22.mkv", "Zorglub S01E01 1080p WEB-DL.mkv", "Zorglubb.S01E02.1080p.WEB-DL.mkv", "Mushishi - 05 [1080p].mkv", "Mushishi - 05 [720p].mkv", "Mushishi - 06.mkv"]
        self.creer(*n)
        avant = self.photo()
        s = self.session()
        s.analyser([str(self.d)])
        s.laisser([e for e in s.a.elements if "06" in e.nom])
        o = {e.nom: e.oeuvre for e in s.a.elements}
        if o[n[2]] != o[n[3]]:
            s.reunir(o[n[3]], o[n[2]])
        s.choisir_tout("etiquette")
        s.refaire()
        d = self.dest(s.a)
        self.assertEqual(d["Mushishi - 06.mkv"], "")
        self.assertEqual({d[n[2]], d[n[3]]}, {"Zorglub\\Saison 01\\Zorglub - S01E01.mkv", "Zorglub\\Saison 01\\Zorglub - S01E02.mkv"})
        self.assertEqual({d[n[4]], d[n[5]]}, {"Mushishi\\Saison 01\\Mushishi - S01E05.mkv", "Mushishi\\Saison 01\\Mushishi - S01E05 [720p].mkv"})
        x = s.preparer()
        self.assertEqual(s.appliquer(x), "terminé")
        self.assertEqual(s.mem.historique()[0][3:], ("terminé", 6))
        # deuxième passage : tout est reconnu, rien à refaire ni à redemander
        s.analyser([str(self.d)])
        r = s.resume()
        self.assertEqual((r["prets"], r["verifier"]), (1, 0), [(e.nom, e.etat, e.dest, e.raison) for e in s.a.elements])      # seul l'épisode 06 laissé reste à ranger
        x.annuler()
        self.assertEqual(self.photo(), avant)

    def test_export(self):
        self.creer("Mushishi - 05.mkv", "=cmd.mkv")
        s = self.session()
        a = s.analyser([str(self.d)])
        for x in (".csv", ".json"):
            p = str(self.d / ("plan" + x))
            session.exporter(a, p)
            with open(p, encoding="utf-8-sig") as f:
                self.assertIn("S01E05", f.read())

    def test_internet_seulement_le_titre(self):
        vus = []

        def faux(**p):
            vus.append(p)
            if p["action"] == "wbsearchentities":
                return {"search": [{"id": "Q1"}, {"id": "Q2"}]}
            return {"entities": {"Q1": {"labels": {"fr": {"value": "Le Parrain"}, "en": {"value": "The Godfather"}}, "descriptions": {"fr": {"value": "film de 1972"}}},
                                 "Q2": {"labels": {"fr": {"value": "Parrain"}}, "descriptions": {"fr": {"value": "personne qui tient un enfant au baptême"}}}}}
        r = en_ligne.chercher("The Godfather", faux)
        self.assertEqual([(x["fr"], x["en"]) for x in r], [("Le Parrain", "The Godfather")])
        self.assertEqual({p.get("search") for p in vus} - {None}, {"The Godfather"})


class Saisons(Disque):
    """Dossiers de saison absents, mal nommés ou mal remplis."""

    def verifier(self, cas):
        self.creer(*cas)
        a = self.analyser()
        self.assertEqual({e.chemin: (e.dest.rpartition("\\")[2].rpartition(".")[0], e.etat) for e in a.elements}, {k: (v, "sur") for k, v in cas.items()})

    def test_premiere_saison_hors_dossier(self):
        self.verifier({"Mushoku Tensei\\01.mkv": "Mushoku Tensei - S01E01", "Mushoku Tensei\\Mushoku Tensei 02.mkv": "Mushoku Tensei - S01E02", "Mushoku Tensei\\Saison 2\\01.mkv": "Mushoku Tensei - S02E01",
                       "Breaking Bad\\01.mkv": "Breaking Bad - S01E01", "Breaking Bad\\Season 2\\01.mkv": "Breaking Bad - S02E01"})

    def test_dossiers_mal_nommes(self):
        self.verifier({"Haikyuu\\1\\01.mkv": "Haikyuu!! - S01E01", "Haikyuu\\1\\02.mkv": "Haikyuu!! - S01E02", "Haikyuu\\2nd season\\01.mkv": "Haikyuu!! - S02E01", "Haikyuu\\troisieme saison\\01.mkv": "Haikyuu!! - S03E01",
                       "Haikyuu\\Haikyuu S4 vostfr\\01.mkv": "Haikyuu!! - S04E01", "Mushishi\\Saion 2\\03.mkv": "Mushishi - S02E03", "Mushishi\\Season One\\03.mkv": "Mushishi - S01E03"})

    def test_mauvais_dossier(self):
        self.verifier({"The Office\\Saison 1\\The.Office.S01E01.mkv": "The Office - S01E01", "The Office\\Saison 1\\The.Office.S02E05.mkv": "The Office - S02E05", "The Office\\Saisons 1 à 3\\The.Office.S03E01.mkv": "The Office - S03E01"})

    def test_un_dossier_par_episode(self):
        self.verifier({"Naruto\\01\\video.mkv": "Naruto - S01E01", "Naruto\\02\\video.mkv": "Naruto - S01E02", "Naruto\\03\\Naruto 03.mkv": "Naruto - S01E03"})

    def test_arcs_separes(self):
        self.creer("Kimetsu no Yaiba Yuukaku-hen - 01.mkv", "Demon Slayer Swordsmith Village Arc - 01.mkv", "Kimetsu no Yaiba - 01.mkv")
        self.assertEqual({e.etat for e in self.analyser().elements}, {"sur"})

    def test_sous_titres_de_leur_saison(self):
        self.verifier({"Mushishi\\Mushishi 01.mkv": "Mushishi - S01E01", "Mushishi\\Mushishi 01.srt": "Mushishi - S01E01", "Mushishi\\Saison 2\\Mushishi 01.mkv": "Mushishi - S02E01", "Mushishi\\Saison 2\\Mushishi 01.fr.srt": "Mushishi - S02E01",
                       "Mushishi\\Mushishi 1.ass": "Mushishi - S01E01", "Mushishi\\Mushishi 10.mkv": "Mushishi - S01E10", "Mushishi\\Mushishi 10.srt": "Mushishi - S01E10"})

    def test_saison_qui_manque(self):
        """Saisons 1 et 3 dans leurs dossiers, des épisodes à côté : on demande, puis la réponse vaut pour tous."""
        n = ["Mushoku Tensei\\Saison 1\\01.mkv", "Mushoku Tensei\\Saison 1\\02.mkv", "Mushoku Tensei\\01.mkv", "Mushoku Tensei\\02.mkv", "Mushoku Tensei\\Saison 3\\01.mkv"]
        self.creer(*n)
        p = pont.Pont(UneSession.session(self))
        p.dossiers([str(self.d)])
        r = p.analyser()
        self.assertEqual((r["questions"], r["doublons"], r["prets"]), (1, 0, 3))
        with self.assertRaises(pont.Demande):
            p.changer_saison("deux", question=0)
        r = p.changer_saison("2", question=0)
        self.assertEqual((r["questions"], r["doublons"], r["prets"]), (0, 0, 5))
        self.assertEqual({e.dest for e in p.s.a.elements if e.dossier == "Mushoku Tensei"}, {f"Mushoku Tensei\\Saison 02\\Mushoku Tensei - S02E0{i}.mkv" for i in (1, 2)})

    def test_arc_devient_saison(self):
        self.creer("Kimetsu no Yaiba - 01.mkv", "Kimetsu no Yaiba Yuukaku-hen - 01.mkv", "Kimetsu no Yaiba Yuukaku-hen - 02.mkv")
        p = pont.Pont(UneSession.session(self))
        p.dossiers([str(self.d)])
        p.analyser()
        g = next(x["id"] for x in p.etagere() if "Yuukaku" in x["titre"])
        p.changer_saison(3, g, p.detail(g)["lignes"][0]["apres"].rpartition("\\")[0])
        g = next(x["id"] for x in p.etagere() if "Yuukaku" in x["titre"])
        r = p.nommer(g, "nom", "Kimetsu no Yaiba")
        self.assertEqual((r["prets"], r["doublons"]), (3, 0))
        self.assertEqual(sorted(e.dest.rpartition("\\")[2] for e in p.s.a.elements), ["Kimetsu no Yaiba - S01E01.mkv", "Kimetsu no Yaiba - S03E01.mkv", "Kimetsu no Yaiba - S03E02.mkv"])


class Installation(unittest.TestCase):
    """WebView2 absent : tout est simulé, rien n'est téléchargé ni installé."""

    def setUp(self):
        self.present, self.lances, self.contenu = False, [], b"MZ"
        self.editeur, self.reussit = installation.EDITEUR, True
        for m, nom, f in ((fenetre, "moteur_present", lambda: self.present), (fenetre, "https", self.recevoir), (installation, "_executer", self.executer), (installation, "signataire", lambda p, h=None: self.editeur),
                          (installation.time, "sleep", lambda s: None)):
            p = mock.patch.object(m, nom, f)
            p.start()
            self.addCleanup(p.stop)

    def recevoir(self, hote, chemin, maxi):
        self.assertEqual(hote, "go.microsoft.com")
        if isinstance(self.contenu, Exception):
            raise self.contenu
        return self.contenu

    def executer(self, chemin, options):
        with open(chemin, "rb") as f:
            self.lances.append((f.read(), options))
        with self.assertRaises(OSError):                 # personne ne peut le remplacer après la vérification
            open(chemin, "wb")
        self.chemin, self.present = chemin, self.reussit
        return 0 if self.reussit else 0x80072EE7

    def test_installe(self):
        etapes = []
        installation.installer(etapes.append)
        self.assertEqual(self.lances, [(b"MZ", "/silent /install")])
        self.assertEqual(len(etapes), 2)
        self.assertFalse(os.path.exists(os.path.dirname(self.chemin)))

    def test_deja_la(self):
        self.present = True
        with mock.patch.object(installation, "_boite", side_effect=AssertionError):
            self.assertTrue(installation.preparer())

    def test_refus(self):
        """Pas de connexion, mauvaise signature, installation interrompue : une phrase claire, et rien d'exécuté à tort."""
        for attribut, valeur, mot, lances in (("contenu", OSError(12007, "x"), "Internet", 0), ("editeur", None, "pas signé", 0), ("editeur", "Autre SARL", "pas signé", 0), ("reussit", False, "0x80072ee7", 1)):
            with self.subTest(valeur=valeur), mock.patch.object(self, attribut, valeur):
                self.lances.clear()
                with self.assertRaisesRegex(installation.Echec, mot):
                    installation.installer()
                self.assertEqual(len(self.lances), lances)

    def test_annuler_pendant_le_telechargement(self):
        installation.installer(arret=lambda: True)
        self.assertEqual(self.lances, [])

    def test_reessayer(self):
        """Première tentative sans connexion, puis « Réessayer »."""
        self.contenu, vues = OSError(12007, "x"), []

        def boite(phrase, texte, boutons, etape=None):
            vues.append(phrase)
            if etape:
                while etape() is not None:
                    pass
                return installation.FERMER
            self.contenu = b"MZ"
            return installation.REESSAYER
        with mock.patch.object(installation, "_boite", boite):
            self.assertTrue(installation.preparer())
        self.assertEqual(len(vues), 3)


class FichiersDuProgramme(unittest.TestCase):
    def test_verifier(self):
        natif.verifier()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(natif, "DONNEES", Path(d)), self.assertRaisesRegex(natif.ErreurNoyau, "titres.xz"):
                natif.verifier()
            with mock.patch.object(natif, "_dll", None), mock.patch.object(natif, "ICI", Path(d)):
                with self.assertRaisesRegex(natif.ErreurNoyau, "calcul.dll"):
                    natif.verifier()
                (Path(d) / "calcul.dll").write_bytes(b"MZ")
                with self.assertRaisesRegex(natif.ErreurNoyau, "calcul.dll"):
                    natif.verifier()


class SureteDesDisques(Disque):
    def test_analyse_sans_ecriture(self):
        """L'analyse n'ouvre rien en écriture et ne change ni contenu, ni date."""
        self.creer("Mushishi 01.mkv", "Mushishi 01.srt", "a\\copie.mkv", "doc\\facture.pdf", "img\\a.jpg", "z.zip", "inconnu")
        avant, vus, actif = self.photo(), [], [True]

        def oreille(ev, a):
            if actif[0] and a and str(self.d).lower() in str(a[0]).lower():
                if ev in ("os.rename", "os.remove", "os.mkdir", "os.rmdir", "os.utime", "os.chmod", "os.truncate") or ev == "open" and set(str(a[1] or "")) & set("wax+"):
                    vus.append((ev, a))
        sys.addaudithook(oreille)
        self.analyser(reglages=dict(types=list(genres.GENRES)))
        actif[0] = False
        self.assertEqual(vus, [])
        self.assertEqual(self.photo(), avant)

    def test_dossiers_proteges(self):
        c = os.environ.get("SystemDrive", "C:")
        for p in (c + "\\", c + "\\Windows", c + "\\Windows\\Web", c + "/Program Files/Jeu", c + "\\Program Files (x86)", c + "\\ProgramData\\x", "E:\\Windows\\System32", c + "\\Users\\moi\\AppData\\Local\\App", c + "\\Users\\moi\\Videos\\..\\AppData"):
            self.assertTrue(PROTEGE(p), p)
        for p in ("Q:\\", "Q:\\HIVER", c + "\\Users\\moi\\Videos", c + "\\Users\\moi\\Downloads", "Q:\\Films\\Windows", "Q:\\Windows 10 tutoriels"):
            self.assertIsNone(PROTEGE(p), p)
        p = pont.Pont(UneSession.session(self))
        with self.assertRaisesRegex(pont.Demande, "Windows"):
            p.dossiers([c + "\\Windows"])
        self.assertEqual(p.s.mem.reglages()["dossiers"], [])

    def test_reglages_des_programmes(self):
        self.creer(".ssh\\cle.txt", ".vscode\\fond.jpg", "AppData\\Local\\x.png", ".hack\\.hack Sign - 01.mkv")
        a = self.analyser(reglages=dict(types=list(genres.GENRES)))
        self.assertEqual([e.chemin for e in a.elements if not e.ensemble], [".hack\\.hack Sign - 01.mkv"])

    def test_fichier_dans_le_nuage(self):
        """Un fichier « en ligne seulement » n'est jamais lu : cela le téléchargerait."""
        self.creer("Mushishi 01.mkv", "Copie de Mushishi 01.mkv", "sans extension", contenu=MKV + b"x" * 500)
        self.assertTrue(all(natif.empreinte(self.d / n) for n in os.listdir(self.d)))
        for n in os.listdir(self.d):
            self.assertTrue(C.windll.kernel32.SetFileAttributesW(str(self.d / n), 0x1000))
        for n in os.listdir(self.d):
            self.assertTrue(natif.a_distance(self.d / n))
            self.assertEqual((natif.empreinte(self.d / n), natif.signature(self.d / n)), (0, None))
        with mock.patch("builtins.open", side_effect=AssertionError):
            self.analyser(reglages=dict(types=list(genres.GENRES)))

    def test_pdf_piege(self):
        """Un PDF fait pour bloquer la lecture ne la ralentit pas."""
        p = self.d / "x.pdf"
        for c in (b"[" * 300000, b"(" * 300000, b"[" + b"(a)" * 90000):
            p.write_bytes(b"%PDF-1.4\nstream\n" + zlib.compress(b"BT " + c) + b"\nendstream")
            t = time.time()
            genres._pdf(p, True)
            self.assertLess(time.time() - t, 3)


class Signature(unittest.TestCase):
    def test_non_signe(self):
        self.assertIsNone(installation.signataire(ICI.parent / "trieur" / "calcul.dll"))

    def test_modifie(self):
        """Un vrai programme signé par Microsoft, puis le même avec un octet changé."""
        p = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft" / "EdgeUpdate" / "MicrosoftEdgeUpdate.exe"
        if not p.exists():
            self.skipTest("pas de programme signé à disposition")
        self.assertEqual(installation.signataire(p), installation.EDITEUR)
        b = bytearray(p.read_bytes())
        b[len(b) // 3] ^= 1
        with tempfile.TemporaryDirectory() as d:
            q = Path(d) / "x.exe"
            q.write_bytes(b)
            self.assertIsNone(installation.signataire(q))


class LePont(Disque):
    """Ce que la page peut demander, avec les mêmes données simples (JSON) que dans la fenêtre."""
    session = UneSession.session

    def ouvrir(self, *noms):
        self.creer(*noms)
        self.recus = []
        self.p = pont.Pont(self.session(), lambda nom, **k: self.recus.append((nom, k)))
        self.demander("dossiers", [str(self.d)])
        return self.demander("analyser")

    def demander(self, f, *a):
        return json.loads(json.dumps(self.p.appeler(f, json.loads(json.dumps(a)))))

    def refuse(self, f, *a):
        with self.assertRaises(pont.Demande) as c:
            self.demander(f, *a)
        return str(c.exception)

    def test_parcours(self):
        r = self.ouvrir("Dark.S01E01.GERMAN.1080p.mkv", "Dark.S01E02.GERMAN.1080p.mkv", "Mushishi - 05 [1080p].mkv", "Mushishi - 05 [720p].mkv", "Mushishi - 06.mkv", "Zorglub.avi", "facture EDF.pdf")
        avant = self.photo()
        self.assertEqual((r["prets"], r["questions"], r["doublons"], r["laisses"]), (1, 2, 1, 1))
        self.assertTrue(any(n == "suivi" for n, _ in self.recus))
        q = {x["genre"]: x for x in self.demander("questions")}
        self.assertEqual((q["titre"]["titre"], q["titre"]["n"]), ("Dark", 2))
        self.assertTrue(q["titre"]["pistes"])
        self.assertEqual(self.demander("repondre", q["titre"]["id"], "distincte")["questions"], 1)
        self.assertEqual(self.demander("repondre", 0, "oui")["questions"], 0)
        g = self.demander("doublons")["groupes"][0]
        self.assertIn("1080p", g["versions"][0]["nom"])                 # la meilleure d'abord
        r = self.demander("versions", None, None, "ecarter")
        self.assertEqual((r["prets"], r["doublons"]), (6, 0))
        e = {x["titre"]: x for x in self.demander("etagere")}
        self.assertEqual({k: (x["rayon"], x["n"]) for k, x in e.items()}, {"Dark": ("Séries", 2), "Mushishi": ("Séries", 2), "Zorglub": ("Films", 1), "Doublons mis de côté": ("Mis de côté", 1)})
        self.assertEqual([x["titre"] for x in self.demander("etagere", "dark")], ["Dark"])
        self.assertEqual([x["apres"] for x in self.demander("detail", e["Dark"]["id"])["lignes"]], ["Dark\\Saison 01\\Dark - S01E01.mkv", "Dark\\Saison 01\\Dark - S01E02.mkv"])
        b = self.demander("ranger")
        self.assertEqual((b["etat"], b["faits"], b["erreurs"]), ("terminé", 6, []))
        self.assertTrue((self.d / "_Doublons").is_dir())
        self.assertEqual(self.demander("historique")[0]["id"], b["id"])
        self.assertEqual(len(self.demander("detail_tri", b["id"])), 6)
        self.assertEqual(self.demander("annuler", b["id"])["etat"], "annulé")
        self.assertEqual(self.photo(), avant)

    def test_corrections(self):
        self.ouvrir("Zorglub S01E01.mkv", "Zorglub S01E02.mkv", "Zorglub S01E03.mkv", "clip bizarre 7.mkv")
        o = next(x for x in self.demander("etagere") if x["titre"] == "Zorglub")
        self.demander("nommer", o["id"], "nom", "Le Zorglub : retour")
        l = self.demander("etagere")
        self.assertIn("Le Zorglub - retour", [x["titre"].replace(" : ", " - ") for x in l])
        i = next(i for i, e in enumerate(self.p.s.a.elements) if "bizarre" in e.nom)
        f = self.demander("fichier", i)
        self.assertEqual(f["nom"], "clip bizarre 7.mkv")
        self.assertIn("nombres", self.refuse("corriger", i, "Zorglub", "episode", "a", "7"))
        self.assertIn("titre", self.refuse("corriger", i, " ", "episode", "1", "7"))
        self.demander("corriger", i, "Clip Bizarre", "episode", "2", "7")
        self.assertEqual(self.p.s.a.elements[i].dest, "Clip Bizarre\\Saison 02\\Clip Bizarre - S02E07.mkv")
        self.demander("corriger", i, "Clip Bizarre", "film", "", "")
        self.assertEqual(self.p.s.a.elements[i].dest, "Films\\Clip Bizarre.mkv")
        self.demander("laisser", None, [i])
        self.assertEqual(self.p.s.a.elements[i].etat, "ignore")

    def test_types_et_regles(self):
        r = self.ouvrir("Facture EDF 2024-03-01.pdf", "Facture eau 2023-02-01.pdf", "notes.txt", "Mushishi - 05.mkv")
        self.assertEqual(r["prets"], 1)
        l = self.demander("laisses")
        self.assertEqual([(x["n"], x["type"]) for x in l], [(3, "document")])
        self.assertEqual(self.demander("laisses", l[0]["raison"])["total"], 3)
        self.demander("ajouter_type", "document")
        p = next(x for x in self.demander("regles")["pretes"] if x["nom"] == "Factures")
        self.demander("regle", dict(nom=p["nom"], modele=p["modele"], genres=["document"], mots=p["mots"]))
        d = {e.nom: e.dest for e in self.p.s.a.elements}
        self.assertEqual(d["Facture EDF 2024-03-01.pdf"], "Documents\\Factures\\2024\\Facture EDF 2024-03-01.pdf")
        x = self.demander("regles")["regles"][0]
        self.refuse("regle", {**x, "modele": "Documents\\{inconnu}"})
        self.demander("regle", {**x, "active": False})
        self.assertFalse(self.demander("regles")["regles"][0]["active"])
        self.demander("ordre_regles", [])
        self.assertEqual(self.demander("regles")["regles"], [])

    def test_reglages(self):
        self.ouvrir("[S] Shingeki no Kyojin - 03.mkv")
        r = self.demander("reglages")
        d = dict(langue="anglais", regrouper="copies", modeles={m["id"]: m["valeur"] for m in r["modeles"]}, categories=True, langue_sous_titre=False, multi=True, vides=True)
        self.demander("regler", d)
        self.assertIn("Attack on Titan", self.p.s.a.elements[0].dest)
        self.assertEqual(self.p.s.mem.reglages()["modeles"], {})         # les modèles d'origine ne sont pas recopiés
        self.refuse("regler", {**d, "modeles": {"modele_serie": "{titre}\\{nimporte}"}})
        self.assertFalse(self.demander("apercu", "modele_film", "..\\{titre}")["ok"])
        self.assertEqual(self.demander("apercu", "modele_film", "Films\\{titre}")["texte"], "Films\\Frieren")

    def test_arret_et_reprise(self):
        n = [f"Mushishi - {i:02}.mkv" for i in range(1, 27)]
        self.ouvrir(*n)
        avant = self.photo()
        vrai = self.p._suivi
        self.p._suivi = lambda texte, part, force=False: (vrai(texte, part, force), self.p.arreter() if part > 0.4 else None)
        b = self.demander("ranger")
        self.assertEqual(b["etat"], "interrompu")
        self.assertTrue(0 < b["faits"] < 26 and b["reprenable"] and b["annulable"])
        self.assertEqual(self.demander("etat")["interrompu"]["id"], b["id"])
        self.p._suivi = vrai
        self.assertEqual(self.demander("reprendre", b["id"])["faits"], 26)
        self.assertIsNone(self.demander("etat")["interrompu"])
        self.demander("annuler", b["id"])
        self.assertEqual(self.photo(), avant)

    def test_plusieurs_disques(self):
        """Copie vers le disque le plus libre, puis suppression des originaux demandée par l'utilisateur."""
        PlusieursDisques.setUp(self)
        self.addCleanup(PlusieursDisques.tearDown, self)
        self.creer(*PlusieursDisques.EPARS)
        avant = self.photo()
        self.p = pont.Pont(self.session())
        self.demander("dossiers", self.r)
        r = self.demander("analyser")
        self.assertTrue(r["copier"] and r["disques"])
        l = self.demander("detail", next(x["id"] for x in self.demander("etagere") if x["titre"].startswith("Shingeki")))["lignes"]
        self.assertTrue(all(x["apres"].startswith(self.r[1]) for x in l))         # chemins entiers dès qu'il y a plusieurs disques
        b = self.demander("ranger")
        self.assertEqual((b["etat"], bool(b["gardes"])), ("terminé", True))
        b = self.demander("liberer", b["id"])
        self.assertEqual((b["gardes"], b["erreurs"]), ("", []))
        apres = self.photo()[0]
        self.assertEqual(sorted(apres.values()), sorted(avant[0].values()))       # chaque contenu présent une seule fois
        self.demander("annuler", b["id"])
        self.assertEqual(self.photo()[0], avant[0])

    def test_refus(self):
        self.creer("Mushishi - 05.mkv")
        self.p = pont.Pont(self.session())
        for f in ("_exiger", "__init__", "s", "emettre", "arreter", "systeme", "travail"):
            self.refuse(f)
        self.assertIn("dossier", self.refuse("analyser"))
        self.assertIn("analyse", self.refuse("etagere"))
        self.demander("dossiers", [str(self.d)])
        self.demander("analyser")
        self.refuse("repondre", 99, "oui")
        self.refuse("nommer", "o999", "nom", "x")
        self.refuse("versions", "inconnu", 0, "ecarter")
        self.refuse("annuler", "inconnu")
        self.refuse("ouvrir", str(self.d / "Mushishi - 05.mkv"))         # un fichier ne s'ouvre jamais
        self.refuse("ouvrir", os.environ["SystemRoot"])                  # ni un dossier étranger au tri


class ChoixDesVersions(Disque):
    """Plusieurs langues à l'écoute passent avant la définition et le poids ; un fichier abîmé passe en dernier."""
    ouvrir, demander, session = LePont.ouvrir, LePont.demander, UneSession.session

    def lu(self, contenu):
        (self.d / "x.bin").write_bytes(contenu)
        return pistes.lire(self.d / "x.bin")

    def meilleure(self, **k):
        """versions : nom -> contenu. Rend le nom de la version conseillée."""
        shutil.rmtree(self.d)
        for n, c in k.pop("versions").items():
            self.creer(n, contenu=c)
        a = self.analyser(**k)
        self.assertEqual(len(a.groupes), 1)
        return a.elements[next(iter(a.groupes.values()))[0]].nom

    def test_lecture_des_pistes(self):
        for c, v in ((mkv("jpn", "fre"), ("ja", "fr")), (mkv("ja-JP", "fr-FR", code=0x22B59D), ("ja", "fr")), (mkv("jpn"), ("ja",)), (mkv(None, "jpn"), ("en", "ja")), (mkv("und", "jpn"), ("", "ja")),
                     (mkv("jpn", "fre", loin=True), ("ja", "fr")), (mkv("jpn", "eng!Director's commentary"), ("ja",)), (mkv("fre", "fre!Audiodescription", "jpn"), ("fr", "ja")),
                     (mp4("jpn", "fra"), ("ja", "fr")), (mp4("jpn", fin=False), ("ja",)), (mp4("und", "und"), ("", "")), (mkv(), None), (MKV, None), (b"", None), (b"RIFF" + b"x" * 5000, None)):
            self.assertEqual(self.lu(c), (v, False))
        self.assertEqual(self.lu(b"\0" * 9000), (None, True))
        self.assertEqual(pistes.lire(self.d / "absent.mkv"), (None, False))

    def test_fichiers_pieges(self):
        """Un en-tête cassé ou fait pour boucler ne bloque pas et ne fait pas d'erreur."""
        t, r = time.time(), random.Random(7)
        segment = b"\x18\x53\x80\x67\x01" + b"\xff" * 7
        for c in (mkv("jpn")[:12] + segment + b"\xec\x80" * 200000, mp4("jpn")[:16] + b"\0\0\0\x08free" * 100000, MKV + b"\xff" * 5000, b"\0\0\0\x01ftyp" + b"\xff" * 5000):
            self.assertEqual(self.lu(c)[0], None)
        for base in (mkv("jpn", "fre", loin=True), mp4("jpn", "fra", fin=False)):
            for _ in range(300):
                b = bytearray(base[:900])
                for _ in range(r.randint(1, 6)):
                    b[r.randrange(len(b))] = r.randrange(256)
                self.lu(bytes(b[: r.randint(1, len(b))]))
        self.assertLess(time.time() - t, 20)

    def test_nom(self):
        for n in ("Dr.Stone.S04E07.MULTi.1080p.x265-T3KASHi.mkv", "Ranma S03E12 MULTi 1080p MultiSub.mkv", "[DKB] X - S01E05 [Dual Audio][Multi-Subs].mkv", "X.S01E05.WEB-DL.DUAL.AAC2.0.MSubs.mkv",
                  "X S01E01 MULTI-VFF.mkv", "X_01_MULTI_1080p.mkv", "X 01 VF+VOSTFR.mkv", "X 01 multi audio.mkv", "X.S01E01.VOSTFR.VF.mkv",
                  "X 01 VF-VOSTFR.mkv", "X 01 (VF-VOSTFR).mkv", "X 01 Multi vf-vostfr.mkv", "X 01 [MULTi] (VF/VOSTFR).mkv".replace("/", "_"), "X 01 (Multi).mkv", "X 01 (VF) (VOSTFR).mkv", "X 01 VF et VOSTFR.mkv", "X 01 VOSTFR & VF.mkv", "X 01 multilingue.mkv"):
            self.assertTrue(pistes.multi(None, n), n)
        for n in ("[Erai-raws] X - 05 [1080p][MultiSub].mkv", "[DKB] X - 01 [Multi-Subs].mkv", "X 01 Multi Subs.mkv", "X_01_multi_sub.mkv", "X 01 VOSTFR.mkv", "X 01 VF.mkv", "X 01 SUBFRENCH.mkv", "X 01 MULTi SUBS.mkv", "Multiple X 01.mkv", "Individual 01.mkv"):
            self.assertFalse(pistes.multi(None, n), n)
        self.assertFalse(pistes.multi(("ja",), "X MULTi.mkv"))          # les pistes font foi
        self.assertTrue(pistes.multi(("ja", "fr"), "X VOSTFR.mkv"))
        self.assertFalse(pistes.multi(("fr", "fr"), "X MULTi.mkv"))
        self.assertTrue(pistes.multi(("", ""), "X MULTi.mkv"))          # pistes sans langue : le nom tranche

    def test_multilingue_avant_le_poids(self):
        v, m, s = "Mushishi - 05 VOSTFR [1080p].mkv", "Mushishi - 05 MULTi [720p].mkv", "[Erai-raws] Mushishi - 05 [1080p][MultiSub].mkv"
        gros = mkv("jpn", poids=90000)
        self.assertEqual(self.meilleure(versions={v: gros, m: mkv("jpn", "fre")}), m)
        self.assertEqual(self.meilleure(versions={v: gros, m: b"x" * 50}, regarder=False), m)      # d'après le nom seul
        self.assertEqual(self.meilleure(versions={s: mkv("jpn", sous_titres=("fr", "en", "es"), poids=90000), m: mkv("jpn", "fre")}), m)
        self.assertEqual(self.meilleure(versions={"Mushishi - 05.mkv": mkv("jpn", "eng"), s: gros}), "Mushishi - 05.mkv")      # rien dans le nom
        self.assertEqual(self.meilleure(versions={v: gros, "Mushishi - 05 MULTi (1).mkv": mkv("jpn", "fre")}), "Mushishi - 05 MULTi (1).mkv")
        # à égalité de langues : définition, puis poids
        self.assertEqual(self.meilleure(versions={v: mkv("jpn", "fre", poids=10), m: mkv("jpn", "fre", poids=90000)}), v)
        self.assertEqual(self.meilleure(versions={v: mkv("jpn"), s: mkv("jpn", poids=500)}), s)

    def test_fichier_abime_en_dernier(self):
        v, m = "Mushishi - 05 VOSTFR [720p].mkv", "Mushishi - 05 MULTi [1080p].mkv"
        self.assertEqual(self.meilleure(versions={v: mkv("jpn"), m: b"\0" * 90000}), v)

    def test_ecarter(self):
        """Du choix à l'annulation : le multilingue prend la place, l'autre va dans « _Doublons »."""
        self.creer("Mushishi - 05 VOSTFR [1080p].mkv", contenu=mkv("jpn", poids=90000))
        self.creer("Mushishi - 05 MULTi [720p].mkv", contenu=mkv("jpn", "fre"))
        self.creer("Mushishi - 05 HDTV [480p].mkv", contenu=b"\0" * 9000)
        avant = self.photo()
        self.ouvrir()
        g = self.demander("doublons")["groupes"][0]["versions"]
        self.assertEqual([(x["voix"], x["abime"]) for x in g], [("français, japonais", False), ("japonais", False), ("", True)])
        self.demander("versions", None, None, "ecarter")
        d = self.dest(self.p.s.a)
        self.assertEqual(d["Mushishi - 05 MULTi [720p].mkv"], "Mushishi MULTi\\Saison 01 MULTi\\Mushishi - S01E05 MULTi.mkv")
        self.assertTrue(d["Mushishi - 05 VOSTFR [1080p].mkv"].startswith("_Doublons\\"))
        x = self.p.s.preparer()
        self.assertEqual(self.p.s.appliquer(x), "terminé")
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def second(self, a, **k):
        """Range pour de vrai, puis analyse de nouveau : {chemin: destination} de ce qui bougerait encore."""
        self.assertEqual(self.trier(a).erreurs, {})
        b = self.analyser(**k)
        return {e.chemin: e.dest for e in b.elements if e.etat not in (analyse.EN_PLACE, analyse.IGNORE)}

    def test_marque_a_la_fin(self):
        """Toutes les façons d'écrire « plusieurs langues » donnent « MULTi » à la fin des noms, une seule fois."""
        n = ["Mushishi - 01 MULTi [1080p].mkv", "Mushishi - 02 VF-VOSTFR.mkv", "Mushishi - 03 (VF-VOSTFR) [1080p].mkv", "Mushishi - 04 Multi vf-vostfr.mkv", "Mushishi - 05 (MULTi) (VF-VOSTFR).mkv",
             "Mushishi MULTi\\Mushishi 06.mkv", "Mushishi (VF-VOSTFR)\\07.mkv", "Mushishi.S01E08.MULTi.VFF.1080p.WEB.x264-ABC.mkv", "Mushishi S01E09 VF & VOSTFR.mkv", "Mushishi VF-VOSTFR - 10.mkv", "Mushishi Multi (vf-vostfr)\\Saison 1 multi\\11.mkv"]
        self.creer(*n, "Mushishi - 01 MULTi [1080p].srt", contenu=b"")
        a = self.analyser()
        d = {e.nom: e.dest for e in a.elements}
        for i, x in enumerate(n, 1):
            self.assertEqual(d[x.rsplit("\\", 1)[-1]], f"Mushishi MULTi\\Saison 01 MULTi\\Mushishi - S01E{i:02d} MULTi.mkv", x)
        self.assertEqual(d["Mushishi - 01 MULTi [1080p].srt"], "Mushishi MULTi\\Saison 01 MULTi\\Mushishi - S01E01 MULTi.srt")
        self.assertEqual(self.second(a), {})

    def test_marque_des_dossiers(self):
        """Un dossier n'est marqué que si toutes ses vidéos le sont ; il perd la marque si cela change."""
        self.creer("Mushishi S01E01 MULTi.mkv", "Mushishi S01E02 MULTi.mkv", "Mushishi S02E01 VOSTFR.mkv", "Mushishi S02E02 MULTi.mkv", "Mushishi OAV 1 MULTi.mkv", "Dune 2021 MULTi 1080p BluRay.mkv")
        a = self.analyser()
        self.assertEqual(sorted(self.dest(a).values()), ["Films\\Dune (2021) MULTi.mkv", "Mushishi\\Saison 01 MULTi\\Mushishi - S01E01 MULTi.mkv", "Mushishi\\Saison 01 MULTi\\Mushishi - S01E02 MULTi.mkv",
                         "Mushishi\\Saison 02\\Mushishi - S02E01.mkv", "Mushishi\\Saison 02\\Mushishi - S02E02 MULTi.mkv", "Mushishi\\Spéciaux MULTi\\Mushishi - OVA 01 MULTi.mkv"])
        self.assertEqual(self.second(a), {})
        self.creer("Mushishi S01E03 VOSTFR.mkv", contenu=b"nouveau")
        a = self.analyser()
        self.assertEqual({x for x in self.dest(a).values() if "S01" in x}, {"Mushishi\\Saison 01\\Mushishi - S01E01 MULTi.mkv", "Mushishi\\Saison 01\\Mushishi - S01E02 MULTi.mkv", "Mushishi\\Saison 01\\Mushishi - S01E03.mkv"})
        self.assertEqual(self.second(a), {})
        self.assertFalse((self.d / "Mushishi" / "Saison 01 MULTi").exists())

    def test_versions_gardees(self):
        """Garder toutes les versions : la marque reste à la fin, et le tri suivant ne redemande rien, même dans une catégorie."""
        self.creer("Animés\\[Judas] Mushishi - 05 MULTi [1080p].mkv", contenu=b"a")
        self.creer("Animés\\[DKB] Mushishi - 05 MULTi [720p].mkv", contenu=b"bb")
        self.creer("Animés\\[Erai-raws] Mushishi - 05 VOSTFR [1080p].mkv", contenu=b"ccc")
        s = UneSession.session(self)
        s.analyser([str(self.d)])
        s.choisir_tout("etiquette")
        s.replacer()
        self.assertEqual(sorted(self.dest(s.a).values()), ["Animés\\Mushishi\\Saison 01\\Mushishi - S01E05 MULTi.mkv", "Animés\\Mushishi\\Saison 01\\Mushishi - S01E05 [DKB 720p] MULTi.mkv", "Animés\\Mushishi\\Saison 01\\Mushishi - S01E05 [Erai-raws 1080p].mkv"])
        self.assertEqual(self.second(s.a), {})

    def test_marque_desactivee(self):
        self.creer("Mushishi - 01 MULTi.mkv")
        self.assertEqual(list(self.dest(self.analyser(reglages=dict(multi=False))).values()), ["Mushishi\\Saison 01\\Mushishi - S01E01.mkv"])

    def test_langues_retenues(self):
        """Sans mention dans le nom, le fichier est lu une fois ; rangé et renommé, il n'est pas rouvert."""
        self.creer("Mushishi - 01.mkv", contenu=mkv("jpn", "fre"))
        self.creer("Mushishi - 02.mkv", contenu=mkv("jpn"))
        self.creer("Mushishi - 03 VOSTFR.mkv", contenu=mkv("jpn", poids=9))
        s = UneSession.session(self)
        s.analyser([str(self.d)])
        self.assertEqual({e.nom: e.multi for e in s.a.elements}, {"Mushishi - 01.mkv": True, "Mushishi - 02.mkv": False, "Mushishi - 03 VOSTFR.mkv": False})
        self.assertEqual(self.trier(s.a).erreurs, {})
        analyse._lus.clear()
        with mock.patch.object(pistes, "lire", side_effect=AssertionError("relu")):
            s.analyser([str(self.d)])
        self.assertEqual({e.etat for e in s.a.elements}, {analyse.EN_PLACE})

    def test_choix_rapide(self):
        """Choisir une version refait le plan sans relire ni regrouper, avec le même résultat qu'une analyse complète."""
        self.creer("Mushishi - 05 [1080p].mkv", "Mushishi - 05 [720p].mkv", "Mushishi - 05 [720p].srt", "Mushishi - 06.mkv", "Naruto - 01 [A].mkv", "[B] Naruto - 01.mkv", "Zorglub.avi")
        self.ouvrir()
        vu = lambda: [(e.chemin, e.dest, e.etat, e.raison, e.parent) for e in self.p.s.a.elements]
        for autres in ("ecarter", "etiquette", "laisser"):
            for g in self.demander("doublons")["groupes"]:
                with mock.patch.object(lecture, "lire", side_effect=AssertionError("relu")):
                    self.demander("versions", g["cle"], g["versions"][-1]["i"], autres)
            x = vu()
            self.p.s.refaire()
            self.assertEqual(vu(), x)
            self.p.s.versions = {}
            self.p.s.refaire()

    def test_dossier_precis(self):
        """Un dossier choisi dans un disque déjà choisi le remplace : on n'analyse que lui."""
        self.creer("A\\Mushishi 01.mkv", "A\\B\\Mushishi 02.mkv", "C\\Mushishi 03.mkv")
        d, a, b, c = str(self.d), self.p_("A"), self.p_("A\\B"), self.p_("C")
        self.p = pont.Pont(self.session())
        choisis = lambda *x: [y["chemin"] for y in self.demander("dossiers", *x)]
        self.assertEqual(choisis([], d), [d])
        self.assertEqual(choisis([d], a), [a])
        self.demander("analyser")
        self.assertEqual(sorted(e.nom for e in self.p.s.a.elements), ["Mushishi 01.mkv", "Mushishi 02.mkv"])
        self.assertEqual(choisis([a], c), [a, c])
        self.assertEqual(choisis([a, c], b), [c, b])
        self.assertEqual(choisis([c, b], b.upper()), [c, b.upper()])
        self.assertEqual(choisis([c, b], a), [c, a])                    # plus large : il englobe le précédent
        self.assertEqual(choisis([c, a, d]), [d])                       # tuile du disque

    def p_(self, x):
        return str(self.d / x)


class RevenirActualiserIgnorer(Disque):
    """Marche arrière dans les doublons, relecture des dossiers, dossiers ignorés, façons d'afficher."""
    ouvrir, demander, session, refuse = LePont.ouvrir, LePont.demander, UneSession.session, LePont.refuse
    DOUBLES = ("A/Mushishi - 05 [1080p].mkv", "B/Mushishi - 05 [720p].mkv", "A/Mushishi - 06 [1080p].mkv", "B/Mushishi - 06 [720p].mkv")

    def plan(self):
        return sorted((e.cle, e.etat, e.dest) for e in self.p.s.a.elements)

    def test_marche_arriere(self):
        r = self.ouvrir(*self.DOUBLES)
        self.assertEqual((r["doublons"], r["choisis"], r["retour"]), (2, 0, ""))
        depart, g = self.plan(), self.demander("doublons")["groupes"]
        self.assertEqual(self.demander("revenir")["doublons"], 2)            # rien à annuler : sans effet
        r = self.demander("versions", g[0]["cle"], g[0]["versions"][1]["i"], "ecarter")
        self.assertEqual((r["doublons"], r["choisis"], r["retour"]), (1, 1, "Mushishi - S01E05"))
        un = self.plan()
        r = self.demander("versions", None, None, "laisser")
        self.assertEqual((r["doublons"], r["choisis"]), (0, 2))
        f = {x["titre"]: x for x in self.demander("doublons")["faits"]}
        self.assertEqual((f["Mushishi - S01E05"]["garde"], f["Mushishi - S01E05"]["autres"], f["Mushishi - S01E06"]["garde"], f["Mushishi - S01E06"]["autres"]), ("Mushishi - 05 [720p].mkv", "ecarter", "Mushishi - 06 [1080p].mkv", "laisser"))
        r = self.demander("reprendre_choix", f["Mushishi - S01E05"]["cle"])
        self.assertEqual((r["doublons"], r["choisis"]), (1, 1))
        self.assertEqual(self.demander("revenir")["choisis"], 2)
        self.demander("revenir")
        self.assertEqual(self.plan(), un)
        r = self.demander("revenir")
        self.assertEqual((self.plan(), r["retour"]), (depart, ""))
        self.assertIn("n'existe plus", self.refuse("reprendre_choix", "rien"))
        self.assertIn("n'existe plus", self.refuse("versions", "rien", 0, "ecarter"))
        self.assertEqual(self.demander("resume")["retour"], "")              # un choix refusé ne laisse rien à annuler

    def test_actualiser(self):
        self.ouvrir(*self.DOUBLES, "Zorglub.avi")
        self.demander("versions", None, None, "ecarter")
        r = self.demander("actualiser")
        self.assertEqual((r["nouveaux"], r["disparus"], r["doublons"], r["choisis"]), (0, 0, 0, 2))
        self.creer("A/Mushishi - 07.mkv", "C/Mushishi - 06 MULTi [1080p].mkv")
        os.remove(self.d / "Zorglub.avi")
        r = self.demander("actualiser")
        self.assertEqual((r["nouveaux"], r["disparus"], r["doublons"], r["choisis"]), (2, 1, 1, 1))     # seul l'épisode 06 est à revoir
        g = self.demander("doublons")["groupes"][0]
        self.assertEqual([v["nom"] for v in g["versions"]], ["Mushishi - 06 MULTi [1080p].mkv", "Mushishi - 06 [1080p].mkv", "Mushishi - 06 [720p].mkv"])
        self.assertEqual(self.etat(self.p.s.a)["A\\Mushishi - 07.mkv"], "sur")

    def test_actualiser_interrompu(self):
        """Arrêtée ou impossible, la relecture laisse le plan d'avant utilisable."""
        self.ouvrir(*self.DOUBLES)
        self.demander("versions", None, None, "ecarter")
        avant = self.plan()
        self.creer("A/Mushishi - 07.mkv")
        suivi, self.p._suivi = self.p._suivi, lambda *a, **k: (setattr(self.p, "stop", True), suivi("", 0, True))
        self.assertIn("arrêtée", self.refuse("actualiser"))
        self.p._suivi = suivi
        self.assertEqual(self.plan(), avant)
        self.assertEqual(self.demander("revenir")["doublons"], 2)
        self.assertEqual(self.demander("actualiser")["doublons"], 2)
        self.assertEqual(self.etat(self.p.s.a)["A\\Mushishi - 07.mkv"], "sur")

    def test_dossiers_ignores(self):
        self.creer("Garder/Mushishi - 05.mkv", "Garder/Fond/Mushishi - 06.mkv", "Vrac/Mushishi - 07.mkv", "Vrac/Mushishi - 05.mkv", ".vscode/x.mkv")
        os.makedirs(self.d / "Garder" / "Vide")
        self.p = pont.Pont(self.session(), lambda *a, **k: None)
        self.demander("dossiers", [str(self.d)])
        self.assertEqual([(x["nom"], x["ignore"], x["contient"]) for x in self.demander("sous_dossiers", str(self.d))], [("Garder", False, False), ("Vrac", False, False)])
        self.assertEqual(self.demander("ignorer", self.p_("Garder/Fond"), True)[0]["ignores"], [self.p_("Garder/Fond")])
        self.assertEqual([(x["nom"], x["ignore"], x["contient"]) for x in self.demander("sous_dossiers", str(self.d))], [("Garder", False, True), ("Vrac", False, False)])
        self.assertEqual(self.demander("ignorer", self.p_("garder"), True)[0]["ignores"], [self.p_("garder")])      # il contient l'autre
        r = self.demander("analyser")
        self.assertEqual((r["doublons"], r["laisses"], r["prets"]), (0, 3, 2))
        self.assertEqual([x["raison"] for x in self.demander("laisses")][0], "Dossier ignoré à votre demande.")
        self.assertEqual(self.demander("laisses", "")["total"], 3)
        avant = self.photo()
        self.demander("ranger")
        apres = self.photo()
        for i in (0, 1):                                                      # fichiers, puis dossiers : le vide reste aussi
            self.assertEqual({x for x in avant[i] if x.startswith("Garder")}, {x for x in apres[i] if x.startswith("Garder")})
        self.assertIn("Mushishi\\Saison 01\\Mushishi - S01E07.mkv", apres[0])
        self.assertEqual(self.demander("ignorer", self.p_("Garder"), False)[0]["ignores"], [])
        self.assertIn("contenu dans", self.refuse("ignorer", str(self.d), True))
        self.assertIn("contenu dans", self.refuse("ignorer", os.path.dirname(str(self.d)), True))

    def test_choisir_un_dossier_ignore(self):
        """Le choisir lui-même l'emporte : on ne l'ignore que vu depuis un dossier plus grand."""
        self.creer("Garder/Mushishi - 05.mkv")
        a = self.analyser(reglages={**REGLAGES, "ignores": [str(self.d / "Garder")]})
        self.assertEqual(a.elements[0].etat, "ignore")
        a = analyse.analyser(self.d / "Garder", BASE, reglages={**REGLAGES, "ignores": [str(self.d / "Garder")]})
        self.assertEqual(a.elements[0].etat, "sur")

    def test_place_dans_un_dossier_ignore(self):
        """Rien n'entre dans un dossier ignoré sans un oui."""
        self.creer("Mushishi/Saison 01/Mushishi - S01E05.mkv", "Vrac/Mushishi - 06.mkv", "Vrac/Mushishi - 06.srt")
        self.p = pont.Pont(self.session(), lambda *a, **k: None)
        self.demander("dossiers", [str(self.d)])
        self.demander("ignorer", self.p_("Mushishi"), True)
        r = self.demander("analyser")
        self.assertEqual((r["prets"], r["questions"]), (0, 1))
        q = self.demander("questions")[0]
        self.assertIn("ignoré", q["raison"])
        r = self.demander("repondre", q["id"], "oui")
        self.assertEqual((r["prets"], r["questions"]), (2, 0))

    def test_affichages(self):
        self.creer("Mushishi - 05.mkv")
        self.p = pont.Pont(self.session(), lambda *a, **k: None)
        self.assertEqual(self.demander("etat")["affichages"], dict(etagere="etagere", questions="toutes", doublons="cote", laisses="raison"))
        self.demander("affichage", "doublons", "tableau")
        self.demander("affichage", "etagere", "cartes")
        self.assertEqual(self.demander("etat")["affichages"], dict(etagere="cartes", questions="toutes", doublons="tableau", laisses="raison"))
        self.assertIn("inconnu", self.refuse("affichage", "doublons", "autre"))
        page = (Path(pont.__file__).parent.parent / "donnees" / "page.html").read_text(encoding="utf-8")
        vues = page[page.index("const VUES="):].split("\n")[0]
        for k, l in pont.AFFICHAGES.items():                                  # la page propose les mêmes, dans le même ordre
            self.assertEqual(tuple(re.findall(r'\["(\w+)","', vues[vues.index(k + ":[["):].split("]]")[0])), l)

    def p_(self, rel):
        return str(self.d / rel).replace("/", "\\")


class OuRanger(Disque):
    """Où vont les fichiers : dossier mère, racine du disque, ou dossier désigné."""
    ouvrir, demander, session, refuse = LePont.ouvrir, LePont.demander, UneSession.session, LePont.refuse
    HIVER = ("HIVER 2024\\Mushishi\\Mushishi - 01.mkv", "HIVER 2024\\Nouveau dossier\\Mushishi - 02.mkv", "HIVER 2024\\VU\\Frieren\\Frieren - 03 VOSTFR.mkv",
             "HIVER 2024\\VU\\Frieren\\Frieren - 03 VOSTFR.srt", "HIVER 2024\\One Piece\\One Piece - 1100.mkv")

    def setUp(self):
        Disque.setUp(self)
        self.disques = {str(self.d)}
        m = mock.patch.object(lieux, "est_disque", lambda r: str(r) in self.disques)
        m.start()
        self.addCleanup(m.stop)

    def lancer(self, a):
        x = execution.Execution.creer(a.racines, analyse.operations(a), True, sorted(a.gardes))
        x.appliquer()
        self.assertEqual((x.etat, x.erreurs), ("terminé", {}))
        return x

    def tetes(self, a):
        """{nom du fichier: ce qui précède le dossier de la série}"""
        return {e.nom: e.mere for e in a.elements if e.dest and e.role == "video"}

    def test_vrai_disque(self):
        mock.patch.stopall()
        for p, r in (("D:\\", True), ("D:", True), ("D:\\HIVER 2024", False), ("\\\\serveur\\partage\\", True), ("\\\\serveur\\partage\\x", False)):
            self.assertEqual(lieux.est_disque(p), r, p)

    def test_reste_dans_le_dossier_mere(self):
        self.creer(*self.HIVER)
        avant = self.photo()
        x = self.lancer(self.analyser())
        f, ds = self.photo()
        self.assertEqual(set(f), {"HIVER 2024\\" + p for p in (
            "Mushishi\\Saison 01\\Mushishi - S01E01.mkv", "Mushishi\\Saison 01\\Mushishi - S01E02.mkv", "One Piece\\Saison 01\\One Piece - S01E1100.mkv",
            "Sousou no Frieren\\Saison 01\\Sousou no Frieren - S01E03.mkv", "Sousou no Frieren\\Saison 01\\Sousou no Frieren - S01E03.srt")})
        self.assertFalse({d for d in ds if "Nouveau dossier" in d or "VU" in d})          # fourre-tout vidés, puis retirés
        a = self.analyser()                                                                  # deuxième passage : rien à faire
        self.assertEqual([e.cle for e in a.elements if e.etat != analyse.EN_PLACE], [])
        self.assertEqual(analyse.operations(a), [])
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)

    def test_comme_le_dossier_choisi(self):
        """Choisir le disque ou choisir le dossier mère donne le même rangement."""
        self.creer(*self.HIVER)
        a, b = self.analyser(), analyse.analyser(self.d / "HIVER 2024", BASE)
        plein = lambda a: {e.cle: (e.etat, analyse.joindre(a.racines[e.vers], e.dest)) for e in a.elements}
        self.assertEqual(plein(a), plein(b))

    def test_racine_et_dossier_choisi(self):
        self.creer(*self.HIVER)
        self.assertEqual(set(self.tetes(self.analyser(reglages={"lieu": "racine"})).values()), {""})
        self.disques.clear()                                                                 # un dossier choisi : tout y reste, comme avant
        for lieu in ("auto", "racine"):
            self.assertEqual(set(self.tetes(self.analyser(reglages={"lieu": lieu})).values()), {""})

    def test_serie_eparpillee(self):
        """Réunie dans le dossier mère où elle a le plus d'épisodes ; les fourre-tout ne comptent pas."""
        self.creer("ETE 2025\\Mushishi\\Mushishi - 01.mkv", "ETE 2025\\Mushishi\\Mushishi - 02.mkv", "HIVER 2024\\Mushishi\\Mushishi - 03.mkv", "HIVER 2024\\Frieren\\Frieren - 01.mkv",
                   "Nouveau dossier (2)\\Mushishi - 04.mkv", "Nouveau dossier (2)\\Mushishi - 05.mkv", "Nouveau dossier (2)\\Mushishi - 06.mkv", "Mushishi - 07.mkv",
                   "Nouveau dossier (2)\\Bleach - 01.mkv", "Berserk - 02.mkv")
        t = self.tetes(self.analyser())
        self.assertEqual({t[f"Mushishi - 0{n}.mkv"] for n in range(1, 8)}, {"ETE 2025"})
        self.assertEqual((t["Frieren - 01.mkv"], t["Bleach - 01.mkv"], t["Berserk - 02.mkv"]), ("HIVER 2024", "", ""))

    def test_ce_qui_n_est_pas_une_mere(self):
        """Dossier d'une seule série, pack, saison, catégorie : ils ne gardent pas la série à l'intérieur d'eux-mêmes."""
        self.creer("Mushishi\\Saison 1\\Mushishi - 01.mkv", "Mushishi\\Saison 2\\Mushishi S2 - 01.mkv", "Films\\Akira (1988).mkv", "Films\\Paprika (2006).mkv",
                   "HIVER 2024\\Frieren\\Frieren - 01.mkv", "Vidéos\\Bleach\\Bleach - 01.mkv")
        t = self.tetes(self.analyser())
        self.assertEqual((t["Mushishi - 01.mkv"], t["Mushishi S2 - 01.mkv"], t["Akira (1988).mkv"], t["Paprika (2006).mkv"]), ("",) * 4)
        self.assertEqual((t["Frieren - 01.mkv"], t["Bleach - 01.mkv"]), ("HIVER 2024", "Vidéos"))
        d = self.dest(self.analyser())
        self.assertTrue(d["Films\\Akira (1988).mkv"].startswith("Films\\"), d)

    def test_mere_videe_gardee(self):
        """Un dossier mère que le tri vide n'est pas retiré."""
        self.creer("ETE 2025\\Mushishi\\Mushishi - 01.mkv", "HIVER 2024\\Mushishi\\Mushishi - 02.mkv", "HIVER 2024\\Mushishi\\Mushishi - 03.mkv")
        avant = self.photo()
        x = self.lancer(self.analyser())
        f, ds = self.photo()
        self.assertTrue(all(p.startswith("HIVER 2024\\Mushishi\\") for p in f), f)
        self.assertIn("ETE 2025", ds)
        self.assertNotIn("ETE 2025\\Mushishi", ds)
        execution.Execution(x.rep).annuler()
        self.assertEqual(self.photo(), avant)

    def test_doublon_ecarte_reste_pres(self):
        r = self.ouvrir("HIVER 2024/Mushishi/Mushishi - 05 [1080p].mkv", "HIVER 2024/VU/Mushishi - 05 [720p].mkv", "HIVER 2024/Frieren/Frieren - 01.mkv")
        self.assertEqual((r["doublons"], r["disque"], r["lieu"], [x["chemin"] for x in r["lieux"]]), (1, True, "auto", [str(self.d / "HIVER 2024")]))
        self.demander("versions", None, None, "ecarter")
        d = self.dest(self.p.s.a)["HIVER 2024\\VU\\Mushishi - 05 [720p].mkv"]
        self.assertTrue(d.startswith("HIVER 2024\\_Doublons\\"), d)
        self.assertEqual([x["chemin"] for x in self.demander("resume")["lieux"]], [str(self.d / "HIVER 2024")])
        x = self.p.s.preparer()
        x.appliquer()
        self.assertEqual((x.etat, x.erreurs, x.plan["lieu"]), ("terminé", {}, str(self.d / "HIVER 2024")))
        self.assertEqual(self.p.s.a.gardes, {str(self.d / "HIVER 2024")})

    def test_choix_dans_la_page(self):
        r = self.ouvrir(*self.HIVER)
        self.assertEqual([x["chemin"] for x in r["lieux"]], [str(self.d / "HIVER 2024")])
        r = self.demander("lieu", "racine")
        self.assertEqual((r["lieu"], [x["chemin"].rstrip("\\") for x in r["lieux"]]), ("racine", [str(self.d)]))
        self.assertEqual(self.p.s.mem.reglages()["lieu"], "racine")
        os.mkdir(self.d / "Rangé")
        r = self.demander("lieu", "choisi", str(self.d / "Rangé"))
        self.assertEqual((r["lieu"], [x["chemin"] for x in r["lieux"]]), ("choisi", [str(self.d / "Rangé")]))
        self.assertEqual(self.p.s.mem.reglages()["lieu"], "racine")                       # un dossier désigné ne vaut que pour cette analyse
        self.assertEqual(self.demander("actualiser")["lieu"], "choisi")                    # la relecture le garde
        self.assertEqual(self.demander("lieu", "auto")["lieu"], "auto")
        self.assertIn("accessible", self.refuse("lieu", "choisi", str(self.d / "absent")))
        self.assertIn("Windows", self.refuse("lieu", "choisi", os.environ["SystemRoot"]))
        os.mkdir(self.d / "_Doublons")
        self.assertIn("de côté", self.refuse("lieu", "choisi", str(self.d / "_Doublons")))
        self.assertIn("inconnu", self.refuse("lieu", "ailleurs"))
        self.assertEqual(self.demander("resume")["lieu"], "auto")

    def dehors(self, *noms):
        """Un dossier d'arrivée en dehors du dossier choisi."""
        self.choisi, self.dehors_ = self.d / "source", self.d / "arrivee"
        self.creer(*("source\\" + n for n in noms))
        os.makedirs(self.dehors_, exist_ok=True)
        s = self.session()
        s.analyser([str(self.choisi)])
        return s

    def test_dossier_exterieur(self):
        s = self.dehors("Mushishi - 01.mkv", "Mushishi - 02.mkv", "notes.xyz")
        self.creer("arrivee\\Mushishi\\Saison 01\\Mushishi - S01E02.mkv", contenu=b"deja la")
        avant = self.photo()
        s.viser(str(self.dehors_))
        a = s.a
        self.assertEqual({e.nom: e.etat for e in a.elements}["Mushishi - 02.mkv"], analyse.VERIFIER)
        x = s.preparer()
        x.appliquer()
        self.assertEqual((x.etat, x.erreurs), ("terminé", {}))
        f = self.photo()[0]
        self.assertEqual(f["arrivee\\Mushishi\\Saison 01\\Mushishi - S01E02.mkv"][0], b"deja la")      # jamais écrasé
        self.assertIn("arrivee\\Mushishi\\Saison 01\\Mushishi - S01E01.mkv", f)
        self.assertIn("source\\Mushishi - 02.mkv", f)
        self.assertEqual(execution.Execution(x.rep).annuler(), "annulé")
        self.assertEqual(self.photo(), avant)
        s.viser("")
        self.assertEqual((len(s.a.racines), len(s.a.ignores), s.a.cible), (1, 1, None))
        self.assertEqual({e.vers for e in s.a.elements}, {0})
        s.viser(str(self.dehors_))
        s.analyser([str(self.d / "source"), str(self.dehors_)])                             # autres dossiers choisis : le choix est oublié
        self.assertEqual((s.arrivee, s.a.cible), ("", None))

    def test_dossier_exterieur_trop_petit(self):
        s = self.dehors("Mushishi - 01.mkv", "Frieren - 01.mkv")
        vol, esp = disques.volume, disques.espace
        ici = str(self.dehors_).lower()
        with mock.patch.object(disques, "volume", lambda p: "B" if str(p).lower().startswith(ici) else "A"), \
             mock.patch.object(disques, "espace", lambda p: (0, 1000 << 30) if str(p).lower().startswith(ici) else esp(p)):
            s.viser(str(self.dehors_))
        self.assertEqual({e.etat for e in s.a.elements}, {analyse.IGNORE})
        self.assertIn("Il manque", s.a.conseils[0])
        self.assertEqual(analyse.operations(s.a), [])

    def test_deux_disques(self):
        """Réunie sur le disque le plus libre, dans le même dossier mère s'il y existe."""
        E, F = str(self.d / "E"), str(self.d / "F")
        self.disques = {E, F}
        libre = {E: 50 << 30, F: 500 << 30}
        chez = lambda p: next((r for r in (E, F) if str(p).lower().startswith(r.lower())), str(p))
        self.creer("E\\HIVER 2024\\Mushishi\\Mushishi - 01.mkv", "E\\HIVER 2024\\Mushishi\\Mushishi - 02.mkv", "F\\sac\\Mushishi - 03.mkv", "F\\HIVER 2024\\Frieren\\Frieren - 01.mkv",
                   "E\\ETE 2025\\Bleach\\Bleach - 01.mkv", "F\\Bleach - 02.mkv")
        with mock.patch.object(disques, "volume", chez), mock.patch.object(disques, "espace", lambda p: (libre[chez(p)], 1000 << 30)):
            a = analyse.analyser([E, F], BASE)
            d = {e.nom: (a.racines[e.vers], e.mere) for e in a.elements}
            self.assertEqual({d[f"Mushishi - 0{n}.mkv"] for n in (1, 2, 3)}, {(F, "HIVER 2024")})
            self.assertEqual({d[f"Bleach - 0{n}.mkv"] for n in (1, 2)}, {(F, "")})          # ETE 2025 n'existe pas sur F


if __name__ == "__main__":
    unittest.main()
