"""Fabrique des noms de fichiers étiquetés à partir des vrais titres de la base.

    python outils/generer_exemples.py donnees/titres.xz dossier_sortie [nombre]

Écrit exemples.txt (90 % des séries), validation.txt (10 % des séries, jamais vues à
l'entraînement) et paires.txt (noms d'une même série, pour l'arbitre).
"""
import lzma, random, re, sys, zlib
from pathlib import Path

R = random.Random(2026)
c = R.choice
QUAL = "480p 540p 720p 1080p 1080p 1080p 1080p 2160p 4K 1080P 720P 1080i 576p".split()
SRC = "CR ADN AMZN NF DSNP HIDIVE BILI Baha iT HMAX ATVP HULU PMTP VRV KissAsian VIKI OVEIL".split()
WEB = "WEB-DL WEBRip WEBRiP WEB WEBDL WebRip Webrip BDRip BDRiP BluRay BD BDrip DVDRip HDTV TVRip HDRip HDLight Blu-ray BDRemux".split()
VID = "x264 x265 H.264 H.265 HEVC AVC AV1 H264 H265 h264 XviD VP9 10bit HEVC.10bit x265.10bit Hi10P 8bits DV HDR HDR10Plus HDR10 DoVi SDR".split()
AUD = "AAC AAC2.0 DDP5.1 DDP2.0 EAC3 E-AC-3 AC3 AC-3 FLAC Opus DTS DDP5.1.Atmos TrueHD.7.1 AAC.2.0 MP3 DD5.1 DTS-HD.MA.5.1".split()
LANG = "MULTi VOSTFR SUBFRENCH FRENCH VF VFF VFQ VFI TRUEFRENCH MULTI DUAL JPN CMN ZHO KOR VO VOSTA ENG ITA MULTi.VFF Multi vostfr vf FANSUB MSubs ENGLISH GERMAN SPANISH JAPANESE KOREAN CHINESE HINDI RUSSIAN POLISH TURKISH NORDiC LATINO iTALiAN DUTCH PORTUGUESE".split()
FLAG = "REPACK PROPER UNCENSORED FiNAL FINAL AD V2 iNTERNAL COMPLETE UNRATED EXTENDED REMASTERED LIMITED REAL Light CUSTOM READNFO HYBRID OAR WS".split()
CROCH = ["Multi-Subs", "MultiSub", "Dual-Audio", "Dual Audio", "Multi Subs", "HEVC x265 10bit", "V2", "HEVC", "English Subbed", "Multiple Subtitle",
         "BD 720p", "BD 1080p", "VOSTFR", "UNCENSORED", "Batch", "10bit", "FLAC", "CHS", "CHT", "Baha", "WEB-DL", "AAC AVC", "简繁内封", "FR", "ENG SUB", "Eng Sub", "Hi10", "x264", "Weekly"]
GRP = ("DKB Erai-raws SubsPlease Judas ASW HorribleSubs EMBER Trix Ironclad geckyzz Tsundere-Raws T3KASHi KAF VARYG ToonsHub NOTAG Amen BYOR ElPanda "
       "Zephiris-Fansub Dekinai GundamGuy MidnightSubbers BATGirl BYNDR N1H4L KitaujiSub WeisenSubs ANi FLUX NTb Vodes LostYears Commie UTW FFF Coalgirls "
       "Doki GJM Kametsu Yameii SCY Cleo Anime-Time NanDesuKa EVO RARBG YIFY SPARKS FQT Slay3R Kitsune SMURF CAKES playWEB Moe-Raws Golumpa Beatrice-Raws "
       "VCB-Studio Nekomoe Lilith-Raws LoliHouse Ohys-Raws Leopard-Raws PuyaSubs Hatsuyuki DameDesuYo Chihiro BlueLobster AnimeRG Fansub-Resistance SR-71 Kaerizaki-Fansub Wawacity".split())
SITES = ["KissAsian", "Dramacool", "MyAsianTV", "ADKami", "Gogoanime", "DramaNice", "VoirAnime", "Anime-Sama", "9anime", "Viki", "Streaming", "ViewAsian",
         "Neko-sama", "KissAnime", "AnimeUltime", "DailyMotion", "YouTube", "www.example.com", "Wawacity", "Zone-Telechargement", "AsianLoad", "HiAnime", "DramaFire"]
