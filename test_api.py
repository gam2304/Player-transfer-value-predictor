import os
import requests

API_KEY = os.environ.get("FOOTBALL_DATA_API_KEY")
url = "https://api.football-data.org/v4/competitions/PL/scorers"

response = requests.get(
    url,
    headers={"X-Auth-Token": API_KEY},   # this is how football-data.org checks who you are
    params={"season": 2024, "limit": 5}, # becomes ?season=2024&limit=5 in the URL
)

print("Status:", response.status_code)
data = response.json()

for s in data["scorers"]:
    print(s["player"]["name"], "-", s["goals"], "goals,", s["assists"], "assists")