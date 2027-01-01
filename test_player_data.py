"""Run with: python -m unittest -v"""
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd
import requests
from streamlit.testing.v1 import AppTest

import player_data as pdata


def fpl(id, first, last, born):
    return {"id": id, "first_name": first, "second_name": last, "web_name": last, "birth_date": born}


def tm(id, name, born):
    return {"id": id, "name": name, "dateOfBirth": born, "marketValue": 1_000_000}


class Matching(unittest.TestCase):
    def match(self, players, squad):
        return {k: v["id"] for k, v in pdata.match_players(players, squad).items()}

    def test_twins_get_their_own_value(self):
        born = "2001-06-17"
        players = [fpl(1, "Quinten", "Timber", born), fpl(2, "Jurriën", "Timber", born)]
        squad = [tm("a", "Jurriën Timber", born), tm("b", "Quinten Timber", born)]
        self.assertEqual(self.match(players, squad), {1: "b", 2: "a"})

    def test_twin_missing_from_transfermarkt_does_not_borrow_his_brothers_value(self):
        born = "2007-03-19"
        players = [fpl(1, "Jack", "Fletcher", born), fpl(2, "Tyler", "Fletcher", born)]
        self.assertEqual(self.match(players, [tm("a", "Tyler Fletcher", born)]), {2: "a"})

    def test_spelling_variant_and_accents(self):
        players = [fpl(1, "Yehor", "Yarmoliuk", "2004-03-01"), fpl(2, "Martin", "Ødegaard", "1998-12-17")]
        squad = [tm("a", "Yegor Yarmolyuk", "2004-03-01"), tm("b", "Martin Odegaard", "1998-12-17")]
        self.assertEqual(self.match(players, squad), {1: "a", 2: "b"})

    def test_missing_birth_date_needs_full_name(self):
        players = [fpl(1, "Diego", "Coppola", None), fpl(2, "James", "Rowswell", None)]
        squad = [tm("a", "Diego Coppola", "2003-12-28"), tm("b", "James Milner", "1986-01-04")]
        self.assertEqual(self.match(players, squad), {1: "a"})

    def test_same_birthday_different_person(self):
        self.assertEqual(self.match([fpl(1, "Mason", "Miley", "2000-01-01")], [tm("a", "Bukayo Saka", "2000-01-01")]), {})


class Prediction(unittest.TestCase):
    def frame(self, n=20, **last):
        df = pd.DataFrame({
            "position": "Forward",
            "market_value": [10.0 + i for i in range(n)],
            "minutes": 900,
            "bps": [200 + 5 * (i % 3) for i in range(n)],
        })
        for col, value in last.items():
            df.loc[n - 1, col] = value
        return pdata.add_predictions(df)

    def test_good_form_raises_and_is_capped(self):
        last = self.frame(bps=2000).iloc[-1]
        self.assertAlmostEqual(last["change"], pdata.MAX_CHANGE)
        self.assertAlmostEqual(last["predicted_value"], 29 * 1.25)

    def test_bad_form_lowers(self):
        self.assertLess(self.frame(bps=20).iloc[-1]["change"], 0)

    def test_few_minutes_keeps_market_value(self):
        last = self.frame(minutes=269, bps=500).iloc[-1]
        self.assertEqual(last["predicted_value"], 29)
        self.assertEqual(last["note"], "Not enough minutes")

    def test_no_market_value(self):
        last = self.frame(market_value=None).iloc[-1]
        self.assertTrue(pd.isna(last["predicted_value"]))
        self.assertEqual(last["note"], "No Transfermarkt value")

    def test_too_few_players_to_compare(self):
        df = self.frame(n=3)
        self.assertTrue((df["predicted_value"] == df["market_value"]).all())
        self.assertEqual(set(df["note"]), {"Too few players to compare"})