ORD = {1: "1st", 2: "2nd", 3: "3rd"}
MOTORD = "First Second Third Fourth Fifth Sixth".split()
ROM = " I II III IV V VI VII VIII".split(" ")
MARQUE = re.compile(r"\b(season|saison|ovas?|oavs?|oad|movies?|films?|gekijouban|part|partie|cour|episodes?|ep|specials?|s\d+|final|ona)\b|第|期", re.I)
INTERDIT = re.compile(r'[<>"|?*/\\]')


def charger(f):
    return [l.split("\t") for l in lzma.open(f, "rt", encoding="utf-8").read().split("\n")]


def groupe():
    if R.random() < .7:
        return c(GRP)
    m = "".join(c(["ka", "to", "zen", "ra", "su", "bi", "lo", "x", "Ne", "Dra", "vi", "mo", "th", "er", "an"]) for _ in range(R.randint(2, 4)))
    m = c([m, m.upper(), m.capitalize(), m.capitalize() + c(["-Subs", "-Raws", "Subs", "-Fansub", " Fansub", "Raws", "-Team", str(R.randint(1, 99))])])
    return m


def crc():
    return "%08X" % R.getrandbits(32)


class Nom:
    """Suite de morceaux (étiquette, texte)."""
    def __init__(self): self.m = []
    def a(self, e, t):
        if t: self.m.append((e, t))
        return self
    def ligne(self): return "\t".join(e + t for e, t in self.m)


def propre(t):
    t = t.replace("\t", " ")
    if "½" in t: t = t.replace("½", c(["1-2", "1 2", " 1-2", "½"])).replace("  ", " ")
    x = R.random()
    if ":" in t:
        t = re.sub(r"\s*:\s*", c([" - ", " - ", " ", ", ", "- ", "_ "]), t)
    t = INTERDIT.sub(c(["", "", "_"]), t)
    if x < .30: t = re.sub(r"['’!,.]", "", t)
    if R.random() < .05: t = t.replace("-", " ")
    x = R.random()
    if x < .06: t = t.upper()
    elif x < .10: t = t.lower()
    elif x < .16: t = " ".join(w[:1].upper() + w[1:] for w in t.split(" "))
    return re.sub(r"\s+", " ", t).strip(" .-") or "Titre"


def abrege(t):
    if R.random() < .02: return t + c([" The Final Season", " Final Season", " - Final Season", ": The Final Season".replace(":", "")])
    w = t.split(" ")
    if len(w) >= 4 and R.random() < .10:
        return " ".join(w[: R.randint(2, max(2, min(4, len(w) - 1)))]).strip(" -,")
    return t


def ep_txt(e, larg=2):
    return str(e).zfill(3 if R.random() < .06 else larg)


def episode():
    x = R.random()
    return R.randint(1, 13) if x < .6 else R.randint(1, 28) if x < .9 else R.randint(29, 199) if x < .98 else R.randint(200, 1180)


def saison():
    x = R.random()
    return 1 if x < .62 else 2 if x < .8 else 3 if x < .9 else R.randint(4, 7) if x < .97 else R.choice([0, 0, 8, 9, 10, 12, 15])


def titre_ep(ctx):
    t = propre(c(ctx["ep"]))
    w = t.split(" ")
    if len(w) > 7: w = w[: R.randint(2, 7)]
    t = " ".join(w).strip(" -,")
    if R.random() < .05: t += c([" Part 1", " Partie 2", " Pt 2", " 2", " _ Partie 1"])
    return t


def tech(n, sep, fin=True):
    """Fin technique « 1080p.CR.WEB-DL.AAC2.0.H.264-VARYG »."""
    p = []
    if R.random() < .55: p.append(c(LANG))
    if R.random() < .20: p.append(c(FLAG))
    if R.random() < .92: p.append(c(QUAL))
    if R.random() < .15: p.append(c(FLAG))
    if R.random() < .6: p.append(c(SRC))
    if R.random() < .9: p.append(c(WEB))
    if R.random() < .15: p.append(c(LANG))
    if R.random() < .7: p.append(c(AUD))
    if R.random() < .9: p.append(c(VID))
    if R.random() < .1: p.append(c(VID))
    if R.random() < .15: p.append(c(["MSubs", "ESub", "Multi-Subs"]))
    if R.random() < .15: R.shuffle(p)
    t = sep.join(p)
    if sep == " " and R.random() < .7: t = re.sub(r"\.(?=[A-Za-z])", " ", t) if R.random() < .5 else t
    if fin and R.random() < .92:
        t += c(["-", "-", "-", " -", "."]) + groupe()
        if R.random() < .15: t += " (" + c(SRC) + ")"
        if R.random() < .05: t += "[" + crc() + "]"
    n.a("O", t)


