#!/usr/bin/env python3
"""Fabrique lnh.json et sports.json : matchs de la LNH et chaînes qui les diffusent, pour StreamVault.
autres_sports.py y ajoute les grandes ligues et le hockey de l'IIHF.

Source : calendrier public de la LNH. chaines.json traduit les codes de diffuseurs
de la LNH (TVAS, RDS...) vers les noms de chaînes des listes IPTV.
Aucun mot de passe ni lien IPTV n'entre dans ce fichier.
"""
import json
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from autres_sports import matchs_espn, matchs_iihf

DOSSIER = Path(__file__).resolve().parent
API = "https://api-web.nhle.com/v1/schedule/"
SEMAINES = 3
# StreamVault montre au plus 8 chaînes par match, mais il ignore les noms absents
# des abonnements : on en envoie donc un peu plus.
MAX_CHAINES = 14
LOGOS = "https://a.espncdn.com/i/teamlogos/nhl/500/"
# ESPN abrège ces équipes autrement que la LNH.
ABREGES_ESPN = {"TBL": "tb", "NJD": "nj", "SJS": "sj", "LAK": "la", "UTA": "utah"}
# Sans statut « final », StreamVault montre un match « En direct » pendant six heures.
DUREE_MAX = timedelta(hours=3, minutes=30)
# Les listes IPTV créent chaque jour une chaîne par match, souvent la meilleure image :
# « NHL Toronto vs Montreal @ Dec 26 7 00 PM Sportsnet + 09 ». Le numéro change,
# alors on les propose tous : StreamVault ignore ceux qui n'existent pas.
NUMEROS_SN_PLUS = 30
JOURS_SN_PLUS = timedelta(days=2)
MOIS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
REPORTES = {"PPD": "postponed", "SUSP": "postponed", "CNCL": "cancelled"}


def lire_semaine(jour):
    req = urllib.request.Request(API + jour, headers={"User-Agent": "lnh-json/1.0"})
    with urllib.request.urlopen(req, timeout=20) as rep:
        return json.load(rep)


def nom_equipe(equipe):
    ville = equipe["placeName"]["default"]
    surnom = equipe["commonName"]["default"]
    # « Montréal » devient « Montreal » : les listes IPTV écrivent sans accent.
    return f"{ville} {surnom}".replace("é", "e")


def fiche_equipe(equipe, role):
    code = equipe["abbrev"]
    return {
        "name": nom_equipe(equipe),
        "id": code,
        "role": role,
        "logo": f"{LOGOS}{ABREGES_ESPN.get(code, code.lower())}.png",
    }


def chaines_du_match(match, table, inconnus):
    noms = []
    # Français d'abord, puis Canada, puis les chaînes locales américaines.
    def rang(tv):
        code = tv["network"].strip()
        return (code not in table["francais"], tv["countryCode"] != "CA", tv.get("sequenceNumber", 999))

    listes = []
    for tv in sorted(match.get("tvBroadcasts", []), key=rang):
        code = tv["network"].strip()
        if code in table["chaines"]:
            listes.append(table["chaines"][code])
        else:
            inconnus.add(code)
    # Une chaîne de chaque diffuseur à tour de rôle : la limite ne doit pas
    # faire disparaître l'anglais ou la chaîne locale de l'adversaire.
    for tour in range(max(map(len, listes), default=0)):
        for liste in listes:
            if tour < len(liste) and liste[tour] not in noms:
                noms.append(liste[tour])
    return [{"name": nom} for nom in noms[:MAX_CHAINES]]


def chaines_sn_plus(match, maintenant):
    debut = datetime.fromisoformat(match["startTimeUTC"].replace("Z", "+00:00"))
    if not timedelta(hours=-8) < debut - maintenant < JOURS_SN_PLUS:
        return []
    h = debut.astimezone(ZoneInfo("America/Toronto"))
    villes = [match[e]["placeName"]["default"].replace("é", "e") for e in ("awayTeam", "homeTeam")]
    heure = f"{h.hour % 12 or 12} {h.minute:02d} {'AM' if h.hour < 12 else 'PM'}"
    base = f"NHL {villes[0]} vs {villes[1]} @ {MOIS[h.month - 1]} {h.day} {heure} Sportsnet + "
    return [{"name": f"{base}{n:02d}"} for n in range(1, NUMEROS_SN_PLUS + 1)]


def main():
    table = json.loads((DOSSIER / "chaines.json").read_text(encoding="utf-8"))
    matchs, inconnus = {}, set()
    maintenant = datetime.now(timezone.utc)
    jour = (date.today() - timedelta(days=1)).isoformat()
    for _ in range(SEMAINES):
        semaine = lire_semaine(jour)
        for journee in semaine["gameWeek"]:
            for m in journee["games"]:
                domicile = fiche_equipe(m["homeTeam"], "home")
                visiteur = fiche_equipe(m["awayTeam"], "away")
                matchs[m["id"]] = {
                    "id": str(m["id"]),
                    "sport": "Ice hockey",
                    "league": "NHL",
                    "title": f"{visiteur['name']} vs {domicile['name']}",
                    "start": m["startTimeUTC"],
                    "status": "final" if m.get("gameState") in ("FINAL", "OFF")
                    else REPORTES.get(m.get("gameScheduleState"), "scheduled"),
                    "teams": [domicile, visiteur],
                    "broadcasters": chaines_sn_plus(m, maintenant) + chaines_du_match(m, table, inconnus),
                }
        jour = semaine.get("nextStartDate")
        if not jour:
            break
    if not matchs:
        sys.exit("Aucun match reçu : l'ancien fichier est gardé.")
    autres = []
    for source in (matchs_espn, lambda: matchs_iihf(table)):
        try:
            autres += source()
        except Exception as err:  # une source secondaire ne bloque jamais la LNH
            print(f"Source ignorée : {err!r}")
    # Le Mondial junior vient des guides télé, qui ne disent pas quand un match finit.
    limite = (datetime.now(timezone.utc) - DUREE_MAX).strftime("%Y-%m-%dT%H:%M:%SZ")
    for m in autres:
        if m["id"].startswith("iihf-") and m["start"] < limite:
            m["status"] = "final"
    maintenant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (DOSSIER / "public").mkdir(exist_ok=True)
    # lnh.json : la LNH seulement. sports.json : tout, c'est celui que lit StreamVault.
    for nom, liste in (("lnh", [*matchs.values()]), ("sports", [*matchs.values(), *autres])):
        sortie = {"updatedAt": maintenant, "events": sorted(liste, key=lambda e: (e["start"], e["id"]))}
        (DOSSIER / "public" / f"{nom}.json").write_text(
            json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(matchs)} matchs de la LNH et {len(autres)} autres écrits")
    if inconnus:
        print("Diffuseurs sans chaîne associée :", ", ".join(sorted(inconnus)))


if __name__ == "__main__":
    main()
