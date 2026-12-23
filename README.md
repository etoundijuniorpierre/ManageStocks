# Trieur

Range et renomme les fichiers d'un ou de plusieurs disques, avec une petite IA qui tourne sur l'ordinateur. Vos fichiers et leurs noms ne sont jamais envoyés sur Internet, sauf un titre que vous cherchez vous-même avec « Chercher sur Internet ».

## Ouvrir l'application

1. **[Téléchargez Trieur.zip](https://github.com/etoundijuniorpierre/ManageStocks/raw/refs/heads/main/livrable/Trieur.zip)** (8,4 Mo).
2. Décompressez toute l'archive : clic droit, puis **Extraire tout**.
3. Ouvrez `Trieur.exe`. Pas d'installation, et Python n'est pas nécessaire.

`Trieur.exe` a besoin du dossier `moteur` : gardez-les toujours ensemble.

- Il faut Windows 10 ou 11, en 64 bits. Tout le reste est dans le dossier, sauf WebView2, le composant de Microsoft qui affiche la fenêtre.
- WebView2 est déjà dans Windows 11 et dans presque tous les Windows 10. **S'il manque, Trieur l'installe tout seul** à la première ouverture : il télécharge l'installateur sur le site de Microsoft, vérifie sa signature et le lance. Il faut Internet cette fois-là, et quelques minutes.
- La première ouverture peut prendre jusqu'à une minute : l'antivirus examine un programme qu'il ne connaît pas. Ensuite, deux à trois secondes.
- Le programme n'est pas signé. Windows peut afficher « Windows a protégé votre ordinateur » : cliquez sur **Informations complémentaires**, puis **Exécuter quand même**. Pour la même raison, un antivirus peut le bloquer par erreur.
- Certains antivirus protègent des dossiers comme Documents contre les rançongiciels. Trieur ne peut alors rien y déplacer et vous le dit : vos fichiers restent intacts. Pour continuer, autorisez `Trieur.exe` dans cette protection.

## Utiliser

1. Choisissez un disque ou un dossier, ou plusieurs. Pour laisser de côté un dossier qui est dedans, cliquez sur **Ignorer un dossier**.
2. Cochez les types de fichiers à ranger (séries et films, livres, documents, photos, musique…).
3. Cliquez sur **Analyser**. Rien ne bouge.
4. Regardez l'étagère. Cliquez sur un titre pour voir l'avant et l'après, ou pour corriger. Répondez aux questions.
5. Cliquez sur **Ranger**. Vous pourrez tout remettre comme avant, tout de suite ou plus tard dans **Historique**.

Vos corrections sont retenues pour les fois suivantes.

- **Actualiser** (ou F5) relit les dossiers si vous avez ajouté ou retiré des fichiers depuis l'analyse. Vos réponses sont gardées.
- **Revenir en arrière** (ou Ctrl+Z), dans **Doublons**, annule le dernier choix, puis celui d'avant. **Changer** repose la question pour un seul doublon.
- **L'affichage se choisit** en haut à droite de chaque onglet : étagère, cartes ou liste pour les titres ; côte à côte, tableau ou résumé pour les doublons. Trieur retient votre choix.

**Ranger dans**, au-dessus de l'étagère, dit où iront les fichiers et montre le chemin exact :

| Choix | Où vont les fichiers |
|---|---|
| **Automatique**, un dossier choisi | Ils restent dans ce dossier. |
| **Automatique**, un disque choisi | Chaque série reste dans son dossier mère, c'est-à-dire un dossier qui contient plusieurs séries, comme `HIVER 2024`. Si elle est éparpillée, elle est réunie là où elle a le plus d'épisodes. Sans dossier mère, elle va à la racine du disque. |
| **Racine du disque** | Tous les dossiers de séries vont à la racine. |
| **Un dossier de mon choix** | Tout va dans le dossier que vous désignez, pour cette analyse seulement. |

Les fourre-tout (`Nouveau dossier`, `VU`…) sont vidés. Un dossier vidé par le rangement est retiré, mais un dossier mère est toujours gardé.

| Situation | Ce que fait Trieur |
|---|---|
| Un nom n'est pas clair | Il pose une question. Le fichier reste où il est tant que vous n'avez pas répondu. |
| Vidéo à plusieurs langues audio (`MULTi`, `VF-VOSTFR`…) | Son nom finit par `MULTi`. Les dossiers de la série et de la saison aussi, quand toutes leurs vidéos sont dans ce cas. Si le nom ne dit rien, Trieur lit les langues dans le fichier. |
| Même épisode en double | Il conseille la meilleure version : d'abord celle qui a plusieurs langues audio, même plus légère, puis la meilleure définition, puis la plus lourde. Un téléchargement incomplet passe en dernier. Les autres peuvent être mises de côté, gardées ou laissées. Aucune n'est supprimée. |
| Saison 1 hors dossier, saisons mélangées, dossiers « 2 », « 2nd season », « Saion 3 » | Chaque épisode va dans son `Saison 01`, `Saison 02`… Si la saison n'est pas sûre, il pose la question et votre réponse vaut pour tout le groupe. |
| Sous-titres et fiches `.nfo` | Ils suivent leur vidéo et prennent son nom. |
| Série éparpillée sur plusieurs disques | Il la réunit sur le disque qui a le plus de place, dans son dossier mère s'il y existe. Il copie, vérifie, puis garde l'original dans `_Originaux transférés`. |
| Dossier ignoré | Rien n'y est analysé, renommé ni déplacé, et rien n'y entre sans votre accord. |
| Pas assez de place | Il dit combien il manque et quoi faire. |
| Arrêt en plein travail | Au prochain lancement, il propose de reprendre ou de tout remettre. |

**Mes règles** : dites quels fichiers ranger et où, avec des mots (« facture, reçu ») ou en cochant quelques exemples dans **Pas touchés**.

## Vos disques

- **Analyser ne modifie rien.** Trieur lit les noms et, pour certains fichiers, une petite partie du contenu.
- **Ranger renomme.** Sur un même disque, le contenu des fichiers n'est ni recopié ni réécrit. D'un disque à l'autre, Trieur copie, compare, puis garde l'original.
- **Rien n'est écrasé.** Un original n'est supprimé que si vous le demandez, après une nouvelle comparaison avec sa copie.
- **Tout est annulable**, même après une coupure de courant ou un disque débranché.
- Les dossiers de Windows et des programmes sont refusés. Les fichiers OneDrive « en ligne » ne sont pas téléchargés par l'analyse.
- Trieur n'ouvre et n'exécute jamais les fichiers qu'il range. Ce n'est pas un antivirus : un fichier dangereux le reste une fois rangé.
- Trieur ne mesure pas l'état de santé d'un disque. Si un disque ralentit ou fait du bruit, sauvegardez-le avant de le ranger.

## En ligne de commande

Depuis ce dossier, avec Python 3.13 :

```
python -m trieur                                  ouvre l'application
python -m trieur "D:\Mon dossier" --plan plan.csv  écrit le plan, ne déplace rien
python -m trieur D:\ --dans racine                 range à la racine ; ou --dans "D:\Un dossier"
python -m trieur --annuler dernier                 annule le dernier rangement
```

## Limites connues

- La base de titres contient surtout de l'animation (27 198 séries). Un film ou une série occidentale est reconnu par la forme de son nom, pas par la base.
- Les titres anglais et français viennent d'une base qui n'indique pas la langue. Quelques-uns sont des traductions peu connues. Le japonais romanisé est le choix le plus fiable.
- Un arc qui porte son propre titre (« Kimetsu no Yaiba : Yuukaku-hen ») a son propre dossier. Pour en faire une saison, utilisez **Changer la saison**, puis **C'est un autre titre**.
- Un titre court identique à celui d'un animé peut être confondu avec lui (« Angel », par exemple).

## Pour modifier le programme

- `trieur\` : le programme. `donnees\` : le réseau de neurones, la base de titres et la page de l'interface. `noyau\` : la partie C++.
- `noyau\compiler.bat` recompile `trieur\calcul.dll` (g++ nécessaire).
- `python outils\construire_application.py` refait `livrable\` : le dossier `Trieur` et l'archive `Trieur.zip` (Windows, Python 3.13 et g++).
- `python -X utf8 -m unittest discover -s tests` lance les tests. Trois d'entre eux demandent une liste personnelle de noms, non publiée ; sans elle, ils sont passés.
- Vos réglages et l'historique sont dans `.trieur-video`, dans votre dossier utilisateur.

Licences : voir `LICENCES.txt`.
