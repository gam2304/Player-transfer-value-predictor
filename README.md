# Premier League player values

A Streamlit app for browsing every Premier League club and player. Each player gets a predicted transfer value: their Transfermarkt value, adjusted for form over their club's last 10 league games.

The prediction is a form indicator, not a proven price. There are no true values to test it against, so its accuracy has not been measured.

## Run it

Developed with Python 3.14 on Windows. In PowerShell, from this folder:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m streamlit run app.py
```

On macOS or Linux, use `venv/bin/python` instead of `.\venv\Scripts\python.exe`.

The app opens at http://localhost:8501. It needs an internet connection but no API keys. The first load of the day takes about a minute, because requests to the Transfermarkt API are spaced out to respect its rate limit.

## What it shows

- **Clubs:** all clubs with their logos, and a search for players in any club.
- **Club:** its players, with their form stats, Transfermarkt value and predicted value. Click a player to open their page.
- **Player:** both values, the reason for any change, season totals and the last 10 games. The stats depend on position: shots for attackers, passes for midfielders, tackles and duels for defenders, saves for goalkeepers.
- **Where they're active:** touches and passes by pitch area, per 90 minutes.

## How the prediction works

1. Add up each player's minutes and bonus points system (BPS) score from Fantasy Premier League (FPL) over the club's last 10 finished games. BPS covers goals, assists, saves, tackles, clean sheets and more.
2. Convert the score to a rate per 90 minutes.
3. Within each position, fit the score expected at each Transfermarkt value, so expensive players are held to a higher standard.
4. Change the value by 10% for each standard deviation above or below that expectation. The change shrinks for players with under 900 minutes and never exceeds 25% either way.

Players with under 270 minutes keep their Transfermarkt value. Players with no Transfermarkt value are listed without a prediction.

The 10%, 25% and 270-minute settings are judgement calls. They are constants at the top of `player_data.py`.

## Data sources

| Source | Used for | Refreshed after |
| --- | --- | --- |
| [Fantasy Premier League API](https://fantasy.premierleague.com/api/bootstrap-static/) | Clubs, players, games, BPS | 1 hour |
| [transfermarkt-api](https://github.com/felipeall/transfermarkt-api) (hosted version) | Market values, photos | 24 hours |
| Premier League website's data service | Shots, passes, tackles, touches | 1 hour |

FPL and Transfermarkt data is saved in `data/`. If a refresh fails, the app uses the saved copy; the main page shows when each was saved. To force a full refresh, delete the files in `data/` and restart the app.

These services are unofficial or undocumented and can change without notice. Check the terms of Transfermarkt and the Premier League before publishing the app, since it also displays their photos and logos.

## Tests

```powershell
.\venv\Scripts\python.exe -m unittest test_player_data
```

## Files

- `app.py`: the Streamlit pages.
- `player_data.py`: downloads, player matching and the prediction.
- `test_player_data.py`: tests for both.
- `docs/superpowers/`: the design document and implementation plan.
- `hello_app.py`, `test_api.py`: early experiments that the app does not use. `test_api.py` is a script that calls football-data.org and needs a `FOOTBALL_DATA_API_KEY` environment variable.
