import pandas as pd
import streamlit as st

import player_data

st.set_page_config(page_title="Premier League player values", page_icon=":material/sports_soccer:", layout="wide")


@st.cache_data(ttl="1h", show_spinner="Loading players. The first load of the day takes about a minute.")
def load():
    return player_data.load_players()


@st.cache_data(ttl="1h", show_spinner="Loading games")
def load_games(player_id):
    return player_data.load_games(player_id, clubs)


@st.cache_data(ttl="1h", show_spinner="Loading match stats")
def load_match_stats(games, player_code, position):
    return player_data.add_match_stats(games, player_code, position, match_codes)


def go(**params):
    """Open a page: no params is the club list. The URL holds the page, so it can be bookmarked."""
    st.query_params.from_dict(params)


def show_players(table, key, with_club=False):
    columns = ["photo", "name", *(["club"] if with_club else []), "position", "age", "minutes", "goals",
               "assists", "market_value", "predicted_value", "change"]
    # A blank change means "not adjusted", unlike a real 0%.
    change = table["change"].where(table["note"] == "Adjusted for form")
    event = st.dataframe(
        table.assign(change=change)[columns],
        column_config={
            "photo": st.column_config.ImageColumn("Picture", width="small"),
            "name": "Player",
            "club": "Club",
            "position": "Position",
            "age": "Age",
            "minutes": "Minutes (last 10)",
            "goals": "Goals (last 10)",
            "assists": "Assists (last 10)",
            "market_value": st.column_config.NumberColumn("Transfermarkt", format="€%.1fm"),
            "predicted_value": st.column_config.NumberColumn("Predicted", format="€%.1fm"),
            "change": st.column_config.NumberColumn("Change", format="percent"),
        },
        hide_index=True,
        row_height=64,
        height="content",
        on_select="rerun",
        selection_mode="single-cell",  # lets a click anywhere on the row open the player
        key=key,
        alt="Players with their Transfermarkt and predicted values",
    )
    if event.selection.cells:
        row = event.selection.cells[0][0]
        go(player=str(table["id"].iloc[row]))
        st.rerun()


def show_player(player):
    has_value = player["note"] != "No Transfermarkt value"
    adjusted = player["note"] == "Adjusted for form"
    keeper = player["position"] == "Goalkeeper"

    st.button(player["club"], key="back", icon=":material/arrow_back:", on_click=go,
              kwargs={"club": player["club_id"]})
    picture, details = st.columns([1, 3], gap="large")
    with picture:
        if pd.notna(player["photo"]):
            st.image(player["photo"], width="stretch", alt=player["name"])
        else:
            st.info("No picture available.")
    with details:
        st.title(player["name"])
        age = "" if pd.isna(player["age"]) else f", age {player['age']}"
        st.caption(f"{player['club']}, {player['role'].lower()}{age}")
        with st.container(horizontal=True):
            st.metric("Predicted transfer value", f"€{player['predicted_value']:.1f}m" if has_value else "Unknown",
                      delta=f"{player['change']:+.1%} for form" if adjusted else None, border=True, height="stretch")
            st.metric("Transfermarkt value", f"€{player['market_value']:.1f}m" if has_value else "Unknown",
                      border=True, height="stretch")
        if adjusted:
            direction = "above" if player["change"] > 0 else "below"
            st.write(f"Over the last {player_data.LAST_GAMES} games, the performance score is {direction} what is "
                     f"normal for a {player['position'].lower()} at this Transfermarkt value.")
        else:
            st.write({
                "Not enough minutes": f"No form adjustment: under {player_data.MIN_MINUTES} minutes played in "
                                      f"the last {player_data.LAST_GAMES} games.",
                "No Transfermarkt value": "Transfermarkt lists no value for this player in a current squad.",
            }.get(player["note"], "No form adjustment: too few players in this position to compare with."))

        try:
            games = load_games(int(player["id"]))
        except player_data.DataError as err:
            st.error(str(err), title="Games are unavailable")
            return

        st.subheader("This season")
        with st.container(horizontal=True):
            st.metric("Appearances", int((games["minutes"] > 0).sum()))
            st.metric("Minutes", int(games["minutes"].sum()))
            st.metric("Goals", int(games["goals"].sum()))
            st.metric("Assists", int(games["assists"].sum()))
            st.metric("Clean sheets", int(games["clean_sheets"].sum()))
            if keeper:
                st.metric("Saves", int(games["saves"].sum()))

    st.subheader("Latest performances")
    if games.empty:
        st.info("No games yet this season.")
    else:
        show_games(player, games.head(player_data.LAST_GAMES))


