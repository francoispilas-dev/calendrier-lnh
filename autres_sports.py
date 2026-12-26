"""Matchs des autres sports pour l'onglet Sports : grandes ligues (ESPN) et hockey de l'IIHF.

Les ligues servent surtout à donner les logos : StreamVault les ajoute aux matchs
du guide télé quand les noms d'équipes concordent.
Une source en panne est ignorée : elle ne doit jamais bloquer le calendrier de la LNH.
"""
import gzip
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard?dates={}&limit=200"
JOURS = 7
# Adresse ESPN, nom de ligue reconnu par StreamVault, sport.
LIGUES = [
    ("football/nfl", "NFL", "American football"),
    ("football/cfl", "CFL", "American football"),
    ("basketball/nba", "NBA", "Basketball"),
    ("basketball/wnba", "WNBA", "Basketball"),
    ("baseball/mlb", "MLB", "Baseball"),
    ("soccer/usa.1", "Major League Soccer", "Soccer"),
    ("soccer/eng.1", "Premier League", "Soccer"),
    ("soccer/eng.2", "EFL Championship", "Soccer"),
    ("soccer/eng.fa", "FA Cup", "Soccer"),
    ("soccer/fra.1", "Ligue 1", "Soccer"),
    ("soccer/esp.1", "La Liga", "Soccer"),
    ("soccer/ita.1", "Serie A", "Soccer"),
    ("soccer/ger.1", "Bundesliga", "Soccer"),
    ("soccer/por.1", "Primeira Liga", "Soccer"),
    ("soccer/ned.1", "Eredivisie", "Soccer"),
    ("soccer/uefa.champions", "UEFA Champions League", "Soccer"),
    ("soccer/uefa.europa", "UEFA Europa League", "Soccer"),
    ("soccer/uefa.europa.conf", "UEFA Conference League", "Soccer"),
]
ETATS = {"STATUS_POSTPONED": "postponed", "STATUS_CANCELED": "cancelled"}

GUIDES = [
    "https://www.open-epg.com/files/canada.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_CA2.xml.gz",
]
MAX_GUIDE = 200_000_000
CHAINES_GUIDE = [
    (r"^(RDS INFO|R[ée]seau des Sports Info)", "RDSI"),
    (r"^RDS ?2", "RDS2"),
    (r"^(RDS|R[ée]seau des Sports)", "RDS"),
    (r"^TSN ?([2-5])", "TSN"),
    (r"^TSN", "TSN1"),
]
PAYS = {
    "Austria": "at", "Canada": "ca", "Czechia": "cz", "Denmark": "dk", "Finland": "fi",
    "France": "fr", "Germany": "de", "Great Britain": "gb", "Hungary": "hu", "Italy": "it",
    "Japan": "jp", "Kazakhstan": "kz", "Latvia": "lv", "Norway": "no", "Slovakia": "sk",
    "Slovenia": "si", "Sweden": "se", "Switzerland": "ch", "United States": "us", "USA": "us",
}


def lire(url, delai=20):
    req = urllib.request.Request(url, headers={"User-Agent": "calendrier-sports/1.0"})
    with urllib.request.urlopen(req, timeout=delai) as rep:
        return rep.read()