def crochets(n, colle=False):
    p = []
    if R.random() < .5:
        p.append(" ".join([c(QUAL), c(SRC), c(WEB), c(["HEVC", "AVC", "AV1"]), c(["AAC", "EAC3", "FLAC"])][:R.choice([1, 3, 5, 5, 5])]))
    elif R.random() < .9:
        p.append(c(QUAL))
        if R.random() < .1: p.append("V2")
        if R.random() < .7: p.append("HEVC x265 10bit")
    p += [c(CROCH) for _ in range(R.choice([0, 1, 1, 1, 2, 3]))]
    if R.random() < .75: p.append(crc())
    s = c(["", "", " "])
    o, f = c([("[", "]"), ("[", "]"), ("[", "]"), ("(", ")")])
    t = s.join(o + x + f for x in p)
    if t and R.random() < .02: t = t.replace("]", "", 1)
    n.a("O", ("" if colle else " ") + t if t else "")


def marque_saison(n, s, sep=" "):
    x = R.random()
    if x < .03: n.a("O", c([sep, " - "]) + c(["Livre", "Book", "Volume", "Chapter"]) + sep).a("S", c([str(s), ROM[min(s, 8)] if s else "0"])); return
    if x < .28: n.a("O", sep).a("S", str(s)).a("O", ORD.get(s, f"{s}th")[len(str(s)):] + sep + c(["Season", "Season", "season", "SEASON"]))
    elif x < .46: n.a("O", sep + c(["Season", "Season", "Saison", "season"]) + sep).a("S", c([str(s), str(s), ep_txt(s)]))
    elif x < .68: n.a("O", sep + "S").a("S", c([str(s), str(s), ep_txt(s)]))
    elif x < .82 and 2 <= s <= 7: n.a("O", sep).a("S", ROM[s])
    elif x < .90 and 1 <= s <= 6: n.a("O", sep).a("S", MOTORD[s - 1]).a("O", sep + "Season")
    elif s >= 2: n.a("O", sep).a("S", str(s))
    else: n.a("O", sep + "S").a("S", str(s))
    if R.random() < .08: n.a("O", sep + c(["Part", "Cour", "Partie"]) + sep).a("P", str(R.randint(1, 3)))


def version(n):
    if R.random() < .05: n.a("O", c(["v", "v", "V"]) + str(R.randint(2, 3)))


def titre(ctx, court=True):
    t = c(ctx["noms"])
    t = propre(t)
    if ctx["deux"] and R.random() < .06: t = propre(c(ctx["noms"])) + " " + t       # deux titres accolés
    return abrege(t) if court else t


def fansub(ctx):
    n = Nom().a("O", "[" + groupe() + "]" + c([" ", " ", " ", " ", "_", ""]))
    if R.random() < .06: n.a("O", c(["[", "(", ""]) + c(["Fansub", "FR", "VOSTFR", "v0"]) + "] ")
    n.a("T", titre(ctx))
    an = R.random() < .07
    if an: n.a("O", " (").a("Y", str(R.randint(1980, 2027))).a("O", ")")
    s = saison()
    x = R.random()
    if x < .42:                                          # « - S01E07 »
        n.a("O", c([" - ", " - ", "  - ", " -  ", " "]) + c(["S", "S", "S", "s"])).a("S", ep_txt(s)).a("O", c(["E", "E", "e"])).a("E", ep_txt(episode()))
        version(n)
    elif x < .90:
        if s > 1 or R.random() < .04: marque_saison(n, max(1, s))
        e = ep_txt(episode()) + (".5" if R.random() < .02 else "")
        y = R.random()
        if y < .04: n.a("O", " - ").a("K", c(["OVA", "OAD", "Special", "SP", "OAV", "ONA"]))
        elif y < .07: n.a("O", " - ").a("K", c(["OVA", "OAD", "Special", "SP", "OAV", "Movie"])).a("O", c([" ", "", " - "])).a("E", str(R.randint(1, 5)))
        else:
            n.a("O", c([" - ", " - ", " - ", " - ", " ", " - E", " - Ep ", " - Episode "])).a("E", e); version(n)
            if R.random() < .05: n.a("O", " (").a("K", c(["OVA", "OAD", "Special", "OAV"])).a("O", ")")
            elif R.random() < .05: n.a("O", " (" + c(["KA", "CA", "JA", "END", "Fin", "FIN", "VF", "Uncensored"]) + ")")
            elif R.random() < .04: n.a("O", c([" END", " FIN", " Fin"]))
    else:                                                # film
        if R.random() < .4: n.a("O", " - " if R.random() < .5 else " ").a("K", c(["Movie", "The Movie", "Film", "Gekijouban", "Special"]))
        n.a("O", c(["", " -"]))
        if R.random() < .4: n.a("O", " [" + c(QUAL) + "][BD][HEVC x265 10bit]["  ).a("K", "Movie").a("O", "][" + crc() + "]"); return n
    if R.random() < .06: n.a("O", " - ").a("N", titre_ep(ctx))
    if R.random() < .88: crochets(n)
    if R.random() < .02: n.a("O", "_1")
    return n


