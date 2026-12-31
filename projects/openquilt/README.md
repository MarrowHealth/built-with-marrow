# OpenQuilt

All your health apps on one page, each one a patch.

![Twelve colored tiles, one per app: sleep, heart rate, steps, food, glucose, weight and more](board.webp)

Click a tile and it opens into a full page of detail, with the rest beside it:

![The sleep tile opened: stages, 14 nights, bed times and overnight heart rate, with the other apps beside it](hero.webp)

That's made-up data for a made-up person who owns far too many gadgets. Yours builds itself from whatever your apps send, whether that's 1 tile or 50.

- **Point at a chart** to read a value.
- **The arrow keys** move between apps, and Escape goes back.
- **Edit board** adds, hides, renames, recolors and reorders tiles. Your choices stay in your browser.

**Just want to look around?** Download this folder and open `index.html`. The demo needs nothing installed.

## Make your own

You need:

- [Marrow](https://marrowhealthapp.com) on your iPhone or Android phone. It gathers what your apps write to Apple Health or Health Connect, plus the apps it connects to directly.
- A computer with Python 3.10 or newer.

### 1. Start a Marrow server on your computer

It keeps a copy of your data on that computer and nowhere else:

```sh
pip install "marrow-mcp[qr]"
marrow-server --port 8800 --data ./data
```

It prints an `agents` line ending in `Bearer` and a long token. Keep that token for step 3.

### 2. Connect Marrow to it

1. On your computer, open the pairing address the server printed. It shows a code.
2. On your phone, on the same Wi-Fi, open Marrow and go to **Connects**, then **AI** (**AI & Exports** on Android), **Self-hosted**, **Your own server**, **Pair a server**.
3. Scan the code.

Stuck? The [full steps](https://github.com/MarrowHealth/marrow-mcp#run-it) are with the server.

### 3. Open your quilt

Download this folder (or clone the repo), then on the same computer:

```sh
MARROW_TOKEN=paste-the-mcp-token python3 serve.py
```

Open <http://127.0.0.1:8900>. Your tiles appear, and the page refreshes every two minutes. Connect another app later and its tile shows up on its own. That's it.

| Option | What it does |
|---|---|
| `--url` | Where your Marrow server is. Default `http://127.0.0.1:8800` |
| `--units metric` | Kilograms, kilometers and liters |
| `--max-hr 185` | Your maximum heart rate, for the zones. Default 190 |
| `--port` | The page's own port. Default 8900 |
| `--routes` | The folder with your GPX files. Default `routes` |

## What gets a tile

There's no fixed list. The page asks your server what it has, then makes:

- **A tile for each kind of data below** that you have.
- **One tile for each app that isn't there yet.** That's a workout like swimming or yoga, the app's own score like Polar's sleep score, or the metric it covers best.

Everything else waits under **Connected, not on your board** in Edit board: HRV, VO2 max, water, or a second tile for an app you already have, like Garmin's Body Battery. Symptoms, mood and medications are left out.

These have a design of their own:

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

A panel only shows up when you have the data for it.

## Good to know

- **An app is missing?** If the server doesn't name it, its data may be under **Connected, not on your board**.
- **A tile has no app name?** Marrow's server only names some apps to whatever is reading it. Type the name you want in **Edit board**, and its logo comes with it if there is one in `logos/`.
- **Want the route on your run?** MCP doesn't carry routes. Export them in Marrow (**Connects**, **Manual**, **Export routes as GPX**) and put the files in a `routes` folder here.
- **Some numbers never leave their app.** WHOOP keeps HRV and Recovery to itself, and Oura keeps Readiness. Dexcom sends glucose to Apple Health three hours late.
- **No sets from Hevy?** They need Hevy Pro and its key in Marrow. Without them you get the workout, not the sets.

## Change it

No build step and no libraries. Any metric already gets a tile from `measure()` in `serve.py`, and any workout from `activity_tile()`. To give one its own design, write a function like `sleep()` and add it to the list in `build()`.

`app.js` has the colors and layout, `charts.js` draws the charts, and `serve.py` turns MCP answers into tiles. A tile in `demo.js` has the same shape as one from `serve.py`, so copy one to start your own. Its `more` list holds the smaller charts and tables.

To add an app's logo, drop a square `name.webp` in `logos/` and add the name to `LOGOS` in `app.js`.

## Your data stays yours

`serve.py` only talks to your own server, only reads, and only answers on your own computer. It never gives your token to the page, and a run's page gets the outline and heights, never coordinates.

---

MIT license. Made by [DukeAidanHall](https://github.com/DukeAidanHall), the developer of Marrow, as part of [Built with Marrow](../../README.md). Made something with it? [Show us](https://github.com/MarrowHealth/built-with-marrow/issues/new?template=submit-project.yml).

The [Barlow](https://github.com/jpt/barlow) typeface is under the SIL Open Font License, in `fonts/OFL.txt`. App names and the logos in `logos/` belong to their owners and are not covered by the MIT license. None of them made or endorsed this.
