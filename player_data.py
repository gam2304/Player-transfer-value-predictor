"""Premier League players with a Transfermarkt value adjusted for recent form."""
import json
import re
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

FPL_URL = "https://fantasy.premierleague.com/api"
TRANSFERMARKT_URL = "https://transfermarkt-api.fly.dev"
LOGO_URL = "https://resources.premierleague.com/premierleague/badges/100/t{}.png"
MATCH_STATS_URL = "https://sdp-prem-prod.premier-league-prod.pulselive.com/api/v1"
TRANSFERMARKT_PAUSE = 2  # seconds; the hosted API allows 2 requests every 3 seconds
CACHE_DIR = Path(__file__).resolve().parent / "data"

LAST_GAMES = 10
CHANGE_PER_DEVIATION = 0.10  # judgement call: there are no true values to tune this on
MAX_CHANGE = 0.25
MIN_MINUTES = 270
FULL_MINUTES = 90 * LAST_GAMES
MIN_GROUP = 10  # players needed in a position before comparing them

POSITIONS = {1: "Goalkeeper", 2: "Defender", 3: "Midfielder", 4: "Forward"}
FORM_STATS = {"minutes": "minutes", "goals": "goals_scored", "assists": "assists", "bps": "bps"}

# Column -> field on the Premier League site. Goalkeepers' own stats all come from FPL.
MATCH_STATS = {
    "Goalkeeper": {},
    "Defender": {"tackles": "totalTackle", "tackles_won": "wonTackle", "duels_won": "duelWon",
                 "interceptions": "interception"},
    "Midfielder": {"passes": "totalPass", "passes_completed": "accuratePass"},
    "Forward": {"shots": "totalScoringAtt", "shots_on_target": "ontargetScoringAtt"},
}

# Where on the pitch a player is involved. Passes count by where they end.
ACTIVITY_STATS = {"touches": "touches", "box_touches": "touchesInOppBox",
                  "final_third_passes": "totalFinalThirdPasses", "attacking_half_passes": "totalFwdZonePass",
                  "own_half_passes": "totalBackZonePass"}


class DataError(Exception):
    """Player data could not be loaded, with a message fit for the page."""