def scene(ctx):
    sep = c([".", ".", ".", " ", " ", "_"])
    n = Nom(); t = titre(ctx, court=False)
    if sep != " ":
        t = re.sub(r"[ ]*[-–][ ]+|[ ]+", sep, re.sub(r"[,!'’:]", "", t)); t = re.sub(r"([._])\1+", r"\1", t)
    if R.random() < .03: n.a("O", "[" + c(["www.site.com", groupe()]) + "]" + c([" ", sep, " - "]))
    n.a("T", t)
    if R.random() < .16:
        y = str(R.randint(1985, 2027)); n.a("O", sep + ("(" if (p := R.random() < .45) else "")).a("Y", y).a("O", ")" if p else "")
    if R.random() < .05: n.a("O", sep + c(["(Mini Episodes)", "UNCENSORED", "Mini", "(TV)", "MULTi"]))
    s, e = saison(), episode(); x = R.random()
    if x < .82:
        n.a("O", sep + c(["S", "S", "S", "s"])).a("S", ep_txt(s)).a("O", c(["", "", "", "", ".", " "]) + c(["E", "E", "e"])).a("E", ep_txt(e))
        if R.random() < .04: n.a("O", c(["E", "-E", "-", "e"]) + ep_txt(e + 1))
    elif x < .90: n.a("O", sep + "E").a("E", ep_txt(e))
    elif x < .94: n.a("O", sep).a("S", str(s)).a("O", "x").a("E", ep_txt(e))
    elif x < .97: n.a("O", sep).a("K", c(["Special", "OVA", "OAV", "SP"])).a("O", sep).a("E", ep_txt(R.randint(1, 9)))
    else: marque_saison(n, max(1, s), sep); n.a("O", sep + c(["E", "Episode" + sep, "Ep"])).a("E", ep_txt(e))
    version(n)
    if R.random() < .35:
        te = titre_ep(ctx)
        if sep != " ": te = re.sub(r"[ ]+", sep, re.sub(r"[,!'’:]", "", te))
        if R.random() < .1: te = te.upper()
        n.a("O", c([sep, sep, sep, " - "])).a("N", te)
    n.a("O", sep); tech(n, sep)
    if R.random() < .03: n.a("O", "_" + c(["1", "track10_[gre]", "track3_[eng]", "track16_[fre]"]))
    if R.random() < .02: n.a("O", "." + c(["fr", "en", "fre", "eng", "FR", "forced"]))
    return n


def film(ctx):
    sep = c([".", ".", " ", " "]); n = Nom()
    if R.random() < .04: n.a("O", c(["Sous titres FR - ", "Sous-titres - ", "Film - ", "Subs "]))
    t = titre(ctx, court=False)
    if sep == ".": t = re.sub(r"[ ]*[-–][ ]+|[ ]+", ".", re.sub(r"[,!'’:]", "", t))
    n.a("T", t); x = R.random()
    if x < .7: p = R.random() < .5; n.a("O", sep + ("(" if p else "")).a("Y", str(R.randint(1960, 2027))).a("O", ")" if p else "")
    elif x < .8: n.a("O", c([sep, " - "])).a("K", c(["Movie", "Film", "The Movie", "Le Film"]))
    if R.random() < .08: n.a("O", " - ").a("K", "Film").a("O", " ").a("E", ep_txt(R.randint(1, 9)))
    if R.random() < .05: n.a("O", sep + c(["CD1", "CD2", "DVD1", "Disc 1", "cd2"]))
    if R.random() < .85: n.a("O", c([sep, sep, sep, " - "])); tech(n, sep)
    elif R.random() < .3: n.a("O", c([" [1080p] [YTS.MX]", " [2160p] [4K] [WEB] [5.1] [YTS.MX]", " [BluRay] [720p] [YTS.AM]", " FRENCH", " Director's Cut"]))
    return n