class Cache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(pdata, "CACHE_DIR", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def test_fresh_file_skips_fetch_and_stale_file_survives_outage(self):
        hour = timedelta(hours=1)
        pdata.cached("x", hour, lambda: [1])
        fetch = Mock(side_effect=requests.ConnectionError)
        self.assertEqual(pdata.cached("x", hour, fetch)[0], [1])
        fetch.assert_not_called()

        old = (datetime.now() - 5 * hour).timestamp()
        os.utime(pdata.CACHE_DIR / "x.json", (old, old))
        data, saved = pdata.cached("x", hour, fetch)
        fetch.assert_called_once()
        self.assertEqual((data, saved.timestamp()), ([1], old))

    def test_outage_without_file(self):
        with self.assertRaises(pdata.DataError):
            pdata.cached("x", timedelta(hours=1), Mock(side_effect=requests.ConnectionError))


class Games(unittest.TestCase):
    def test_result_is_from_the_players_side_newest_first(self):
        def row(day, home, h, a):
            return {"kickoff_time": f"2026-12-{day}T15:00:00Z", "was_home": home, "opponent_team": 2,
                    "team_h_score": h, "team_a_score": a, "minutes": 90, "goals_scored": 1, "assists": 0,
                    "clean_sheets": 0, "saves": 0, "goals_conceded": 1, "expected_goals": "0.50",
                    "fixture": day, "bps": 30}
        history = [row(1, True, 2, 1), row(8, False, 3, 0), row(15, False, 1, 1), row(22, True, None, None)]
        games = pdata.games_table(history, {"2": {"name": "Chelsea"}})
        self.assertEqual(list(games["result"]), ["D 1-1", "L 0-3", "W 2-1"])
        self.assertEqual(list(games["opponent"]), ["Chelsea (A)", "Chelsea (A)", "Chelsea (H)"])

    def test_no_games_yet(self):
        self.assertTrue(pdata.games_table([], {}).empty)

    def test_wingers_get_attacking_stats(self):
        for args, expected in {("Midfielder", "Right Winger"): "Forward", ("Midfielder", "Centre-Forward"): "Forward",
                               ("Midfielder", "Central Midfield"): "Midfielder", ("Defender", "Left-Back"): "Defender",
                               ("Midfielder", "Midfielder"): "Midfielder"}.items():
            self.assertEqual(pdata.stats_position(*args), expected)

    def match_stats(self, replies):
        games = pd.DataFrame({"fixture": [1, 2, 3], "minutes": [90, 0, 45]})
        def get(session, url):
            reply = replies[url.split("/matches/")[1].split("/")[0]]
            if isinstance(reply, Exception):
                raise reply
            return {"stats": reply}
        with patch.object(pdata, "_get", get):
            return pdata.add_match_stats(games, 7, "Forward", {"1": 101, "2": 102, "3": 103})

    def test_left_out_stat_is_zero_but_failed_or_unplayed_game_is_blank(self):
        games = self.match_stats({"101": {"totalScoringAtt": 3.0}, "103": requests.HTTPError()})
        self.assertEqual(games.loc[0, ["shots", "shots_on_target"]].tolist(), [3, 0])
        self.assertTrue(games.loc[[1, 2], ["shots", "shots_on_target"]].isna().all(axis=None))

    def test_activity_uses_only_minutes_with_data(self):
        games = self.match_stats({"101": {"touches": 40.0}, "103": requests.HTTPError()})
        activity, minutes = pdata.activity_per_90(games)
        self.assertEqual((activity["touches"], activity["box_touches"], minutes), (40, 0, 90))
        self.assertEqual(pdata.activity_per_90(games[games["minutes"] == 0]), (dict.fromkeys(activity, 0.0), 0))

    def test_match_stats_outage(self):
        with self.assertRaises(pdata.DataError):
            self.match_stats({"101": requests.ConnectionError(), "103": requests.ConnectionError()})


class Page(unittest.TestCase):
    NOTES = {1: ("Adjusted for form", "score is above"), 2: ("Not enough minutes", "under 270 minutes"),
             3: ("No Transfermarkt value", "lists no value"),
             4: ("Too few players to compare", "too few players")}

    def setUp(self):
        import streamlit as st
        st.cache_data.clear()
        n = len(self.NOTES)
        df = pd.DataFrame({
            "id": list(self.NOTES), "code": list(self.NOTES), "role": "Central Midfield", "stats_as": "Midfielder",
            "name": ["Martin Ødegaard", "Cole Palmer", "Jack Fletcher", "Bukayo Saka"],
            "club_id": ["1", "2", "2", "1"], "club": ["Arsenal", "Chelsea", "Chelsea", "Arsenal"],
            "position": "Midfielder", "age": pd.array([28, 24, None, 25], dtype="Int64"), "minutes": [900, 100, 0, 900], "goals": 2, "assists": 5,
            "bps": 250, "market_value": [60.0, 100.0, None, 90.0], "predicted_value": [66.0, 100.0, None, 90.0],
            "change": [0.1, 0.0, None, 0.0], "note": [v[0] for v in self.NOTES.values()],
            "photo": ["https://example.com/p.jpg"] * 2 + [None] + ["https://example.com/p.jpg"],
        })
        clubs = {str(i): {"name": c, "logo": "https://example.com/l.png"} for i, c in ((1, "Arsenal"), (2, "Chelsea"))}
        saved = {"fpl": datetime.now(), "transfermarkt": datetime.now()}
        games = pdata.games_table([], {})
        self.load = self.mock("player_data.load_players", return_value=(df, clubs, {}, saved))
        self.games = self.mock("player_data.load_games", return_value=games)

    def mock(self, target, **kwargs):
        p = patch(target, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def open(self, **params):
        at = AppTest.from_file("app.py", default_timeout=20)
        for k, v in params.items():
            at.query_params[k] = v
        at.run()
        self.assertFalse(at.exception)
        return at

    def test_club_to_player_and_back(self):
        at = self.open()
        self.assertFalse(at.dataframe)
        at.button(key="club-2").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(list(at.dataframe[0].value["name"]), ["Cole Palmer", "Jack Fletcher"])

        click = SimpleNamespace(selection=SimpleNamespace(cells=[(1, "name")]))
        with patch("streamlit.dataframe", return_value=click):
            at.run()
        self.assertFalse(at.exception)
        self.assertEqual(at.title[0].value, "Jack Fletcher")
        at.button(key="back").click().run()
        self.assertEqual(at.title[0].value, "Chelsea")
        at.button(key="back").click().run()
        self.assertTrue(at.button(key="club-1"))

    def test_search_covers_all_clubs(self):
        at = self.open()
        at.text_input(key="search").set_value("odegaard").run()
        self.assertEqual(list(at.dataframe[0].value["name"]), ["Martin Ødegaard"])
        at.text_input(key="search").set_value("nobody").run()
        self.assertFalse(at.exception)
        self.assertIn("No players match", at.info[0].value)

    def test_player_page_for_every_kind_of_player(self):
        for id, (note, text) in self.NOTES.items():
            with self.subTest(note):
                at = self.open(player=str(id))
                self.assertTrue(any(text in m.value for m in at.markdown))
                self.assertEqual(at.metric[1].value == "Unknown", id == 3)

    def test_player_page_survives_missing_match_data(self):
        self.games.side_effect = pdata.DataError("Could not load games")
        at = self.open(player="1")
        self.assertEqual(at.title[0].value, "Martin Ødegaard")
        self.assertIn("Could not load games", at.error[0].value)

    def test_each_position_shows_its_own_stats(self):
        columns = {c for fields in pdata.MATCH_STATS.values() for c in fields} | set(pdata.ACTIVITY_STATS)
        base = {"fixture": [2, 1], "date": pd.to_datetime(["2026-12-19", "2026-12-12"]), "opponent": "Chelsea (A)",
                "result": "D 1-1", "minutes": [90, 0], "goals": 0, "assists": 0, "clean_sheets": 0, "saves": 4,
                "goals_conceded": 1, "expected_goals": 0.5, "bps": 20}
        self.games.return_value = pd.DataFrame(base)
        stats = pd.DataFrame(base | {c: [10, None] for c in columns} | {"passes_completed": [8, None]})
        fetch = self.mock("player_data.add_match_stats", return_value=stats)
        df = self.load.return_value[0]
        for position, label, value in (("Goalkeeper", "Saves", "8"), ("Defender", "Duels won", "10"),
                                       ("Midfielder", "Pass success", "80%"), ("Forward", "Shots", "10")):
            with self.subTest(position):
                import streamlit as st
                st.cache_data.clear()
                df["stats_as"] = position
                at = self.open(player="1")
                self.assertIn((label, value), [(m.label, m.value) for m in at.metric])
                self.assertIn(label, at.dataframe[0].value.columns)
                self.assertIn(("Touches", "10.0"), [(m.label, m.value) for m in at.metric])

        import streamlit as st
        st.cache_data.clear()
        fetch.side_effect = pdata.DataError("Site is down")
        at = self.open(player="1")
        self.assertIn("Site is down", at.warning[0].value)
        self.assertEqual(len(at.dataframe[0].value), 2)
        self.assertNotIn("Touches", [m.label for m in at.metric])
        df["stats_as"] = "Goalkeeper"
        st.cache_data.clear()
        self.assertIn("Saves", self.open(player="1").dataframe[0].value.columns)

    def test_stale_link_shows_clubs(self):
        for params in ({"player": "999"}, {"player": "x"}, {"club": "99"}):
            self.assertTrue(self.open(**params).button(key="club-1"))

    def test_error_is_readable(self):
        self.load.side_effect = pdata.DataError("Could not load")
        self.assertIn("Could not load", self.open().error[0].value)


if __name__ == "__main__":
    unittest.main()