def show_games(player, games):
    position = player["stats_as"]
    try:
        games = load_match_stats(games, int(player["code"]), position)
    except player_data.DataError as err:
        st.warning(str(err), title="Some match stats are unavailable")
        if player_data.MATCH_STATS[position]:
            position = None

    # (label, column) pairs, or (label, part, whole) for a success rate.
    stats = {
        "Goalkeeper": [("Saves", "saves"), ("Goals conceded", "goals_conceded"), ("Clean sheets", "clean_sheets")],
        "Defender": [("Tackles", "tackles"), ("Tackles won", "tackles_won"), ("Duels won", "duels_won"),
                     ("Interceptions", "interceptions"), ("Clean sheets", "clean_sheets")],
        "Midfielder": [("Passes", "passes"), ("Successful passes", "passes_completed"),
                       ("Pass success", "passes_completed", "passes")],
        "Forward": [("Shots", "shots"), ("On target", "shots_on_target"),
                    ("Shot accuracy", "shots_on_target", "shots"), ("Expected goals", "expected_goals")],
    }.get(position, [])

    table = games[["date", "opponent", "result", "minutes"]].copy()
    config = {
        "date": st.column_config.DateColumn("Date", format="D MMM YYYY"),
        "opponent": "Opponent",
        "result": "Result",
        "minutes": "Minutes",
        "goals": "Goals",
        "assists": "Assists",
        "bps": st.column_config.NumberColumn(
            "Score",
            help="Performance score from the Fantasy Premier League bonus points system: goals, assists, saves, "
                 "tackles, clean sheets and more. The predicted value is based on this score.",
        ),
    }
    with st.container(horizontal=True):
        for label, column, *whole in stats:
            total = games[column].sum()
            if whole:
                whole = games[whole[0]]
                table[label] = games[column] / whole.where(whole > 0) * 100
                config[label] = st.column_config.NumberColumn(format="%.0f%%")
                st.metric(label, f"{total / whole.sum():.0%}" if whole.sum() else "None yet")
            else:
                table[label] = games[column]
                st.metric(label, f"{total:.1f}" if column == "expected_goals" else f"{total:.0f}")
    if stats:
        st.caption(f"Totals for the {len(games)} games below. A blank in the table means the player did not play, "
                   "had no attempts, or the data is not out yet.")
    table[["goals", "assists", "bps"]] = games[["goals", "assists", "bps"]]
    st.dataframe(table, column_config=config, hide_index=True, height="content",
                 alt=f"Latest games of {player['name']}")
    if "touches" in games:
        show_activity(games)


def show_activity(games):
    st.subheader("Where they're active")
    activity, minutes = player_data.activity_per_90(games)
    if not minutes:
        st.info("No minutes with match data in these games.")
        return
    with st.container(horizontal=True):
        for label, column in (("Touches", "touches"), ("Touches in opponent's box", "box_touches"),
                              ("Passes into final third", "final_third_passes"),
                              ("Passes into opponent's half", "attacking_half_passes"),
                              ("Passes into own half", "own_half_passes")):
            st.metric(label, f"{activity[column]:.1f}", border=True)
    st.caption(f"Averages per 90 minutes, from {minutes} minutes in the games above. "
               "Passes count by where they end, and include unsuccessful ones and crosses.")


def show_club(club_id):
    st.button("All clubs", key="back", icon=":material/arrow_back:", on_click=go)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.image(clubs[club_id]["logo"], width=72, alt=f"{clubs[club_id]['name']} logo")
        st.title(clubs[club_id]["name"])
    st.caption("Click a player to see their stats and predicted value.")
    show_players(players[players["club_id"] == club_id], key=f"players-{club_id}")


def show_clubs():
    st.title("Premier League player values")
    st.caption(
        f"Predicted value = Transfermarkt value adjusted for form over the club's last {player_data.LAST_GAMES} "
        f"league games, by at most {player_data.MAX_CHANGE:.0%}. A form indicator, not a proven price."
    )
    search = player_data.plain(st.text_input("Find a player in any club", key="search"))
    if search:
        found = players[players["name"].map(player_data.plain).str.contains(search, regex=False)]
        if found.empty:
            st.info("No players match this name.")
        else:
            show_players(found, key=f"search-{search}", with_club=True)
    else:
        with st.grid(5, min_column_width=150):
            for club_id, club in sorted(clubs.items(), key=lambda item: item[1]["name"]):
                with st.container(border=True, horizontal_alignment="center"):
                    st.image(club["logo"], width=80, alt=f"{club['name']} logo")
                    st.button(club["name"], key=f"club-{club_id}", width="stretch", on_click=go,
                              kwargs={"club": club_id})
    st.caption(
        f"Match data from {saved['fpl']:%d %b %Y %H:%M}, "
        f"Transfermarkt values from {saved['transfermarkt']:%d %b %Y %H:%M}."
    )


try:
    players, clubs, match_codes, saved = load()
except player_data.DataError as err:
    st.error(str(err), title="Player data is unavailable")
    st.stop()

selected = players[players["id"].astype(str) == st.query_params.get("player", "")]
if not selected.empty:
    show_player(selected.iloc[0])
elif st.query_params.get("club") in clubs:
    show_club(st.query_params["club"])
else:
    show_clubs()