def simple(ctx):
    n = Nom(); t = titre(ctx); s, e = max(1, saison()), episode(); x = R.random(); g = R.random() < .5
    fin = lambda: n.a("O", c(["", "", "", " VOSTFR", " vostfr", " VF", " 1080p", " HD", " - " + c(SITES), " END", " FIN", " English Sub", " Eng Sub - " + c(SITES), " vostfr - ADKami"]))
    if x < .22: n.a("T", t).a("O", c([" - ", " - ", " ", "_", " #"])).a("E", ep_txt(e)); version(n); fin()
    elif x < .36: n.a("T", t).a("O", c([" ", " - ", ", "]) + c(["Episode ", "episode ", "Épisode ", "Ep ", "ep", "EP", "Ep.", "Ep. ", "E", "eps "])).a("E", c([str(e), ep_txt(e)])); fin()
    elif x < .58:                                        # sites de streaming
        n.a("O", c(["Watch ", "Watch ", "Watch ", "Regarder ", "", "", "Voir ", "Watch online ", "Download "])).a("T", t)
        if R.random() < .2: p = R.random() < .6; n.a("O", " (" if p else " ").a("Y", str(R.randint(2000, 2027))).a("O", ")" if p else "")
        if R.random() < .25: n.a("O", c([" Season ", " Saison ", " S"])).a("S", str(s))
        n.a("O", c([" Episode ", " Episode ", " episode ", " Ep ", " Épisode ", " EP "])).a("E", c([str(e), ep_txt(e)]))
        n.a("O", c(["", "", " Finale", " Final", " FINAL", " END", " Part 1", " Last Episode", " Raw"]) + c([" English Sub", " Eng Sub", " English Subbed", " VOSTFR", " vostfr", " Engsub", " English SUB", " en streaming", " VF HD", " Sub Español", " Online", ""])
             + c([" - ", " - ", " | ".replace("|", "-"), " at ", " ", " on ", " _ "]) + c(SITES))
    elif x < .66: n.a("T", t).a("O", c([" ", " - ", "."])).a("S", str(s)).a("O", "x").a("E", ep_txt(e)); (n.a("O", " - ").a("N", titre_ep(ctx)) if g else fin())
    elif x < .76: n.a("T", t).a("O", c([" - ", " "]) + "S").a("S", ep_txt(s)).a("O", "E").a("E", ep_txt(e)); (n.a("O", c([" - ", " "])).a("N", titre_ep(ctx)) if g else fin())
    elif x < .82: n.a("T", t).a("O", c([" - ", " "])).a("K", c(["OAV", "OVA", "Film", "Special", "ONA", "OAD", "Movie", "Spécial", "Bonus"])).a("O", c([" ", " - ", ""])).a("E", c(["1", "2", "3", "01", "02"])); fin()
    elif x < .87: marque_saison(n.a("T", t), s); n.a("O", c([" Episode ", " - ", " Ep ", " - Episode "])).a("E", ep_txt(e)); fin()
    elif x < .91: n.a("O", "[" + groupe() + "][").a("T", t).a("O", "][").a("E", ep_txt(e)).a("O", "]"); crochets(n, True)
    elif x < .94: n.a("E", ep_txt(e)).a("O", c([" - ", ". ", " "])).a("T", t); fin()
    elif x < .97: n.a("O", "S").a("S", ep_txt(s)).a("O", "E").a("E", ep_txt(e)).a("O", " - ").a("N", titre_ep(ctx))
    else: n.a("T", t).a("O", c([" 第", " - 第"])).a("E", ep_txt(e)).a("O", c(["話", "集", "话"])); fin()
    return n