def matchs_espn():
    jours = [(date.today() + timedelta(days=n)).strftime("%Y%m%d") for n in range(-1, JOURS)]
    taches = [(ligue, jour) for ligue in LIGUES for jour in jours]

    def une(tache):
        (chemin, nom, sport), jour = tache
        try:
            return nom, sport, json.loads(lire(ESPN.format(chemin, jour))).get("events", [])
        except (OSError, ValueError) as err:
            print(f"ESPN ignoré : {chemin} {jour} ({err})")
            return nom, sport, []

    matchs = {}
    with ThreadPoolExecutor(6) as groupe:
        for nom, sport, evenements in groupe.map(une, taches):
            for ev in evenements:
                equipes = []
                for c in (ev.get("competitions") or [{}])[0].get("competitors", []):
                    eq = c.get("team", {})
                    if not eq.get("displayName") or c.get("homeAway") not in ("home", "away"):
                        continue
                    fiche = {"name": eq["displayName"], "id": f"{nom}-{eq.get('id')}", "role": c["homeAway"]}
                    if str(eq.get("logo", "")).startswith("https://"):
                        fiche["logo"] = eq["logo"]
                    equipes.append(fiche)
                equipes.sort(key=lambda e: e["role"] != "home")
                if [e["role"] for e in equipes] != ["home", "away"]:
                    continue
                if any(re.search(r"\b(TBD|TBA)\b", e["name"]) for e in equipes):
                    continue
                etat = ev.get("status", {}).get("type", {})
                debut = datetime.strptime(ev["date"], "%Y-%m-%dT%H:%MZ")
                matchs[ev["id"]] = {
                    "id": f"espn-{ev['id']}",
                    "sport": sport,
                    "league": nom,
                    "title": f"{equipes[1]['name']} vs {equipes[0]['name']}",
                    "start": debut.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "status": ETATS.get(etat.get("name"), "final" if etat.get("completed") else "scheduled"),
                    "teams": equipes,
                    "broadcasters": [],
                }
    return list(matchs.values())


def code_chaine(nom):
    for motif, code in CHAINES_GUIDE:
        trouve = re.search(motif, nom, re.I)
        if trouve:
            return code + trouve.group(1) if code == "TSN" else code
    return None


def emissions_iihf():
    """(début, code de chaîne, titre complet) des émissions de l'IIHF dans les guides canadiens."""
    for url in GUIDES:
        try:
            donnees = lire(url, 60)
            texte = gzip.GzipFile(fileobj=io.BytesIO(donnees)).read(MAX_GUIDE)
            racine = ET.fromstring(texte)
        except (OSError, ET.ParseError, EOFError) as err:
            print(f"Guide ignoré : {url} ({err})")
            continue
        codes = {c.get("id"): code_chaine(c.findtext("display-name") or "") for c in racine.iter("channel")}
        for p in racine.iter("programme"):
            code = codes.get(p.get("channel"))
            if not code:
                continue
            titre = " / ".join(x.text for x in p if x.tag in ("title", "sub-title") and x.text)
            if re.search(r"IIHF.*Championship|Championnat.*IIHF", titre, re.I):
                debut = datetime.strptime(p.get("start"), "%Y%m%d%H%M%S %z").astimezone(timezone.utc)
                yield debut, code, titre


def matchs_iihf(table):
    emissions = list(emissions_iihf())
    # Les reprises portent le même titre : seules les heures marquées « Live » comptent.
    en_direct = {debut for debut, _, titre in emissions if titre.lower().startswith("live")}
    matchs = {}
    for debut, _, titre in emissions:
        duel = re.search(r"/ ([A-Z][A-Za-z ]+?)(?: U\d\d)? vs\.? ([A-Z][A-Za-z ]+?)(?: U\d\d)?$", titre)
        if debut not in en_direct or not duel or not all(n in PAYS for n in duel.groups()):
            continue
        codes = sorted({c for d, c, _ in emissions if d == debut}, key=lambda c: (c not in table["francais"], c))
        listes = [table["chaines"][c] for c in codes if c in table["chaines"]]
        noms = []
        for tour in range(max(map(len, listes), default=0)):
            noms += [li[tour] for li in listes if tour < len(li) and li[tour] not in noms]
        equipes = [
            {"name": n, "id": f"IIHF-{PAYS[n]}", "role": r, "logo": f"https://flagcdn.com/w160/{PAYS[n]}.png"}
            for n, r in zip(duel.groups(), ("home", "away"))
        ]
        junior = "junior" in titre.lower()
        heure = debut.strftime("%Y-%m-%dT%H:%M:%SZ")
        matchs[heure, duel.groups()] = {
            "id": f"iihf-{debut:%Y%m%d%H%M}-{equipes[0]['id'][-2:]}{equipes[1]['id'][-2:]}",
            "sport": "Ice hockey",
            "league": "Mondial junior" if junior else "Championnat IIHF",
            "title": f"{equipes[0]['name']} vs {equipes[1]['name']}",
            "start": heure,
            "status": "scheduled",
            "teams": equipes,
            "broadcasters": [{"name": n} for n in noms[:14]],
        }
    return list(matchs.values())