def _get(session, url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.json()


def _session():
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def cached(name, max_age, fetch):
    """Return (data, saved time), falling back to an old file when fetching fails."""
    path = CACHE_DIR / f"{name}.json"
    saved = datetime.fromtimestamp(path.stat().st_mtime) if path.exists() else None
    if saved is None or datetime.now() - saved > max_age:
        try:
            data = fetch()
        except (requests.RequestException, KeyError, TypeError, ValueError) as err:
            if saved is None:
                raise DataError(f"Could not download {name} data, and there is no saved copy: {err}") from err
        else:
            CACHE_DIR.mkdir(exist_ok=True)
            part = path.with_suffix(".part")
            part.write_text(json.dumps(data), encoding="utf-8")
            part.replace(path)
            return data, datetime.now()
    return json.loads(path.read_text(encoding="utf-8")), saved


def fetch_transfermarkt():
    session = _session()
    players = []
    for club in _get(session, f"{TRANSFERMARKT_URL}/competitions/GB1/clubs")["clubs"]:
        time.sleep(TRANSFERMARKT_PAUSE)
        squad = _get(session, f"{TRANSFERMARKT_URL}/clubs/{club['id']}/players")["players"]
        players += [{k: p[k] for k in ("id", "name", "dateOfBirth", "marketValue", "imageUrl", "position")} for p in squad]
    return players


def fetch_fpl():
    """Clubs, and current players with totals from their club's last 10 finished games."""
    session = _session()
    season = _get(session, f"{FPL_URL}/bootstrap-static/")
    fixtures = _get(session, f"{FPL_URL}/fixtures/")
    finished = sorted((f for f in fixtures if f["finished_provisional"]), key=lambda f: f["kickoff_time"])
    club_weeks = {
        t["id"]: {f["event"] for f in
                  [f for f in finished if t["id"] in (f["team_h"], f["team_a"])][-LAST_GAMES:]}
        for t in season["teams"]
    }
    weeks = sorted(set().union(*club_weeks.values()))
    with ThreadPoolExecutor(4) as pool:
        live = pool.map(lambda w: _get(session, f"{FPL_URL}/event/{w}/live/"), weeks)
        stats = {w: {e["id"]: e["stats"] for e in result["elements"]} for w, result in zip(weeks, live)}

    # Text ids, because JSON turns dictionary keys into text.
    clubs = {str(t["id"]): {"name": t["name"], "logo": LOGO_URL.format(t["code"])} for t in season["teams"]}
    players = []
    for e in season["elements"]:
        if e["status"] == "u" or e["element_type"] not in POSITIONS:  # "u": sold or loaned out
            continue
        games = [stats[w].get(e["id"], {}) for w in club_weeks[e["team"]]]
        players.append({
            **{k: e[k] for k in ("id", "code", "first_name", "second_name", "web_name", "birth_date")},
            "club_id": str(e["team"]),
            "club": clubs[str(e["team"])]["name"],
            "position": POSITIONS[e["element_type"]],
            **{name: sum(g.get(key, 0) for g in games) for name, key in FORM_STATS.items()},
        })
    match_codes = {str(f["id"]): f["code"] for f in fixtures}  # ids used by the Premier League site
    return {"clubs": clubs, "match_codes": match_codes, "players": players}


def plain(text):
    """'Martin Ødegaard' -> 'martin odegaard'."""
    text = text.lower().translate(str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ı": "i", "ß": "ss", "æ": "ae"}))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub("[^a-z ]", " ", text).split())


def match_players(fpl, tm):
    """Map FPL id -> Transfermarkt player, using each Transfermarkt player once."""
    born = defaultdict(list)
    for i, t in enumerate(tm):
        born[t["dateOfBirth"]].append(i)
    names = [plain(t["name"]) for t in tm]

    pairs = []
    for p in fpl:
        full = plain(f"{p['first_name']} {p['second_name']}")
        words = set(full.split()) | set(plain(p["web_name"]).split())
        for i in born.get(p["birth_date"], []) if p["birth_date"] else []:
            shared = len(words & set(names[i].split()))
            similarity = SequenceMatcher(None, full, names[i]).ratio()
            if shared or similarity >= 0.6:  # 0.6 allows Yarmoliuk / Yarmolyuk
                pairs.append((1 + shared + similarity, p["id"], i))
        # Birth date missing or different: only a complete name is safe enough.
        for i, name in enumerate(names):
            if len(name.split()) > 1 and set(name.split()) <= words:
                pairs.append((0, p["id"], i))

    matches, used = {}, set()
    for _, player_id, i in sorted(pairs, reverse=True):
        if player_id not in matches and i not in used:
            matches[player_id] = tm[i]
            used.add(i)
    return matches


def add_predictions(df):
    """Add predicted_value, change and note.

    Form is bps per 90 minutes compared with what is normal for the player's
    position and market value, in standard deviations.
    """
    df = df.copy()
    df["market_value"] = pd.to_numeric(df["market_value"])
    df["change"] = 0.0
    df["note"] = "Too few players to compare"

    usable = df[df["market_value"].gt(0) & df["minutes"].ge(MIN_MINUTES)]
    for _, group in usable.groupby("position"):
        price, minutes = np.log(group["market_value"]), group["minutes"]
        if len(group) < MIN_GROUP or price.nunique() < 2:
            continue
        rate = group["bps"] / minutes * 90
        gap = rate - np.polyval(np.polyfit(price, rate, 1, w=np.sqrt(minutes)), price)
        if gap.std() < 1e-9:
            continue
        change = CHANGE_PER_DEVIATION * gap / gap.std() * (minutes / FULL_MINUTES).clip(upper=1)
        df.loc[group.index, "change"] = change.clip(-MAX_CHANGE, MAX_CHANGE)
        df.loc[group.index, "note"] = "Adjusted for form"

    df.loc[df["minutes"] < MIN_MINUTES, "note"] = "Not enough minutes"
    no_value = ~df["market_value"].gt(0)
    df.loc[no_value, ["market_value", "change"]] = np.nan
    df.loc[no_value, "note"] = "No Transfermarkt value"
    df["predicted_value"] = df["market_value"] * (1 + df["change"])
    return df


def load_players():
    """Return (players with values in EUR millions, clubs by id, match codes, when each source was saved)."""
    fpl, fpl_saved = cached("fpl", timedelta(hours=1), fetch_fpl)
    clubs, match_codes, fpl = fpl["clubs"], fpl["match_codes"], fpl["players"]
    tm, tm_saved = cached("transfermarkt", timedelta(hours=24), fetch_transfermarkt)
    matches = match_players(fpl, tm)

    df = pd.DataFrame(fpl)
    found = df["id"].map(lambda i: matches.get(i, {}))
    df["market_value"] = pd.to_numeric(found.map(lambda t: t.get("marketValue"))) / 1e6
    born = pd.to_datetime(df["birth_date"].fillna(found.map(lambda t: t.get("dateOfBirth"))))
    df["age"] = ((pd.Timestamp.now() - born).dt.days // 365.25).astype("Int64")
    # Transfermarkt uses the names people know: "Gabriel Magalhães", not "Gabriel dos Santos Magalhães".
    full = df["first_name"] + " " + df["second_name"]
    df["name"] = found.map(lambda t: t.get("name")).fillna(full)
    df["photo"] = found.map(lambda t: t.get("imageUrl"))
    df["role"] = found.map(lambda t: t.get("position")).fillna(df["position"])
    df["stats_as"] = [stats_position(p, r) for p, r in zip(df["position"], df["role"])]
    df = add_predictions(df).sort_values("predicted_value", ascending=False, na_position="last")
    return df.reset_index(drop=True), clubs, match_codes, {"fpl": fpl_saved, "transfermarkt": tm_saved}


def stats_position(position, role):
    """FPL lists most wingers as midfielders; judge them on attacking stats instead."""
    return "Forward" if position == "Midfielder" and ("Winger" in role or "Forward" in role) else position


def games_table(history, clubs):
    """One row per finished game this season, newest first."""
    rows = []
    for g in history:
        if g["team_h_score"] is None or g["team_a_score"] is None:
            continue
        own, other = g["team_h_score"], g["team_a_score"]
        if not g["was_home"]:
            own, other = other, own
        rows.append({
            "fixture": g["fixture"],
            "date": g["kickoff_time"],
            "opponent": f"{clubs[str(g['opponent_team'])]['name']} ({'H' if g['was_home'] else 'A'})",
            "result": f"{'W' if own > other else 'L' if own < other else 'D'} {own}-{other}",
            "minutes": g["minutes"], "goals": g["goals_scored"], "assists": g["assists"],
            "clean_sheets": g["clean_sheets"], "saves": g["saves"],
            "goals_conceded": g["goals_conceded"], "expected_goals": float(g["expected_goals"]), "bps": g["bps"],
        })
    columns = ["fixture", "date", "opponent", "result", "minutes", "goals", "assists", "clean_sheets", "saves",
               "goals_conceded", "expected_goals", "bps"]
    games = pd.DataFrame(rows, columns=columns)
    games["date"] = pd.to_datetime(games["date"])
    return games.sort_values("date", ascending=False, ignore_index=True)


def load_games(player_id, clubs):
    try:
        history = _get(_session(), f"{FPL_URL}/element-summary/{player_id}/")["history"]
        return games_table(history, clubs)
    except (requests.RequestException, KeyError, TypeError, ValueError) as err:
        raise DataError(f"Could not download this player's games: {err}") from err


def add_match_stats(games, player_code, position, match_codes):
    """Add activity and the position's own stats to each game. Blank means the player did not play or no data yet."""
    fields = MATCH_STATS[position] | ACTIVITY_STATS
    games = games.copy()
    for column in fields:
        games[column] = np.nan
    played = games.index[games["minutes"] > 0]
    if played.empty:
        return games

    session = _session()

    def fetch(row):
        match = match_codes[str(games.at[row, "fixture"])]
        try:
            stats = _get(session, f"{MATCH_STATS_URL}/matches/{match}/players/{player_code}/stats")["stats"]
        except (requests.RequestException, KeyError, TypeError, ValueError):
            return None
        # The site leaves out stats that are zero.
        return [stats.get(field) or 0 for field in fields.values()]

    with ThreadPoolExecutor(4) as pool:
        results = dict(zip(played, pool.map(fetch, played)))
    if not any(results.values()):
        raise DataError("Could not download match stats from the Premier League site.")
    for row, values in results.items():
        if values:
            games.loc[row, list(fields)] = values
    return games


def activity_per_90(games):
    """Return (activity stats per 90 minutes, minutes they are based on), using only games with data."""
    games = games[games["touches"].notna()]
    minutes = int(games["minutes"].sum())
    return {c: games[c].sum() / minutes * 90 if minutes else 0.0 for c in ACTIVITY_STATS}, minutes