def sans_titre(ctx):
    n = Nom(); s, e = max(1, saison()), episode(); x = R.random()
    if x < .3: n.a("E", ep_txt(e)); version(n)
    elif x < .6: n.a("O", c(["Episode ", "episode_", "Ep ", "E", "Épisode ", "EP", "ep"])).a("E", c([str(e), ep_txt(e)])); (n.a("O", " - ").a("N", titre_ep(ctx)) if R.random() < .2 else None)
    elif x < .8: n.a("O", "S").a("S", ep_txt(s)).a("O", "E").a("E", ep_txt(e)); (n.a("O", c([" - ", " "])).a("N", titre_ep(ctx)) if R.random() < .5 else None)
    elif x < .9: n.a("K", c(["OVA", "OAV", "Special", "Film"])).a("O", " ").a("E", str(R.randint(1, 5)))
    else: n.a("O", c(["video", "movie", "VID_2024", "output", "file", "Nouveau dossier", "Season ", "Saison ", "Films", "VU", "Downloads"]))
    if R.random() < .3: n.a("O", " "); tech(n, c([" ", "."]))
    return n


PRENOMS = ("Papa Maman Julie Marc Léa Tom Emma Lucas Chloé Hugo Paul Marie Anna John Sarah Mike Laura David Sophie Nina Karim Fatou Ali Inès Louis Alice Max Zoé Papy Mamie "
           "Grandma Dad Mom Kevin Aïcha Omar Rose Jules Théo Manon").split()
FETES = ("Anniversaire;Mariage;Baptême;Noël;Vacances;Week-end;Voyage;Soirée;Repas de famille;Spectacle;Fête de l'école;Concert;Match;Match de foot;Entraînement;Randonnée;Birthday;Wedding;"
         "Christmas;Holidays;Trip;Party;Graduation;Family dinner;Beach day;Road trip;Kermesse;Gala;Carnaval;Barbecue;Naissance;Remise des diplômes;Tournoi;Course;Répétition").split(";")
LIEUX = "Bretagne Paris Rome Italie Espagne Corse Lyon Marseille Douala Yaoundé Dakar Londres London Alps Alpes Tokyo Bali Maroc Lisbonne plage maison jardin école montagne beach home garden".split()
DIVERS = ("video;vidéo;output;export;export final;rush;intro;outro;test;essai;montage;projet;cutscene;loading;logo;splash;background;demo;démo;tutorial;tuto;soutenance;présentation;presentation;réunion;"
          "meeting;interview;clip;render;final;brouillon;draft;sequence;timeline;capture;sans titre;untitled;new video;ouverture cadeaux;gâteau;piscine;danse;chat;chien;cat;dog;bébé;baby steps").split(";")
COURS = ("Introduction;Installation;Setup;Welcome;Conclusion;Exercice;Exercices;Les variables;Les fonctions;Overview;Getting Started;What is a component;Theory;Practice;Quiz;Correction;Rappels;"
         "Grammaire;Vocabulaire;Les bases;Basics;Advanced topics;Summary;Your first project;Configuration;Échauffement;Pecs;Jambes;Cardio;Accords;Gammes").split(";")
CAMERA = "IMG_ VID_ MVI_ DSC_ DSC DSCN GOPR GH01 GX01 DJI_ PXL_ MOV_ VTS_01_ P100 CIMG REC_ CAM zoom_ GMT Snapchat- received_ RPReplay_Final lv_0_ InShot_".split()
ECRAN = ("Screen Recording ;Enregistrement de l'écran ;Screenrecorder-;Capture ;Screencast ;WhatsApp Video ;VID-;Bandicam ;OBS ;Replay ;Capture vidéo ;Video call ;Webcam ;").split(";")


def horodatage():
    a, m, j, h, mn, sec = R.randint(2005, 2027), R.randint(1, 12), R.randint(1, 28), R.randint(0, 23), R.randint(0, 59), R.randint(0, 59)
    return c([f"{a}{m:02}{j:02}_{h:02}{mn:02}{sec:02}", f"{a}-{m:02}-{j:02} {h:02}-{mn:02}-{sec:02}", f"{a}-{m:02}-{j:02} at {h:02}.{mn:02}.{sec:02}", f"{a}-{m:02}-{j:02} {h:02}{mn:02}{sec:02}",
              f"{a}{m:02}{j:02}-WA{R.randint(0, 40):04}", f"{j:02}-{m:02}-{a}", f"{a}-{m:02}-{j:02}-{h:02}-{mn:02}-{sec:02}", f"{a}{m:02}{j:02}_{h:02}{mn:02}{sec:02}{R.randint(0, 999):03}", f"{a}.{m:02}.{j:02} - {h:02}.{mn:02}"])


