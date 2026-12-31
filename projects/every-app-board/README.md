# Every App, One Board

All your health apps on one page. Tap any tile and it opens into a full page of detail, with the rest beside it.

![Twelve colored tiles, one per app: sleep, heart rate, steps, food, glucose, weight and more](board.webp)

![The sleep tile opened: stages, 14 nights, bed times and overnight heart rate, with the other apps beside it](hero.webp)

The pictures show made-up data for a made-up person who owns far too many gadgets.

## Try the demo

Download this folder and open `index.html`. Nothing to install.

- Click a tile to open it, and point at a chart to read a value. The arrow keys move between apps, and Escape goes back.
- **Edit board** hides, renames and reorders tiles. Your choices stay in your browser.

## Use your own data

You need Python 3.9 or newer and [Marrow](https://marrowhealthapp.com) on your phone. Marrow gathers what your apps write to Apple Health or Health Connect, plus the apps it connects to directly.

**1. Run Marrow's MCP server** on a computer at home. It keeps a copy of your data on that computer and nowhere else:

```sh
pip install "marrow-mcp[qr]"
marrow-server --port 8800 --data ./data
```

**2. Pair your phone.** Open the pairing address it prints, then in Marrow go to **Connects**, **AI**, **Self-hosted**, **Your own server**, **Pair a server**, and scan. ([Full steps](https://github.com/MarrowHealth/marrow-mcp#run-it).)

**3. Start the board** on the same computer, with the MCP token the server printed:

```sh
MARROW_TOKEN=paste-the-mcp-token python3 serve.py
```

Open <http://127.0.0.1:8900>. Tiles appear for whatever data you have, and the page refreshes every two minutes.

| Option | What it does |
|---|---|
| `--url` | Where your Marrow server is. Default `http://127.0.0.1:8800` |
| `--units metric` | Kilograms, kilometers and liters |
| `--max-hr 185` | Your maximum heart rate, for the zones. Default 190 |
| `--port` | The board's own port. Default 8900 |
| `--routes` | The folder with your GPX files. Default `routes` |

## What fills each tile

| Tile | Opens into | In the demo |
|---|---|---|
| Sleep | Last night's stages, 14 nights, bed and wake times, overnight heart rate, your usual night | Oura |
| Resting heart rate | 90 days, weekly averages, breathing rate, blood oxygen or HRV, this week and last | WHOOP |
| Training heart rate | The latest workout minute by minute, time in zones, your last 8 workouts | Polar |
| Steps | Today by hour, 14 days against your target, distance, calories, your usual weekday | Garmin |
| Nutrition | Macros, calories and protein against your targets, when you ate, weekly averages | Cronometer |
| Glucose | The latest day, your typical day, daily and overnight averages, time in range | Dexcom |
| Weight | 90 days, body fat, lean mass, weekly and monthly averages | Withings |
| Blood pressure | 14 readings, 30 reading trends, weekly averages | OMRON |
| Run | Route, splits, heart rate, elevation, your last 8 runs | Strava |
| Ride | Power, heart rate, cadence, your last 8 rides | Peloton |
| Strength | Plates on the bar, every exercise, estimated one rep max, volume, sets by muscle | Hevy |
| Meditation | This week, 30 days, weekly totals, time of day | Muse |

A panel only shows up when you have the data for it.

## Good to know

- **A tile has no app name?** Marrow's server only names some apps to whatever is reading it. Type the name you want in **Edit board**, and its logo comes with it if there is one in `logos/`. To add an app, drop a square `name.webp` in there and add the name to `LOGOS` in `app.js`.
- **Want the route on your run?** MCP doesn't carry routes. Export them in Marrow (**Connects**, **Manual**, **Export routes as GPX**) and put the files in a `routes` folder here. The page gets the outline and the heights only, never coordinates.
- **Some numbers never leave their app.** WHOOP keeps HRV and Recovery to itself, and Oura keeps Readiness. Dexcom sends glucose to Apple Health three hours late.
- **Hevy sets** need Hevy Pro and its key in Marrow. Without them you get the workout, not the sets.
- **Privacy.** The board only reads, only answers on your own computer, and never gives your token to the page.

## Change it

No build step and no libraries. `app.js` has the colors and layout, `charts.js` draws the charts, and `serve.py` turns MCP answers into tiles. A tile in `demo.js` has the same shape as one from `serve.py`, so copy one to start your own. Its `more` list holds the smaller charts and tables.

MIT licensed. The [Barlow](https://github.com/jpt/barlow) typeface is under the SIL Open Font License, in `fonts/OFL.txt`. App names and the logos in `logos/` belong to their owners and are not covered by the MIT license. None of them made or endorsed this.
