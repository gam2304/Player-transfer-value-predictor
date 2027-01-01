# Premier League player value browser: design

Status: approved 2026-12-23

## Intent

Browse every Premier League player in one Streamlit app and see a predicted
value for each, based on their last 10 games. The user has not said what the
app is for; this design assumes personal, local use.

## Decided by the user

- Player and match data come from the Fantasy Premier League (FPL) API.
- Real values come from https://github.com/felipeall/transfermarkt-api.
- The prediction is the Transfermarkt value adjusted for form.
- Form covers the last 10 games.

## Approaches considered

1. Independent model: learn value from stats, compare with Transfermarkt.
   Finds mispriced players, but individual misses can be large.
2. **Picked:** Transfermarkt value adjusted for form. More believable numbers,
   but close to Transfermarkt by design, and the size of the adjustment is
   chosen, not learned.
3. Form only, ignoring the Transfermarkt value: ruled out as too noisy.

## How the prediction works (proposed)

1. Take the last 10 finished league games of the player's current club. Sum the
   player's minutes and FPL bonus-points-system score (`bps`) from the
   gameweeks containing them. `bps` covers all positions: goals, assists,
   saves, tackles, clean sheets and more.
2. Convert to `bps` per 90 minutes.
3. Within each position, fit the expected score for a given Transfermarkt
   value. A EUR 100m player is therefore expected to perform better than a
   EUR 10m one.
4. Form = distance above or below that expectation, in standard deviations.
5. Adjustment = 10% per standard deviation, scaled down for players with fewer
   than 900 minutes, capped at +/-25%.
6. Predicted value = Transfermarkt value x (1 + adjustment).

Players under 270 minutes in those games keep their Transfermarkt value and
are marked "Not enough minutes". Players with no Transfermarkt match are
listed with no value.

The 10%, 25% and 270-minute settings are judgement calls, kept as named
constants. There is no ground truth here, so accuracy cannot be measured.

## App

Changed on 2026-12-23 at the user's request, replacing one filterable table.

- Main page: clubs with their logos, plus a search for a player in any club.
- Club page: its players with picture, last-10 stats and both values. Sortable.
- Player page: picture on the left. On the right, predicted and Transfermarkt
  values, the reason for the change, season stats and the latest 10 games.
- The latest games show stats for the position: shots and accuracy for
  attackers, passes for midfielders, tackles, duels and interceptions for
  defenders, saves for goalkeepers. Wingers that FPL lists as midfielders get
  attacker stats. These do not affect the predicted value.
- "Where they're active": touches, touches in the opponent's box and passes by
  the area they end in, per 90 minutes over the same games. This stands in for
  a heatmap, because no free source checked gives touch locations.
- Shots, passes, tackles and duels come from the Premier League site's own data
  service (undocumented): one call per game played, cached for 1 hour. If it
  fails, the page shows a warning and the remaining columns.
- The URL holds the page, so the browser's Back button and bookmarks work.
- Pictures load from Transfermarkt and logos from the Premier League site.
  Check their terms before publishing the app.

## Data and failure handling

- FPL: public, no key, about 12 calls per refresh, cached for 1 hour.
- Transfermarkt: hosted API, 21 calls spaced 2 seconds apart (about a minute),
  saved to a local file and refreshed when older than 24 hours.
- If a refresh fails, use the last saved file and show its date. With no saved
  file, show a clear error.
- Players are matched on birth date plus name. The closest name wins and each
  Transfermarkt player is used once, which separates twins, even at one club.
- Players FPL marks as unavailable (`u`: sold, loaned out) are left out.
- Both APIs are unofficial or undocumented and can change without notice.

## Files

- `player_data.py`: fetching, matching and the value calculation.
- `app.py`: the Streamlit page.
- `test_player_data.py`: checks for matching and the calculation.
- `requirements.txt`.

`hello_app.py`, `test_api.py` and the sibling `pl_value_predictor2` folder stay
untouched. No new dependencies are needed.

## Not included

Independent price model, value history charts, scheduled refresh, deployment.