def personnel(ctx):
    """Vidéos qui ne sont ni une série ni un film : aucun titre à lire."""
    n = Nom(); x = R.random()
    if x < .22: n.a("O", c(CAMERA) + c([str(R.randint(0, 99999)).zfill(R.randint(3, 6)), horodatage(), str(R.getrandbits(40))]))
    elif x < .40: n.a("O", c(ECRAN) + horodatage())
    elif x < .72:
        m = [c(FETES)]
        if R.random() < .6: m.append(c(["", "de ", "chez ", "avec "]) + c(PRENOMS) + (c([" et ", " & ", " and "]) + c(PRENOMS) if R.random() < .3 else ""))
        if R.random() < .4: m.append(c(["", "à ", "in "]) + c(LIEUX))
        if R.random() < .6: m.append(c([str(R.randint(1995, 2027)), horodatage(), f"jour {R.randint(1, 9)}", f"partie {R.randint(1, 4)}", f"part {R.randint(1, 4)}", str(R.randint(1, 12)), f"({R.randint(1, 9)})"]))
        n.a("O", c([" ", " ", "_", " - "]).join(m))
    elif x < .86: n.a("O", c(DIVERS) + c(["", "", " ", "_", "-"]) + c(["", "", str(R.randint(1, 40)), f"{R.randint(1, 40):02}", "v2", "final", c(PRENOMS)]))
    else:
        n.a("O", c(["Leçon ", "Lesson ", "Cours ", "Chapitre ", "Module ", "Lecture ", "Jour ", "Day ", "Séance ", "TP ", "TD "]) + str(R.randint(1, 40)) + c(["", " - " + c(COURS), " " + c(COURS)]))
    return n


def numero_texte(ctx):
    """« 01 - Le Départ », « 003 What is JSX » : un numéro puis un titre d'épisode ou de leçon."""
    n = Nom()
    if R.random() < .3: n.a("O", "S").a("S", ep_txt(max(1, saison()))).a("O", "E")
    elif R.random() < .3: n.a("O", c(["Episode ", "E", "Ep ", "Épisode "]))
    n.a("E", c([ep_txt(episode()), str(R.randint(1, 60)), str(R.randint(1, 60)).zfill(3)])).a("O", c([" - ", " - ", ". ", " ", "_"]))
    return n.a("N", c(COURS) if R.random() < .4 else titre_ep(ctx))


def tome(ctx):
    """Mangas, BD et livres en plusieurs volumes."""
    n = Nom()
    if R.random() < .2: n.a("O", "[" + groupe() + "] ")
    n.a("T", titre(ctx, False)).a("O", c([" - ", " ", " ", ", ", "_"]) + c(["Tome ", "T", "T", "Vol. ", "Vol ", "Volume ", "v", "#", "Chapitre ", "Chapter ", "Ch.", "tome ", "n°"])).a("E", c([str(R.randint(1, 110)), ep_txt(R.randint(1, 110))]))
    if R.random() < .3: n.a("O", " - ").a("N", titre_ep(ctx))
    if R.random() < .3: n.a("O", " (").a("Y", str(R.randint(1970, 2027))).a("O", ")")
    if R.random() < .3: n.a("O", c([" (Digital)", " [FR]", " (danke-Empire)", " {HQ}", " [Scan]", " (Scan-FR)", " (c2c)"]))
    return n


def quotidien(ctx):
    n = Nom(); sep = c([".", ".", " "]); t = titre(ctx, False)
    if sep == ".": t = re.sub(r"[ ]*[-–][ ]+|[ ]+", ".", re.sub(r"[,!'’:]", "", t))
    d = c([".", "-"]) if sep == " " else "."
    n.a("T", t).a("O", c([sep, sep, " - "])).a("Y", str(R.randint(1998, 2027))).a("O", f"{d}{R.randint(1, 12):02}{d}{R.randint(1, 28):02}")
    if R.random() < .4: n.a("O", sep).a("N", re.sub(" ", sep, titre_ep(ctx)))
    if R.random() < .8: n.a("O", sep); tech(n, sep)
    return n


def invente(noms):
    """Titres sans lien avec la base : mots tirés au hasard, sigles, nombres."""
    x = R.random()
    if x < .08: return c([str(R.randint(10, 2400)), f"{R.randint(1, 9)}-{R.randint(1, 9)}-{R.randint(1, 9)}", ".".join(c("ABCDEFGHIJKLMNOPRSTUVW") for _ in range(R.randint(2, 7)))])
    w = [m for _ in range(3) for m in c(noms).split(" ") if re.fullmatch(r"[A-Za-zÀ-ÿ'’-]+", m)] or ["Dark"]
    t = " ".join(R.choice(w) for _ in range(R.choice([1, 1, 2, 2, 3, 3, 4, 5])))
    if R.random() < .3: t = c(["The ", "The ", "Le ", "La ", "Les ", "L'", "A ", "Mr ", "Dr "]) + t
    if R.random() < .06: t += c([" II", " III", " 2", " 3", " & Co", " Part Two", " Chapter 4"])
    return t


