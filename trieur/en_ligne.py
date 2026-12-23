"""Recherche facultative d'un titre sur Wikidata (données CC0), seulement quand l'utilisateur clique.

Seul le titre est envoyé : ni chemin, ni nom d'utilisateur, ni liste de fichiers. Utile pour
les films et séries hors animation, que la base locale ne connaît pas : « Le Parrain » et
« The Godfather » y portent le même numéro.
"""
import json
import re
import urllib.parse

OEUVRE = re.compile(r"\b(film|movie|series|série|serie|télévis|televis|anime|animé|drama|sitcom|miniseries|documentary|documentaire|feuilleton|telenovela|OVA)\b", re.I)


class HorsLigne(RuntimeError):
    pass


def _demander(**p):
    from .fenetre import https
    try:
        return json.loads(https("www.wikidata.org", "/w/api.php?" + urllib.parse.urlencode({**p, "format": "json"})))
    except (OSError, ValueError) as e:
        raise HorsLigne("Wikidata ne répond pas. Vérifiez la connexion, ou écrivez le titre vous-même.") from e


def chercher(titre, demander=_demander):
    """-> [{id, fr, en, description}] pour les films et séries trouvés."""
    ids = []
    for l in ("fr", "en"):
        for x in demander(action="wbsearchentities", search=titre[:150], language=l, uselang="fr", type="item", limit=10).get("search", []):
            if x["id"] not in ids:
                ids.append(x["id"])
    if not ids:
        return []
    r = []
    e = demander(action="wbgetentities", ids="|".join(ids[:20]), props="labels|descriptions", languages="fr|en").get("entities", {})
    for i in ids[:20]:
        d = e.get(i, {})
        v = lambda g, l: d.get(g, {}).get(l, {}).get("value", "")
        if OEUVRE.search(v("descriptions", "fr") + " " + v("descriptions", "en")):
            r.append(dict(id=i, fr=v("labels", "fr") or v("labels", "en"), en=v("labels", "en") or v("labels", "fr"), description=v("descriptions", "fr") or v("descriptions", "en")))
    return r