def dossier(ctx):
    x = R.random(); n = Nom()
    if R.random() < .12:
        n.a("O", c(["Season ", "Saison ", "Staffel ", "Temporada ", "Stagione ", "Livre ", "Book ", "S"])).a("S", c([str(k := R.randint(1, 12)), f"{k:02}", ROM[min(k, 8)]]))
        if R.random() < .2: n.a("O", " - ").a("N", titre_ep(ctx))
        return n
    if x < .35:
        n.a("T", titre(ctx))
        if R.random() < .5: marque_saison(n, max(1, saison()))
    elif x < .7:
        sep = c([".", " "]); t = titre(ctx, False)
        if sep == ".": t = re.sub(r"[ ]*[-–][ ]+|[ ]+", ".", re.sub(r"[,!'’:]", "", t))
        n.a("T", t).a("O", sep + "S").a("S", ep_txt(max(1, saison()))).a("O", sep)
        if R.random() < .1: n.a("O", "PART" + sep).a("P", c(["I", "II", "1", "2"])).a("O", sep)
        tech(n, sep)
    elif x < .85:
        n.a("O", "[" + groupe() + "] ").a("T", titre(ctx))
        if R.random() < .4: marque_saison(n, max(1, saison()))
        n.a("O", c([" - 01 ~ 12", " (01-24)", " [01-12]", " Batch", "", " - 01-13"])); crochets(n)
    else:
        n.a("T", titre(ctx)).a("O", " ("); a = R.randint(1985, 2020); n.a("Y", str(a)).a("O", c([")", f"-{a + 4})"])); crochets(n)
    return n


def principal(base, sortie, nb=300000):
    L = charger(base); sortie = Path(sortie); sortie.mkdir(parents=True, exist_ok=True)
    latin = re.compile(r"^[\x20-\u024f’‘“”–—…½×★☆♪♥]+$")
    ens = {"a": [], "v": []}; ep = []
    with open(sortie / "paires.txt", "w", encoding="utf-8", newline="\n") as f, \
            open(sortie / "paires_test.txt", "w", encoding="utf-8", newline="\n") as g:
        for i, l in enumerate(L):
            noms = list(dict.fromkeys(l[7:]))
            if len(noms) >= 4 and i % 10 == 0:           # un nom gardé pour le test
                g.write(f"{i}\t{noms.pop(R.randrange(1, len(noms)))}\n")
            for t in noms: f.write(f"{i}\t{t}\n")
    for i, l in enumerate(L):
        noms = [t for t in l[7:] if latin.match(t) and 2 <= len(t) < 130 and not MARQUE.search(t)]
        if l[1] and len(l[1].split()) <= 9: ep.append(l[1])
        if not noms: noms = [t for t in l[7:] if len(t) < 60][:3] if i % 6 == 0 else []
        if noms:
            pr = [t for t in (l[0], l[1], l[2]) if t and latin.match(t) and not MARQUE.search(t)]
            noms = (pr * (1 + len(noms) // 3) + noms)
            ens["v" if zlib.crc32(l[0].encode()) % 10 == 0 else "a"].append({"noms": noms, "deux": len(noms) > 2})
    for nom, cle, k in (("exemples.txt", "a", nb), ("validation.txt", "v", 6000)):
        with open(sortie / nom, "w", encoding="utf-8", newline="\n") as f:
            for _ in range(k):
                ctx = c(ens[cle]); ctx["ep"] = ep; x = R.random()
                if R.random() < .15: ctx = {"noms": [invente(c(ens[cle])["noms"] + ctx["noms"])], "deux": False, "ep": ep}
                n = (fansub if x < .31 else scene if x < .57 else film if x < .66 else simple if x < .78 else sans_titre if x < .81 else dossier if x < .88
                     else personnel if x < .94 else numero_texte if x < .96 else tome if x < .985 else quotidien)(ctx)
                f.write(n.ligne() + "\n")
    print(len(ens["a"]), "séries d'entraînement,", len(ens["v"]), "de validation")


if __name__ == "__main__":
    principal(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 300000)
