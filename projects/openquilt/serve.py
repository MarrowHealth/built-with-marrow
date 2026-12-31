#!/usr/bin/env python3
"""OpenQuilt: serve the page, and fill it from your own Marrow server.

    python3 serve.py                          # the demo, made-up data
    python3 serve.py --data ./data            # your data, from the marrow-server that keeps ./data
    MARROW_TOKEN=... python3 serve.py --url http://192.168.1.20:8800      # a server somewhere else

It asks Marrow's MCP server what it has (data_quality lists every metric and
its apps), then builds a tile for each app it finds. Twelve kinds of data have
a design of their own. Everything else uses measure(), activity() or brand().
It only reads. The token stays in this process and is never sent to the page.
Python 3.9 or newer, standard library only.
"""
import argparse
import ipaddress
import json
import math
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache, partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
PAGE = {"index.html", "style.css", "app.js", "charts.js", "demo.js"}
KEEP_S = 60          # how long an answer is reused
MI, LB, OZ = 1609.344, 2.2046226, 29.5735
ZONES = [.5, .6, .7, .8, .9]    # shares of your maximum heart rate


# The metric each designed tile is about, so it is not offered twice.
MAIN = {"steps": ["step_count"], "recovery": ["resting_heart_rate"], "weight": ["body_mass"], "glucose": ["blood_glucose"],
        "pressure": ["blood_pressure_systolic", "blood_pressure_diastolic"], "mind": ["mindful_session"], "food": ["dietary_energy_consumed"]}
# Metrics whose day is a total. Any other day is an average.
TOTALS = re.compile(r"^dietary_|energy|^apple_(exercise|move|stand)_time|^distance_|^step_count|^flights|stroke_count|push_count|^number_of"
                    r"|beverages|insulin|daylight|_(meters|km|kcal|kj|steps|load|tss|carbs|bolus)$")
NAMES = {"v_o2_max": "VO2 max", "vo2max": "VO2 max", "heart_rate_variability_s_d_n_n": "HRV", "heart_rate_variability_r_m_s_s_d": "HRV", "heart_rate_variability_rmssd": "HRV", "hrv": "HRV", "oxygen_saturation": "Blood oxygen",
         "spo2": "Blood oxygen", "body_mass_index": "BMI", "basal_energy_burned": "Resting calories", "active_energy_burned": "Active calories",
         "active_kcal": "Active calories", "resting_hr": "Resting heart rate", "distance_walking_running": "Distance on foot",
         "apple_sleeping_wrist_temperature": "Wrist temperature", "body_mass": "Weight", "lean_body_mass": "Lean mass", "body_fat_percentage": "Body fat", "stress_avg": "Stress", "dietary_fat_total": "Fat",
         "dietary_carbohydrates": "Carbs", "distance_cycling": "Distance by bike", "dietary_energy_consumed": "Calories", "meters": "Distance", "tss": "TSS", "ctl": "CTL", "kj": "Work"}
# Where a record sits when no app wrote it, or Marrow does not say which did.
NOT_APPS = {"", "iphone", "ipad", "phone", "android", "marrow", "health", "applehealth", "healthconnect"}


class MarrowError(Exception):
    """Something to show on the page in plain words."""


class Marrow:
    """The few lines of MCP this needs: JSON-RPC over one HTTP address."""

    def __init__(self, url, token):
        base = url.rstrip("/")
        self.url = base if base.endswith("/mcp") else base + "/mcp"
        self.token, self.n, self.kept, self.since = token, 0, {}, 0
        # A proxy or VPN set up on this computer has no business with an address at home.
        host = urlparse(self.url).hostname or ""
        try:
            home = ipaddress.ip_address(host).is_private
        except ValueError:
            home = host == "localhost" or "." not in host or host.endswith(".local")
        self.open = (urllib.request.build_opener(urllib.request.ProxyHandler({})) if home else urllib.request.build_opener()).open

    def rpc(self, method, params):
        self.n += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode()
        req = urllib.request.Request(self.url, data=body, headers={
            "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {self.token}"})
        try:
            with self.open(req, timeout=60) as r:
                answer = json.loads(r.read())
        except urllib.error.HTTPError as e:
            e.close()
            raise MarrowError("Marrow refused the token. Use the MCP token the server prints when it starts."
                              if e.code == 401 else f"Marrow answered with an error ({e.code}).")
        except (OSError, ValueError):
            raise MarrowError("Can't reach your Marrow server. Check that it is running and that --url is right.")
        if "error" in answer:
            raise MarrowError("Marrow answered: " + str(answer["error"].get("message", "error")))
        return answer["result"]

    def hello(self):
        if time.time() - self.since > KEEP_S:      # a tile switched on right after a refresh only asks for what is new
            self.kept, self.since = {}, time.time()
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "openquilt", "version": "1"}})

    def tool(self, name, **args):
        """The tool's answer, or None when Marrow has nothing under that name.
        Several tiles ask the same thing, so one refresh asks it once."""
        key = json.dumps([name, args], sort_keys=True)
        if key not in self.kept:
            self.kept[key] = self.ask(name, args)
        return self.kept[key]

    def ask(self, name, args):
        result = self.rpc("tools/call", {"name": name, "arguments": args})
        if result.get("isError"):
            return None
        if "structuredContent" in result:
            return result["structuredContent"]
        return json.loads(result["content"][0]["text"])

    def daily(self, metric, days, today):
        got = self.tool("metric_daily", metric=metric, days=days) or {}
        first = (date.fromisoformat(today) - timedelta(days=days - 1)).isoformat()
        return {d: v for d, v in sorted((got.get("days") or {}).items()) if first <= d <= today}

    def samples(self, metric, first, last, pages=6):
        """Single records between two days, oldest first."""
        out, before = [], None
        for _ in range(pages):
            args = {"metric": metric, "from": first, "to": last, "limit": 1000}
            got = self.tool("metric_samples", **args, **({"before": before} if before else {})) or []
            out += got
            if len(got) < 1000:
                break
            before = got[-1].get("cursor") or got[-1]["start"]
        return sorted(out, key=lambda r: when(r["start"]))

    def between(self, metric, a, b):
        """Single records of one night or workout, oldest first. Read backwards from its end,
        because a watch can write one every second and a whole day of those is a lot."""
        out, before = [], f"{b:%Y-%m-%d %H:%M:%S %z}"
        for _ in range(60):
            got = self.tool("metric_samples", **{"metric": metric, "from": (a - timedelta(hours=1)).date().isoformat(), "to": b.date().isoformat(),
                                                 "limit": 1000, "before": before}) or []
            out += got
            if len(got) < 1000 or when(got[-1]["start"]) < a - timedelta(hours=1):
                break
            before = got[-1].get("cursor") or got[-1]["start"]
        return sorted(out, key=lambda r: when(r["start"]))


@lru_cache(maxsize=200_000)
def when(stamp):
    """2026-12-30 07:15:00 -0500, as a time."""
    return datetime.fromisoformat(f"{stamp[:19]}{stamp[20:23]}:{stamp[23:25]}")


def nice(day):
    return f"{day.day} {day:%b}"


def hours(minutes):
    minutes = round(minutes)
    return f"{minutes // 60}h {minutes % 60:02d}m"


def clock(seconds):
    seconds = round(seconds)
    h, m, s = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def mean(values):
    values = list(values)
    return sum(values) / len(values)


def source_of(rows):
    """The app behind the newest record, where Marrow names it."""
    name = (rows[-1].get("source") or "") if rows else ""
    return "" if name in ("Other app", "Health", "Apple Health", "Health Connect") else name


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def plain(name):
    """Garmin Forerunner 265 and garmin are one app to the board."""
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def label_of(key):
    return NAMES.get(key) or re.sub(r"^(apple|dietary)_", "", key).replace("_", " ").capitalize()


def group_of(key):
    for group, words in (("Fuel", "dietary|beverage|carbs|insulin|bolus"), ("Recover", "sleep|resting|variab|hrv|respir|oxygen|spo2|recovery|stress|battery|mindful|wrist"),
                         ("Body", "body|blood|glucose|height|waist|temperature|lean|forced|inhaler|electro"), ("More", "audio|sound|headphone|daylight|uv_|hand|tooth")):
        if re.search(words, key):
            return group
    return "Move"


def panel(title, chart=None, value=None, table=None):
    """One of the smaller charts or tables of an opened tile. None when there is nothing to draw."""
    if chart and len(chart.get("values") or chart.get("pairs") or chart.get("rows") or []) < 2 or not (chart or table):
        return None
    return {"title": title, **({"value": value} if value else {}), **({"chart": chart} if chart else {"table": table})}


def some(panels, most=4):
    return [p for p in panels if p][:most]


def dated(kind, days, show=lambda x: x, want=4, **more):
    """A chart of {day: value}, with its dates under it and in the readout."""
    keys = [date.fromisoformat(d) for d in days]
    return {"type": kind, "values": [show(v) for v in days.values()], "names": [f"{d:%a} {nice(d)}" for d in keys],
            "labels": spread([nice(d) for d in keys], len(keys), want), **more}


def plural(n, word="day"):
    return f"{n} {word}{'' if n == 1 else 's'}"


def last(days, n):
    return dict(list(days.items())[-n:])


def spread(labels, count, want=4):
    """A few evenly spaced labels: [[index, text], ...]."""
    if count <= want:
        return [[i, labels[i]] for i in range(count)]
    return [[round(i * (count - 1) / (want - 1)), labels[round(i * (count - 1) / (want - 1))]] for i in range(want)]


def one_device(rows, amount=lambda r: r["value"]):
    """A phone and a watch both count the same walk. Take the larger one."""
    by = defaultdict(float)
    for r in rows:
        by[r.get("source")] += amount(r)
    return max(by.values(), default=0)


class Board:
    def __init__(self, marrow, units, max_hr, routes):
        self.m, self.us, self.max_hr, self.routes = marrow, units == "us", max_hr, routes

    # Units. Marrow keeps meters, kilograms and milliliters.
    def distance(self, meters):
        return f"{meters / (MI if self.us else 1000):.1f}"

    def weight(self, kg):
        return kg * LB if self.us else kg

    @property
    def far(self):
        return "mi" if self.us else "km"

    @property
    def heavy(self):
        return "lb" if self.us else "kg"

    def build(self, want=()):
        """The whole board. want: tiles switched on in Edit board that are not on by themselves."""
        self.m.hello()
        quality = self.m.tool("data_quality", days=60) or {}
        self.today = quality.get("today") or date.today().isoformat()
        self.day = date.fromisoformat(self.today)
        self.targets = (self.m.tool("targets") or {}).get("targets") or {}
        self.sessions = [w for w in self.m.tool("workouts", days=60) or [] if w.get("start") and w.get("end")]
        self.sessions.sort(key=lambda w: when(w["start"]), reverse=True)
        tiles = []
        for make in (self.sleep, self.recovery, self.training, self.steps, self.food, self.glucose,
                     self.body, self.pressure, self.run, self.ride, self.strength, self.mind):
            tile = self.attempt(make)
            if tile:
                tiles.append(tile)
        for id, about, make, on in self.others(tiles, quality.get("metrics") or []):
            tile = self.attempt(make) if on or id in want else {}
            if tile is not None:
                tiles.append({**about, **tile, "id": id, **({} if on else {"off": True})})
        return {"live": True, "when": f"{self.day:%a} {nice(self.day)}, {datetime.now():%H:%M}", "tiles": tiles}

    @staticmethod
    def attempt(make):
        try:
            return make()
        except MarrowError:
            raise
        except Exception as e:        # one odd record must not take the whole board down
            print(f"skipped {getattr(make, '__name__', 'a tile')}: {type(e).__name__}: {e}", file=sys.stderr)

    # Everything beyond the designed tiles.

    def others(self, tiles, metrics):
        """What else the server has: [(id, name and group, how to build it, on by itself), ...]
        On by itself: one tile for each app that has none yet, and workouts whose app has no
        name. A second tile for the same app waits in Edit board, with everything else."""
        ids, out = {t["id"] for t in tiles}, []
        here = {plain(t["app"]) for t in tiles if t["app"]}
        if any(not t["app"] and t["id"] != "strength" for t in tiles):
            here.add("otherapp")
        new = lambda app: plain(app) not in NOT_APPS and not any(plain(app).startswith(x) or x.startswith(plain(app)) for x in here)
        shown = lambda app: "" if plain(app) in NOT_APPS | {"otherapp"} else app

        def add(id, app, metric, group, make, on):
            on = on and (not shown(app) or new(app))
            out.append((slug(id), {"app": shown(app), "metric": metric, "group": group}, make, on))
            if on and plain(app) not in NOT_APPS:
                here.add(plain(app))

        # A tile per activity: swims, hikes, yoga, and runs from a second app.
        done = {word for word, id in (("running", "run"), ("cycling", "ride"), ("strength", "strength")) if id in ids}
        first = {(w.get("source") or "", word) for word in ("running", "cycling") if word in done for w in [self.latest(word)]}
        for key in dict.fromkeys((w.get("source") or "", self.activity(w)) for w in self.sessions):
            app, name = key
            word = next((x for x in done if x in name.lower()), None)
            if (app, word) in first:
                continue
            on = not word or new(app)
            add(f"act-{name}-{app}", app, name, "Move", partial(self.activity_tile, name, app), on)
            done.add(name.lower())

        latest = [q for q in metrics if q["latest_day"] >= self.days_back(59)]
        used = {k for t in ids for k in MAIN.get(t, [])}
        # An app Marrow connects to directly names its own metrics: garmin_stress_avg, polar_sleep_score.
        brands = defaultdict(list)
        for q in latest:
            app = (q.get("sources") or [""])[0]
            if "_" in q["key"] and not q["key"].startswith("apple_") and plain(app).startswith(q["key"].split("_")[0]):
                brands[app].append(q)
        for app, qs in brands.items():
            qs.sort(key=lambda q: -q["days_with_data"])
            used |= {q["key"] for q in qs}
            add(f"app-{app}", app, self.own(qs[0]), group_of(qs[0]["key"]), partial(self.brand, qs), True)
            for q in qs[1:]:
                add("m-" + q["key"], app, self.own(q), group_of(q["key"]), partial(self.measure, q["key"], q["unit"], self.own(q)), False)

        # An app with no tile yet gets its best covered metric.
        by_app = defaultdict(list)
        asleep = {r.get("source") for r in self.m.samples("sleep_analysis", self.days_back(6), self.today, 2) if "Asleep" in str(r["value"])}
        for app in asleep:
            by_app[app].append(({"key": "sleep_analysis", "unit": "min", "days_with_data": 1e6}, False))
        rest = sorted((q for q in latest if q["key"].split("_")[0] and not any(q in x for x in brands.values())), key=lambda q: -q["days_with_data"])
        for q in rest:
            for app in q.get("sources") or []:
                by_app[app].append((q, len(q["sources"]) == 1 and q["key"] not in used))
        for app, found in by_app.items():
            if not new(app):
                continue
            q, alone = next((x for x in found if x[1] or x[0]["key"] == "sleep_analysis"), found[0])
            name = "Sleep" if q["key"] == "sleep_analysis" else label_of(q["key"])
            if alone:
                used.add(q["key"])
            add(("m-" + q["key"]) if alone else f"src-{app}-{q['key']}", app, name, group_of(q["key"]),
                partial(self.measure, q["key"], q["unit"], name, None if alone else app), True)

        for q in rest:
            if q["key"] not in used:
                add("m-" + q["key"], (q.get("sources") or [""])[0], label_of(q["key"]), group_of(q["key"]),
                    partial(self.measure, q["key"], q["unit"], label_of(q["key"])), False)
        return list({x[0]: x for x in reversed(out)}.values())[::-1]

    @staticmethod
    def own(q):
        """garmin_stress_avg, said without the garmin."""
        return label_of(q["key"].split("_", 1)[1])

    def shows(self, key, unit):
        """How to show a metric Marrow keeps in its own units: (convert, unit, digits)."""
        unit = str(unit or "")
        per = {"count/min": (1, "bpm" if "heart" in key else "per min", 0 if "heart" in key else 1), "count": (1, "", 1), "kcal": (1, "kcal", 0),
               "ms": (1, "ms", 0), "s": (1, "s", 1), "min": (1, "min", 0), "mg": (1, "mg", 0), "g": (1, "g", 0), "W": (1, "W", 0)}
        if unit == "m" and re.search("distance|meters", key):
            return (lambda x: x / (MI if self.us else 1000)), self.far, 1
        if unit == "m":
            return (lambda x: x * (39.3701 if self.us else 100)), "in" if self.us else "cm", 1
        if unit == "kg":
            return self.weight, self.heavy, 1
        if unit.lower() == "ml":
            return (lambda x: x / (OZ if self.us else 1000)), "oz" if self.us else "L", 0 if self.us else 1
        if unit in ("degC", "°C", "C"):
            return (lambda x: x * 1.8 + 32 if self.us else x), "°F" if self.us else "°C", 1
        if unit == "m/s":
            return (lambda x: x * (2.23694 if self.us else 3.6)), "mph" if self.us else "km/h", 1
        times, name, digits = per.get(unit, (1, {"dBASPL": "dB"}.get(unit, "" if "·" in unit or "*" in unit else unit), 1))
        return (lambda x: x * times), name, digits

    def by_source(self, key, app):
        """One app's own days, for a metric several apps write."""
        rows, asleep = self.m.samples(key, self.days_back(29), self.today), key == "sleep_analysis"
        cut, by = rows[0]["start"][:10] if len(rows) >= 6000 else "", defaultdict(list)
        for r in rows:
            if (r.get("source") or "") == app and r["start"][:10] > cut and (not asleep or "Asleep" in str(r["value"])):
                by[r["end" if asleep else "start"][:10]].append((when(r["end"]) - when(r["start"])).total_seconds() / 60 if asleep else r["value"])
        return {d: sum(v) if asleep or TOTALS.search(key) else mean(v) for d, v in sorted(by.items()) if d <= self.today}

    def measure(self, key, unit, name, app=None):
        """A tile for any metric at all."""
        turn, unit, digits = self.shows(key, unit)
        got = self.by_source(key, app) if app is not None else self.m.daily(key, 90, self.today)
        days = {d: round(turn(v), digits) if digits else round(turn(v)) for d, v in got.items()}
        if not days:
            return None
        asleep, total = key == "sleep_analysis", bool(TOTALS.search(key)) or key == "sleep_analysis"
        say = hours if asleep else lambda x: f"{x:,.{digits}f}".removesuffix(".0") + ("%" if unit == "%" else f" {unit}" if unit else "")
        at, v, kind = datetime.fromisoformat(list(days)[-1]), list(days.values()), "bars" if total else "line"
        draw = {"format": "hm"} if asleep else {"unit": unit}
        month, week, ago = [x for d, x in days.items() if d >= self.days_back(29)], self.weeks(days, 12), self.ago(at)
        new, old = ([x for d, x in days.items() if self.days_back(p) <= d <= self.days_back(q)] for p, q in ((6, 0), (13, 7)))
        shift = round(100 * (mean(new) / mean(old) - 1)) if new and old and mean(old) else None
        stats = ([[say(mean(new)), "7 day average"]] if new else []) + ([[say(mean(month)), "30 day average"]] if month else [])
        stats += [[say(max(v)), "Highest"], [say(min(v)), "Lowest"]]
        if shift is not None:
            stats.append([f"{shift:+}%" if shift else "Same", "Against the week before"])
        stats.append([f"{len(month)} of 30", "Days with data"])
        named = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
        usual = [[x for d, x in days.items() if d < self.today and date.fromisoformat(d).weekday() == i] for i in range(7)]
        rows = [r for r in self.m.samples(key, list(days)[-1], list(days)[-1], 1) if isinstance(r["value"], (int, float)) and app in (None, r.get("source") or "")]
        months = defaultdict(list)
        for d, x in days.items():
            months[d[:7]].append(x)
        trim = lambda x: round(x, 1)
        more = some([
            panel(f"Weekly average, {len(week)} weeks", dated("line", week, trim, **draw), say(list(week.values())[-1])) if week else None,
            panel("Your usual weekday", {"type": "bars", "plain": True, **draw, "values": [trim(mean(x)) if x else 0 for x in usual], "names": [x + "s" for x in named],
                                         "labels": [[i, x[:3]] for i, x in enumerate(named)]}) if len(days) > 13 else None,
            panel("Latest readings", table={"head": ["", "Reading"], "rows": [[f"{nice(when(r['start']))}, {when(r['start']):%H:%M}", say(turn(r["value"]))] for r in rows[:-5:-1]]}) if rows else None,
            panel("By month", table={"head": ["", "Average", "Highest"], "rows": [[f"{date.fromisoformat(m + '-01'):%B}", say(mean(x)), say(max(x))] for m, x in sorted(months.items(), reverse=True)[:4]]}),
            ])
        big = hours(v[-1]) if asleep else say(v[-1]).removesuffix("%" if unit == "%" else f" {unit}") + ("%" if unit == "%" else "")
        unit = "" if asleep or unit == "%" else unit
        n = len(days) if not total else min(len(days), 30)
        return {"big": big, "unit": unit, "note": f"{unit} {ago}".strip(), "detail": ago + (" so far" if ago == "today" and total and not asleep else ""),
                "title": f"{name}, {plural(n)}", "stats": stats, "more": more,
                "chart": dated(kind, last(days, 14), **draw), "hero": dated(kind, last(days, n), want=5, **draw)}

    def brand(self, qs):
        """One app's own metrics together: the best covered one large, the others around it."""
        tile, name = self.measure(qs[0]["key"], qs[0]["unit"], self.own(qs[0])), lambda q: self.own(q)
        if not tile or len(qs) < 2:
            return tile
        panels, stats = [], []
        for q in qs[1:9]:
            turn, unit, digits = self.shows(q["key"], q["unit"])
            days = {d: round(turn(v), digits) for d, v in self.m.daily(q["key"], 30, self.today).items()}
            if not days:
                continue
            v = f"{list(days.values())[-1]:,.{digits}f}".removesuffix(".0") + ("%" if unit == "%" else f" {unit}" if unit else "")
            stats.append([v, name(q)])
            panels.append(panel(f"{name(q)}, {plural(len(days))}", dated("bars" if TOTALS.search(q["key"]) else "line", days, unit=unit), v))
        return {**tile, "stats": (stats[:6] + tile["stats"])[:8], "more": some(panels + tile["more"])}

    def activity_tile(self, name, app):
        """A tile for any kind of workout."""
        mine = [w for w in self.sessions if self.activity(w) == name and (w.get("source") or "") == app]
        length = lambda w: (when(w["end"]) - when(w["start"])).total_seconds() / 60
        w, back = mine[0], mine[:8][::-1]
        a, b = when(w["start"]), when(w["end"])
        beats, kcal = self.inside("heart_rate", a, b), self.amount_inside("active_energy", a, b)
        hr = lambda x: [r["value"] for r in self.inside("heart_rate", when(x["start"]), when(x["end"]))]
        month = [length(x) for x in mine if when(x["start"]).date().isoformat() >= self.days_back(29)]
        stats = ([[f"{mean(r['value'] for r in beats):.0f} bpm", "Average HR"], [f"{max(r['value'] for r in beats):.0f} bpm", "Peak HR"]] if beats else [])
        stats += ([[f"{kcal:,.0f}", "Active kcal"]] if kcal else []) + [[str(len(month)), "Times in 30 days"], [hours(sum(month)) if sum(month) >= 60 else f"{sum(month):.0f} min", "In 30 days"],
                  [f"{max(map(length, mine)):.0f} min", "Longest"], [f"{mean(map(length, mine)):.0f} min", "Usual length"]]
        week = {self.days_back(7 * i): round(sum(length(x) for x in mine if self.days_back(7 * i + 6) <= when(x["start"]).date().isoformat() <= self.days_back(7 * i))) for i in range(7, -1, -1)}
        chart = {"type": "bars", "unit": "min", "values": [round(length(x)) for x in back], "names": [nice(when(x["start"])) for x in back],
                 "labels": [[i, nice(when(x["start"]))] for i, x in enumerate(back)]}
        return {"big": f"{length(w):.0f}", "unit": "min", "note": f"min {self.ago(a)}", "detail": self.ago(a), "updated": f"{nice(a)}, {a:%H:%M}",
                "title": "Heart rate during the workout" if len(beats) >= 5 else "Your last sessions, minutes", "stats": stats, "chart": chart,
                **({"hero": self.trace(beats, a, b, "bpm")} if len(beats) >= 5 else {}),
                "more": some([
                    panel(f"Minutes, last {plural(len(back), 'session')}", chart) if len(beats) >= 5 else None,
                    panel("Minutes a week, 8 weeks", {**dated("bars", week, unit="min"), "plain": True, "names": [f"Week to {nice(date.fromisoformat(d))}" for d in week]}),
                    panel("Recent sessions", table={"head": ["", "Started", "Length", "Avg HR"], "rows": [
                        [nice(when(x["start"])), f"{when(x['start']):%H:%M}", f"{length(x):.0f} min", f"{mean(hr(x)):.0f}" if hr(x) else ""] for x in mine[:4]]})])}

    def ago(self, start):
        gap = (self.day - start.date()).days
        return "today" if gap == 0 else "yesterday" if gap == 1 else nice(start)

    def days_back(self, n):
        return (self.day - timedelta(days=n)).isoformat()

    def inside(self, metric, a, b):
        return [r for r in self.m.between(metric, a, b) if isinstance(r["value"], (int, float)) and when(r["start"]) < b and when(r["end"]) >= a]

    def amount_inside(self, metric, a, b):
        def part(r):
            s, e = when(r["start"]), when(r["end"])
            long = (e - s).total_seconds()
            return r["value"] * ((min(e, b) - max(s, a)).total_seconds() / long if long > 0 else 1)
        return one_device(self.inside(metric, a, b), part)

    def slots(self, rows, a, b, n):
        """Readings between two times, averaged into n even steps: [(minutes from the start, value), ...]."""
        sec, into = max((b - a).total_seconds(), 1), defaultdict(list)
        for r in rows:
            into[min(n - 1, max(0, int((when(r["start"]) - a).total_seconds() / sec * n)))].append(r["value"])
        return [(i * sec / 60 / n, mean(v)) for i, v in sorted(into.items())]

    def trace(self, rows, a, b, unit, by_clock=False):
        """A line through a night or a workout."""
        got = self.slots(rows, a, b, max(5, min(60, round((b - a).total_seconds() / 60))))
        name = lambda m: f"{a + timedelta(minutes=m):%H:%M}" if by_clock else f"{m:.0f} min"
        names = [name(m) for m, _ in got]
        return {"type": "line", "values": [round(v) for _, v in got], "unit": unit, "names": names, "labels": spread(names, len(names))}

    def weeks(self, days, n):
        """Weekly averages of {day: value}, oldest first, keyed by each week's last day."""
        out = {}
        for i in range(n - 1, -1, -1):
            v = [x for d, x in days.items() if self.days_back(7 * i + 6) <= d <= self.days_back(7 * i)]
            if v:
                out[self.days_back(7 * i)] = mean(v)
        return out

    def two_weeks(self, rows):
        """A table of this week beside last week. rows: [(label, {day: value}, how to show it), ...]"""
        out = []
        for label, days, show in rows:
            new, old = ([v for d, v in days.items() if self.days_back(a) <= d <= self.days_back(b)] for a, b in ((6, 0), (13, 7)))
            if new or old:
                out.append([label, show(mean(new)) if new else "", show(mean(old)) if old else ""])
        return {"head": ["", "This week", "Last week"], "rows": out[:4]} if out else None

    def nights(self):
        return [n for n in self.m.tool("sleep_log", days=15) or [] if n.get("night_hours", n["asleep_hours"])][-14:]

    def sleep(self):
        nights = self.nights()
        if not nights:
            return None
        last = nights[-1]
        rows = self.m.samples("sleep_analysis", last["bedtime"][:10], last["wake"][:10])
        names = {"AsleepCore": "Light", "AsleepDeep": "Deep", "AsleepREM": "REM", "AsleepUnspecified": "Light", "Awake": "Awake"}
        bed, wake = last["bedtime"], last["wake"]
        parts = defaultdict(list)
        for r in rows:
            stage = names.get(str(r["value"]).replace("HKCategoryValueSleepAnalysis", ""))
            if stage and r["end"][:16] > bed and r["start"][:16] < wake:
                parts[r.get("source")].append((when(r["start"]), when(r["end"]), stage))
        if not parts:
            return None
        # Two devices can record one night. Draw the one with the most stages.
        source, night = max(parts.items(), key=lambda p: (len({s for _, _, s in p[1]}), len(p[1])))
        night.sort()
        a, b = night[0][0], max(e for _, e, _ in night)
        minute = lambda t: round((t - a).total_seconds() / 60)
        total = max(minute(b), 1)
        asleep = last.get("night_hours", last["asleep_hours"]) * 60
        st = last["stages_min"]
        marks = [[0, f"{a:%H:%M}"]] + [[minute(a + timedelta(hours=h)), f"{a + timedelta(hours=h):%H:%M}"]
                                       for h in range(2, 24, 2) if h * 60 < total - 50] + [[total, f"{b:%H:%M}"]]
        stats = [[hours(st[k]), n] for k, n in (("rem", "REM"), ("deep", "Deep")) if st.get(k)]
        stats += [[hours(total), "In bed"]] + ([[hours(st["core"]), "Light"]] if st.get("core") else [])
        stats += [[f"{st.get('awake', 0)}m", "Awake"], [f"{min(100, round(100 * asleep / total))}%", "Efficiency"],
                  [hours(mean(n["asleep_hours"] for n in nights[-7:]) * 60), "7 day average"]]
        beats = self.inside("heart_rate", a, b)
        if beats:
            stats.append([f"{min(r['value'] for r in beats):.0f} bpm", "Lowest heart rate"])
        slept = {n["night"]: n.get("night_hours", n["asleep_hours"]) * 60 for n in nights}
        # Bed and wake as minutes after 18:00 the evening before.
        evening = lambda n, k: round((datetime.fromisoformat(n[k]) - datetime.fromisoformat(n["night"]) + timedelta(hours=6)).total_seconds() / 60)
        spans = [[evening(n, "bedtime"), evening(n, "wake")] for n in nights]
        usual = [[label, hours(st.get(k, 0)), hours(mean(n["stages_min"].get(k, 0) for n in nights))]
                 for k, label in (("deep", "Deep"), ("rem", "REM"), ("core", "Light")) if st.get(k)]
        goal = self.targets.get("sleep_hours")
        more = some([
            panel(f"Asleep, {len(nights)} nights", dated("bars", slept, format="hm", **({"target": goal * 60} if goal else {})), hours(mean(slept.values())) + " avg"),
            panel("Bed and wake times", {**dated("span", slept), "base": 1080, "pairs": spans}),
            panel("Heart rate overnight", self.trace(beats, a, b, "bpm", True), f"{mean(r['value'] for r in beats):.0f} bpm avg") if beats else None,
            panel("Against your usual night", table={"head": ["", "This night", f"{len(nights)} night avg"],
                                                     "rows": usual + [["Asleep", hours(asleep), hours(mean(slept.values()))]]}),
            panel("Breathing rate, 14 nights", dated("line", self.m.daily("respiratory_rate", 14, self.today), lambda x: round(x, 1)))])
        return {"id": "sleep", "more": more, "app": source_of([{"source": source}]), "metric": "Sleep", "big": hours(asleep),
                "detail": "asleep " + ("last night" if last["night"] == self.today else self.ago(b)), "title": "Sleep stages",
                "updated": f"{a:%H:%M} to {b:%H:%M}", "stats": stats,
                "chart": {"type": "stages", "minutes": total, "from": a.hour * 60 + a.minute, "labels": marks,
                          "segments": [[s, minute(x), minute(y)] for x, y, s in night]}}

    def hrv(self):
        """Health Connect keeps another kind of HRV than Apple Health."""
        return next((x for x in ("heart_rate_variability", "heart_rate_variability_rmssd") if self.m.daily(x, 14, self.today)), "heart_rate_variability")

    def recovery(self):
        days = self.m.daily("resting_heart_rate", 90, self.today)
        if not days:
            return None
        keys = list(days)[-14:]
        v = [round(days[k]) for k in keys]
        stats = []
        for metric, show, label in (("respiratory_rate", "{:.1f}", "Breaths per min"), ("blood_oxygen", "{:.0f}%", "Blood oxygen"),
                                    (self.hrv(), "{:.0f} ms", "HRV")):
            got = self.m.daily(metric, 7, self.today)
            if got:
                stats.append([show.format(list(got.values())[-1]), label])
        every = list(days.values())
        stats += [[f"{mean(v[-7:]):.0f} bpm", "Average of 7"], [f"{mean(every):.0f} bpm", f"Average of {len(every)}"],
                  [f"{min(every):.0f} bpm", "Lowest"], [f"{max(every):.0f} bpm", "Highest"]]
        breath, oxygen, hrv = (self.m.daily(x, 14, self.today) for x in ("respiratory_rate", "blood_oxygen", self.hrv()))
        week, tenth = self.weeks(days, 12), lambda x: round(x, 1)
        more = some([
            panel("HRV, 14 days", dated("line", hrv, round, unit="ms"), f"{mean(hrv.values()):.0f} ms avg") if hrv else None,
            panel("Breathing rate, 14 days", dated("line", breath, tenth, unit="per min"), f"{mean(breath.values()):.1f} avg") if breath else None,
            panel("Blood oxygen, 14 days", dated("line", oxygen, tenth, unit="%"), f"{mean(oxygen.values()):.0f}% avg") if oxygen and not hrv else None,
            panel(f"Weekly average, {len(week)} weeks", dated("line", week, tenth, unit="bpm"), f"{list(week.values())[-1] - list(week.values())[0]:+.1f} bpm") if week else None,
            panel("This week and last", table=self.two_weeks([
                ("Resting HR", days, "{:.1f} bpm".format), ("HRV", hrv, "{:.0f} ms".format), ("Breathing", breath, "{:.1f}".format),
                ("Blood oxygen", oxygen, "{:.1f}%".format), ("Asleep", {n["night"]: n["asleep_hours"] * 60 for n in self.nights()}, hours)]))])
        rows = self.m.samples("resting_heart_rate", keys[-1], keys[-1], 1)
        return {"id": "recovery", "more": more, "hero": dated("line", days, round, 5, unit="bpm"), "app": source_of(rows), "metric": "Resting heart rate", "short": "Resting HR", "big": str(v[-1]),
                "unit": "bpm", "note": "bpm resting", "detail": "resting, " + self.ago(datetime.fromisoformat(keys[-1])),
                "title": f"Resting heart rate, {len(days)} days", "stats": stats,
                "chart": {"type": "line", "values": v, "labels": spread([nice(date.fromisoformat(k)) for k in keys], len(keys))}}

    def effort(self, w):
        """Heart rate over one workout: its readings and the seconds in each zone."""
        a, b = when(w["start"]), when(w["end"])
        rows = self.inside("heart_rate", a, b)
        if len(rows) < 5:
            return None
        most = defaultdict(list)       # two straps on one body: keep the busier one
        for r in rows:
            most[r.get("source")].append(r)
        rows, zone = max(most.values(), key=len), [0.0] * 5
        for r, after in zip(rows, rows[1:] + [None]):
            end = when(after["start"]) if after else b
            sec = max(0, min((end - when(r["start"])).total_seconds(), 120))
            zone[max([i for i, f in enumerate(ZONES) if r["value"] / self.max_hr >= f], default=0)] += sec
        return rows, zone

    def training(self):
        done = [(w, e) for w in self.sessions[:12] for e in [self.effort(w)] if e][:8]
        if not done:
            return None
        w, (rows, zone) = done[0]
        a, b = when(w["start"]), when(w["end"])
        bpm = lambda e: [r["value"] for r in e[0]]
        hard = lambda e: round((e[1][3] + e[1][4]) / 60)
        long = lambda w: f"{(when(w['end']) - when(w['start'])).total_seconds() / 60:.0f} min"
        edge = [math.ceil(f * self.max_hr) for f in ZONES] + [None]
        ranges = [f"{edge[i]} to {edge[i + 1] - 1}" if edge[i + 1] else f"{edge[i]} up" for i in range(5)]
        ranges[0] = f"under {edge[1]}"
        v, back = bpm(done[0][1]), done[::-1]
        kcal, week = self.amount_inside("active_energy", a, b), [d for d in done if when(d[0]["start"]).date().isoformat() >= self.days_back(6)]
        under = {"names": [f"{self.activity(w)}, {nice(when(w['start']))}" for w, _ in back],
                 "labels": [[i, nice(when(w["start"]))] for i, (w, _) in enumerate(back)]}
        stats = [[f"{max(v):.0f} bpm", "Peak"], [long(w), "Workout"], [f"{hard(done[0][1])} min", "Zone 4 and up"], [f"{min(v):.0f} bpm", "Lowest"]]
        stats += ([[f"{kcal:.0f}", "Active kcal"]] if kcal else []) + ([[f"{sum(hard(e) for _, e in week)} min", "Hard minutes, 7 days"]] if len(week) > 1 else [])
        stats += [[str(sum(when(s["start"]).date().isoformat() >= self.days_back(6) for s in self.sessions)), "Workouts, 7 days"]]
        return {"id": "training", "app": source_of(rows), "metric": "Training heart rate", "short": "Training HR",
                "big": f"{mean(v):.0f}", "unit": "bpm", "note": "bpm average, " + self.ago(a),
                "detail": f"average, {self.activity(w).lower()} {self.ago(a)}", "title": "Heart rate during the workout",
                "updated": f"{nice(a)}, {a:%H:%M}", "stats": stats, "hero": self.trace(rows, a, b, "bpm"),
                "chart": {"type": "zones", "rows": [[f"Zone {i + 1}", round(z / 60), ranges[i]] for i, z in enumerate(zone)]},
                "more": some([
                    panel("Time in each zone", {"type": "rows", "rows": [[f"Zone {i + 1}, {ranges[i]}", f"{z / 60:.0f} min", z / (max(zone) or 1)] for i, z in enumerate(zone)]}),
                    panel(f"Average heart rate, {plural(len(back), 'workout')}", {"type": "bars", "unit": "bpm", "values": [round(mean(bpm(e))) for _, e in back], **under}),
                    panel("Minutes in zone 4 and up", {"type": "bars", "unit": "min", "values": [hard(e) for _, e in back], **under}, f"{sum(hard(e) for _, e in back)} min"),
                    panel("Recent workouts", table={"head": ["", "Time", "Avg", "Peak"], "rows": [
                        [f"{self.activity(w)}, {nice(when(w['start']))}", long(w), f"{mean(bpm(e)):.0f}", f"{max(bpm(e)):.0f}"] for w, e in done[:4]]})])}

    @staticmethod
    def activity(w):
        name = str(w.get("activity") or "Workout").replace("HKWorkoutActivityType", "")
        return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").strip().capitalize().replace("High intensity interval training", "HIIT").replace("Traditional strength", "Strength") or "Workout"

    def steps(self):
        history = self.m.daily("step_count", 56, self.today)
        days = {d: v for d, v in history.items() if d >= self.days_back(6)}
        day = max((d for d, v in days.items() if v), default=None)
        if not day:
            return None
        rows, total, at = self.m.samples("step_count", day, day), days[day], self.ago(datetime.fromisoformat(day))
        by = [defaultdict(float) for _ in range(24)]
        for r in rows:
            by[when(r["start"]).hour][r.get("source")] += r["value"]
        raw = [max(h.values(), default=0) for h in by]
        last = max([i for i, x in enumerate(raw) if x] + [datetime.now().hour if day == self.today else 23])
        k = total / sum(raw) if sum(raw) else 0     # the hours add up to the day Marrow reports
        v, goal = [round(x * k) for x in raw[:last + 1]], self.targets.get("steps")
        stats = []
        for metric, show, label in (("walking_running_distance", lambda x: f"{self.distance(x)} {self.far}", "Distance"),
                                    ("active_energy", lambda x: f"{x:,.0f}", "Active kcal"), ("flights_climbed", lambda x: f"{x:.0f}", "Floors")):
            got = self.m.daily(metric, 7, self.today).get(day)
            if got:
                stats.append([show(got), label])
        stats += [[f"{max(v):,}", "Busiest hour"]] + ([[f"{100 * total / goal:.0f}%", "Of goal"]] if goal else [])
        stats += [[f"{mean(days.values()):,.0f}", "7 day average"], [f"{sum(days.values()):,.0f}", "Last 7 days"]]
        two = {d: v for d, v in history.items() if d >= self.days_back(13)}
        if goal:
            stats.append([f"{sum(x >= goal for x in two.values())} of {len(two)}", "Days at goal"])
        far, burn = (self.m.daily(x, 14, self.today) for x in ("walking_running_distance", "active_energy"))
        named = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
        usual = [[x for d, x in history.items() if d < self.today and date.fromisoformat(d).weekday() == i] for i in range(7)]
        usual = [round(mean(x)) if x else 0 for x in usual]
        more = some([
            panel("Steps, 14 days", dated("bars", two, round, unit="steps", **({"target": goal} if goal else {})), f"{mean(two.values()):,.0f} avg"),
            panel("Distance, 14 days", dated("bars", far, lambda x: float(self.distance(x)), unit=self.far), f"{self.distance(sum(far.values()))} {self.far}"),
            panel("Active calories, 14 days", dated("line", burn, round, unit="kcal"), f"{mean(burn.values()):,.0f} avg") if burn else None,
            panel("Your usual weekday", {"type": "bars", "values": usual, "unit": "steps", "plain": True, "names": [x + "s" for x in named],
                                         "labels": [[i, x[:3]] for i, x in enumerate(named)]}, f"Best: {named[usual.index(max(usual))]}") if len(history) > 8 else None])
        marks = [[i, f"{i:02d}"] for i in range(0, last + 1, 4) if last - i > 1 or i == last] + ([[last, f"{last:02d}"]] if last % 4 else [])
        most = defaultdict(float)
        for r in rows:
            most[r.get("source")] += r["value"]
        device = source_of([{"source": max(most, key=most.get, default="")}])
        return {"id": "steps", "more": more, "app": device, "metric": "Steps", "big": f"{total:,.0f}", "unit": "steps",
                "note": (f"of {goal:,.0f} steps" if day == self.today else f"of {goal:,.0f}, {at}") if goal else f"steps {at}", "detail": f"of {goal:,.0f} {at}" if goal else at,
                "title": "Steps per hour", "stats": stats,
                "chart": {"type": "steps", "unit": "steps", "names": [f"{i:02d}:00 to {i + 1:02d}:00" for i in range(len(v))], "values": v, "labels": marks, **({"share": total / goal} if goal else {})}}

    def food(self):
        fortnight = self.m.daily("dietary_energy", 14, self.today)
        kcal = {d: v for d, v in fortnight.items() if d >= self.days_back(6)}
        if not kcal:
            return None
        day, goal = list(kcal)[-1], self.targets.get("kcal")
        eaten = kcal[day]
        get = lambda metric: self.m.daily(metric, 14, self.today).get(day)
        p, c, f = (get("dietary_" + x) or 0 for x in ("protein", "carbs", "fat"))
        stats = []
        water, caffeine, fiber = get("dietary_water"), get("dietary_caffeine"), get("dietary_fiber")
        if water:
            stats.append([f"{water / OZ:.0f} oz" if self.us else f"{water / 1000:.1f} L", "Water"])
        if caffeine:
            stats.append([f"{caffeine:.0f} mg", "Caffeine"])
        if fiber:
            stats.append([f"{fiber:.0f} g", "Fiber"])
        if goal and day == self.today:
            stats.append([f"{abs(goal - eaten):,.0f}", "Kcal left" if goal >= eaten else "Kcal over"])
        if self.targets.get("protein_g"):
            stats.append([f"{100 * p / self.targets['protein_g']:.0f}%", "Of protein goal"])
        stats.append([f"{mean(kcal.values()):,.0f}", "Average, logged days"])
        label = "today" if day == self.today else self.ago(datetime.fromisoformat(day))
        week = [self.days_back(i) for i in range(6, -1, -1)]
        for metric, unit, name in (("dietary_sugar", "g", "Sugar"), ("dietary_sodium", "mg", "Sodium")):
            if get(metric):
                stats.append([f"{get(metric):,.0f} {unit}", name])
        rows = self.m.samples("dietary_energy", day, day, 1)
        protein, carbs, fat = (self.m.daily("dietary_" + x, 14, self.today) for x in ("protein", "carbs", "fat"))
        size = (lambda x: f"{x / OZ:.0f}", "oz") if self.us else (lambda x: f"{x / 1000:.1f}", "L")
        whole = (lambda x: f"{x:,.0f}", "g")
        marks = [[name, f"{show(got or 0)} / {show(want)} {unit}", (got or 0) / want] for name, got, key, (show, unit) in (
            ("Calories", eaten, "kcal", (whole[0], "kcal")), ("Protein", p, "protein_g", whole), ("Carbs", c, "carbs_g", whole),
            ("Fat", f, "fat_g", whole), ("Water", water, "water_ml", size)) for want in [self.targets.get(key)] if want]
        by = [0.0] * 24
        for r in rows:
            by[when(r["start"]).hour] += r["value"]
        late = max(i for i, x in enumerate(by) if x) if any(by) else 0
        by = by[:max(late + 2, 13)]
        aim = self.targets.get("protein_g")
        more = some([
            panel("Against your targets", {"type": "rows", "rows": marks}),
            panel("Protein, 14 days", dated("bars", protein, round, unit="g", **({"target": aim} if aim else {})), f"{mean(protein.values()):.0f} g avg") if protein else None,
            panel("When you ate", {"type": "bars", "plain": True, "values": [round(x) for x in by], "unit": "kcal",
                                   "names": [f"{i:02d}:00 to {i + 1:02d}:00" for i in range(len(by))], "labels": [[i, f"{i:02d}"] for i in range(0, len(by), 4)]},
                  f"First {when(rows[0]['start']):%H:%M}") if any(by) else None,
            panel("Weekly averages", table=self.two_weeks([("Calories", fortnight, whole[0]), ("Protein", protein, "{:.0f} g".format),
                                                           ("Carbs", carbs, "{:.0f} g".format), ("Fat", fat, "{:.0f} g".format)])),
            panel("Calories, 14 days", dated("bars", fortnight, round, unit="kcal"))])
        return {"id": "food", "more": more, "app": source_of(rows), "metric": "Nutrition", "big": f"{eaten:,.0f}", "unit": "kcal",
                "note": f"of {goal:,.0f} kcal" if goal and label == "today" else f"kcal {label}",
                "detail": f"of {goal:,.0f} {label}" if goal else label, "title": "Macros, and calories against your target" if goal else "Macros, and calories this week", "stats": stats,
                "chart": {"type": "macros", "parts": [["Protein", round(p), p * 4], ["Carbs", round(c), c * 4], ["Fat", round(f), f * 9]],
                          "days": [[f"{date.fromisoformat(d):%a}", round(kcal.get(d, 0))] for d in week],
                          **({"target": goal} if goal else {})}}

    def glucose(self):
        rows = every = self.m.samples("blood_glucose", self.days_back(13), self.today, 24)
        if not rows:
            return None
        end = when(rows[-1]["start"])
        rows = [r for r in rows if when(r["start"]).date() == end.date()]
        mmol = "mol" in str(rows[-1].get("unit", "")).lower()
        band, unit, show = ([3.9, 7.8], "mmol/L", lambda x: f"{x:.1f}") if mmol else ([70, 140], "mg/dL", lambda x: f"{x:.0f}")
        v = [r["value"] for r in rows]
        stamps = [f"{when(r['start']):%H:%M}" for r in rows]
        days, hour, night, alls = defaultdict(list), defaultdict(list), defaultdict(list), [r["value"] for r in every]
        for r in every:
            s = when(r["start"])
            days[s.date().isoformat()].append(r["value"])
            hour[s.hour].append(r["value"])
            if s.hour < 6:
                night[s.date().isoformat()].append(r["value"])
        flat = lambda by: {k: mean(x) for k, x in sorted(by.items())}
        days, hour, night, digits = flat(days), flat(hour), flat(night), (lambda x: round(x, 1)) if mmol else round
        top = 10 if mmol else 180
        part = lambda a, b: mean(a <= x < b for x in alls)
        bands = [[f"Above {top}", part(top + 1e-6, 1e9)], [f"{'7.9' if mmol else 141} to {top}", part(band[1] + 1e-6, top + 1e-6)],
                 [f"{show(band[0])} to {show(band[1])}", part(band[0], band[1] + 1e-6)], [f"Below {show(band[0])}", part(0, band[0])]]
        n = len(days)
        more = some([
            panel(f"Your typical day, {n} days", {"type": "line", "values": [digits(x) for x in hour.values()], "unit": unit, "names": [f"{h:02d}:00" for h in hour],
                                                  "labels": spread([f"{h:02d}:00" for h in hour], len(hour))}) if n > 1 else None,
            panel(f"Daily average, {plural(n)}", dated("line", days, digits, unit=unit), show(mean(days.values())) + " avg"),
            panel(f"Time in range, {plural(n)}", {"type": "rows", "rows": [[k, f"{100 * x:.0f}%", x] for k, x in bands]}),
            panel("Overnight average", dated("line", night, digits, unit=unit), show(mean(night.values())) + " avg") if night else None])
        at = f"at {end:%H:%M}" + ("" if end.date() == self.day else ", " + self.ago(end))
        return {"id": "glucose", "more": more, "app": source_of(rows), "metric": "Glucose", "big": show(v[-1]), "unit": unit, "note": f"{unit} {at}",
                "detail": at, "title": f"Glucose, {show(band[0])} to {show(band[1])} shaded", "updated": plural(len(v), "reading"),
                "chart": {"type": "line", "values": v, "unit": unit, "band": band, "names": stamps, "labels": spread(stamps, len(stamps))},
                "stats": [[show(mean(v)), "Average"], [f"{100 * mean(band[0] <= x <= band[1] for x in v):.0f}%", "In range"],
                          [show(min(v)), "Lowest"], [show(max(v)), "Highest"],
                          [show(mean(days.values())), f"{n} day average"], [f"{100 * bands[2][1]:.0f}%", f"In range, {plural(n)}"]]}

    def body(self):
        long = {d: round(self.weight(x), 1) for d, x in self.m.daily("body_mass", 90, self.today).items()}
        if not long:
            return None
        days = {d: v for d, v in long.items() if d >= self.days_back(29)} or last(long, 2)
        keys, v = list(days), list(days.values())
        at, stats = self.ago(datetime.fromisoformat(keys[-1])), []
        fats = self.m.daily("body_fat_percentage", 90, self.today)
        fat, change = list(fats.values()), lambda d: list(d.values())[-1] - list(d.values())[0]
        if fat:
            stats += [[f"{fat[-1]:.1f}%", "Body fat"], [f"{v[-1] * (1 - fat[-1] / 100):.1f} {self.heavy}", "Lean mass"]]
        stats += [[f"{v[-1] - v[0]:+.1f} {self.heavy}", "30 days"], [f"{mean(v[-7:]):.1f} {self.heavy}", "Average of 7"],
                  [f"{min(v)} {self.heavy}", "Lowest"], [f"{max(v)} {self.heavy}", "Highest"]]
        if len(long) > len(days):
            stats.append([f"{change(long):+.1f} {self.heavy}", f"Since {nice(date.fromisoformat(list(long)[0]))}"])
        tenth, week = lambda x: round(x, 1), self.weeks(long, 8)
        lean = {d: tenth(long[d] * (1 - f / 100)) for d, f in fats.items() if d in long}
        months = defaultdict(list)
        for d in long:
            months[d[:7]].append(d)
        table = []
        for m, ds in sorted(months.items(), reverse=True)[:4]:
            f = [fats[d] for d in ds if d in fats]
            table.append([f"{date.fromisoformat(m + '-01'):%B}", f"{mean(long[d] for d in ds):.1f} {self.heavy}", f"{min(long[d] for d in ds)} {self.heavy}", f"{mean(f):.1f}%" if f else ""])
        more = some([
            panel("Body fat", dated("line", fats, tenth, unit="%"), f"{change(fats):+.1f} points") if fats else None,
            panel("Lean mass", dated("line", lean, unit=self.heavy), f"{change(lean):+.1f} {self.heavy}") if lean else None,
            panel(f"Weekly average, {len(week)} weeks", dated("line", week, tenth, unit=self.heavy), f"{change(week):+.1f} {self.heavy}") if week else None,
            panel("By month", table={"head": ["", "Average", "Lowest", "Body fat" if fats else ""], "rows": table})])
        return {"id": "weight", "more": more, "hero": dated("line", long, want=5, unit=self.heavy), "app": source_of(self.m.samples("body_mass", keys[-1], keys[-1], 1)), "metric": "Weight", "big": str(v[-1]),
                "unit": self.heavy, "note": f"{self.heavy} {at}", "detail": at, "title": "Weight, 90 days", "stats": stats,
                "chart": {"type": "line", "values": v, "labels": spread([nice(date.fromisoformat(k)) for k in keys], len(keys))}}

    def pressure(self):
        top = self.m.samples("blood_pressure_systolic", self.days_back(60), self.today, 1)
        low = {r["start"]: r["value"] for r in self.m.samples("blood_pressure_diastolic", self.days_back(60), self.today, 1)}
        every = [(when(r["start"]), round(r["value"]), round(low[r["start"]])) for r in top if r["start"] in low][-30:]
        if not every:
            return None
        pairs, two, n = every[-7:], every[-14:], len(every)
        both = lambda ps: [round(mean(p[1] for p in ps)), round(mean(p[2] for p in ps))]
        reading = lambda ps, i: {"type": "line", "unit": "mmHg", "values": [p[i] for p in ps], "names": [f"{nice(p[0])}, {p[0]:%H:%M}" for p in ps],
                                 "labels": spread([nice(p[0]) for p in ps], len(ps))}
        week = {nice(self.day - timedelta(days=7 * i)): got for i in range(3, -1, -1)
                for got in [[p for p in every if self.days_back(7 * i + 6) <= p[0].date().isoformat() <= self.days_back(7 * i)]] if got}
        high, least = max(every, key=lambda p: p[1:]), min(every, key=lambda p: p[1:])
        more = some([
            panel(f"Systolic, {n} readings", reading(every, 1), f"{both(every)[0]} avg"), panel(f"Diastolic, {n} readings", reading(every, 2), f"{both(every)[1]} avg"),
            panel("Weekly average", {"type": "range", "pairs": [both(x) for x in week.values()], "names": [f"Week to {k}" for k in week], "labels": [[i, k] for i, k in enumerate(week)]}),
            panel("Latest readings", table={"head": ["", "Reading", "Pulse pressure"], "rows": [[f"{nice(p[0])}, {p[0]:%H:%M}", f"{p[1]}/{p[2]}", str(p[1] - p[2])] for p in every[:-5:-1]]})])
        at, s, d = pairs[-1]
        return {"id": "pressure", "more": more, "hero": {"type": "range", "pairs": [[x, y] for _, x, y in two], "names": reading(two, 1)["names"],
                                                         "labels": [[i, nice(p[0])] for i, p in enumerate(two) if (len(two) - 1 - i) % 2 == 0]}, "app": source_of(top), "metric": "Blood pressure", "short": "Pressure", "big": f"{s}/{d}", "unit": "mmHg",
                "note": f"mmHg {self.ago(at)}", "detail": f"{self.ago(at)} at {at:%H:%M}", "title": f"Last {len(two)} readings",
                "chart": {"type": "range", "pairs": [[a, b] for _, a, b in pairs], "labels": [[i, nice(p[0])] for i, p in enumerate(pairs)]},
                "stats": [[f"{mean(p[1] for p in pairs):.0f}/{mean(p[2] for p in pairs):.0f}", f"Average of {len(pairs)}"],
                          [str(s - d), "Pulse pressure"], ["{}/{}".format(*both(every)), f"Average of {n}"],
                          [f"{high[1]}/{high[2]}", f"Highest of {n}"], [f"{least[1]}/{least[2]}", f"Lowest of {n}"]]}

    def latest(self, word):
        return next((w for w in self.sessions if word in str(w["activity"]).lower()), None)

    def run(self):
        w = self.latest("running")
        if not w:
            return None
        a, b = when(w["start"]), when(w["end"])
        meters, sec = self.amount_inside("walking_running_distance", a, b), (b - a).total_seconds()
        trail, climb, ground = self.gpx(a)
        unit = MI if self.us else 1000
        far = meters >= unit * .1
        stats = [[clock(sec), "Time"]] + ([[clock(sec / (meters / unit)), "Per mile" if self.us else "Per km"]] if far else [])
        if climb is not None:
            stats.append([f"{climb * 3.28084:.0f} ft" if self.us else f"{climb:.0f} m", "Climb"])
        splits, beat = self.splits(a, b, unit), self.inside("heart_rate", a, b)
        full = [s for s in splits if not s[0].startswith("Last")]
        if full:
            stats.append([min(full, key=lambda s: s[2])[1], "Fastest " + ("mile" if self.us else "km")])
        kcal, beats = self.amount_inside("active_energy", a, b), [r["value"] for r in beat]
        stats += ([[f"{mean(beats):.0f} bpm", "Average HR"]] if beats else []) + ([[f"{kcal:.0f}", "Active kcal"]] if kcal else [])
        if trail:
            chart, title = {"type": "route", "points": trail, "splits": splits}, "Route and splits" if splits else "Route"
        else:
            chart, title = self.recent("running", "Your last runs, minutes")
        hero = chart
        if not trail and len(splits) > 1:
            hero, title = {"type": "route", "splits": splits}, "Pace per " + ("mile" if self.us else "km")
        past, table = [], []
        for x in [x for x in self.sessions if "running" in str(x["activity"]).lower()][:8]:
            s, e = when(x["start"]), when(x["end"])
            m, hr = self.amount_inside("walking_running_distance", s, e), [r["value"] for r in self.inside("heart_rate", s, e)]
            past.append((s, float(self.distance(m))))
            table.append([nice(s), f"{self.distance(m)} {self.far}" if m else "", clock((e - s).total_seconds() / (m / unit)) if m > unit * .1 else "", f"{mean(hr):.0f}" if hr else ""])
        past.reverse()
        month = [m for s, m in past if s.date().isoformat() >= self.days_back(29)]
        if len(past) > 1:
            stats.append([f"{max(m for _, m in past)} {self.far}", f"Longest of {len(past)}"])
        if ground:
            ground = [round(x * 3.28084) if self.us else round(x) for x in ground]
        more = some([
            panel("Heart rate", self.trace(beat, a, b, "bpm"), f"{mean(beats):.0f} bpm avg") if beats else None,
            panel("Elevation, " + ("feet" if self.us else "meters"), {"type": "line", "values": ground, "unit": "ft" if self.us else "m", "labels": [[0, "Start"], [len(ground) - 1, "Finish"]]}) if ground else None,
            panel(f"Distance, last {plural(len(past), 'run')}", {"type": "bars", "values": [m for _, m in past], "unit": self.far, "names": [nice(s) for s, _ in past],
                                                       "labels": [[i, nice(s)] for i, (s, _) in enumerate(past)]}, f"{sum(month):.1f} {self.far} in 30 days") if any(m for _, m in past) else None,
            panel("Recent runs", table={"head": ["", "Distance", "Pace", "Avg HR"], "rows": table[:4]})])
        return {"id": "run", "more": more, "hero": hero, "app": source_of([w]), "metric": "Run", "big": self.distance(meters) if far else f"{sec / 60:.0f}",
                "unit": self.far if far else "min", "note": f"{self.far if far else 'min'} run, {self.ago(a)}", "detail": f"run, {self.ago(a)}",
                "title": title, "updated": f"{nice(a)}, {a:%H:%M}", "chart": chart, "stats": stats}

    def splits(self, a, b, unit):
        """Time for each mile or kilometer: [[label, "8:41", seconds per unit], ...]"""
        by = defaultdict(list)
        for r in self.inside("walking_running_distance", a, b):
            by[r.get("source")].append((max(when(r["start"]), a), min(when(r["end"]), b), r["value"]))
        rows = sorted(max(by.values(), key=lambda v: sum(x[2] for x in v), default=[]))
        out, gone, began, word = [], 0.0, a, "Mile" if self.us else "Km"
        if len(rows) < 5:                # one record for the whole run holds no splits
            return out
        for s, e, m in rows:
            left = m
            while m and gone + left >= unit:
                left -= unit - gone
                at = e - (e - s) * (left / m)
                out.append((at - began).total_seconds())
                gone, began = 0.0, at
            gone += left
        out = [[f"{word} {i + 1}", clock(x), round(x)] for i, x in enumerate(out)]
        if gone > unit * .1:
            pace = (rows[-1][1] - began).total_seconds() / (gone / unit)
            out.append([f"Last {gone / unit:.1f}", clock(pace), round(pace)])
        return out

    def recent(self, word, title):
        last = [w for w in self.sessions if word in str(w["activity"]).lower()][:8][::-1]
        v = [round((when(w["end"]) - when(w["start"])).total_seconds() / 60) for w in last]
        return {"type": "bars", "values": v, "labels": [[i, nice(when(w["start"]))] for i, w in enumerate(last)]}, title

    def gpx(self, start):
        """The route, from a GPX file Marrow exported into routes/. MCP carries none.
        Only the outline leaves this function: no coordinates reach the page."""
        for path in sorted(self.routes.glob("*.gpx")):
            try:
                points = [(float(p.get("lat")), float(p.get("lon")), p.findtext("{*}ele"), p.findtext("{*}time"))
                          for p in ET.parse(path).iterfind(".//{*}trkpt")]
                first = datetime.fromisoformat(points[0][3].replace("Z", "+00:00"))
                if len(points) < 10 or abs((first - start).total_seconds()) > 300:
                    continue
            except (OSError, ET.ParseError, ValueError, TypeError, AttributeError, IndexError):
                continue
            points_drawn = points[::max(1, len(points) // 200)]
            lat0, lon0 = min(p[0] for p in points), min(p[1] for p in points)
            top, squeeze = max(p[0] for p in points), math.cos(math.radians(lat0))
            size = max(top - lat0, (max(p[1] for p in points) - lon0) * squeeze) or 1
            trail = [[round((p[1] - lon0) * squeeze / size * 400, 1), round((top - p[0]) / size * 400, 1)] for p in points_drawn]
            climb, ground = 0.0, None
            for p in points:
                if p[2] is None:
                    continue
                e = float(p[2])
                if ground is None or e < ground:
                    ground = e
                elif e - ground >= 2:        # smaller rises are GPS noise
                    climb, ground = climb + e - ground, e
            heights = [float(p[2]) for p in points[::max(1, len(points) // 60)] if p[2] is not None]
            return trail, climb if ground is not None else None, heights
        return None, None, None

    def ride(self):
        w = self.latest("cycling")
        if not w:
            return None
        a, b = when(w["start"]), when(w["end"])
        sec, stats = (b - a).total_seconds(), []
        power = self.inside("cycling_power", a, b)
        beats = self.inside("heart_rate", a, b)
        turns = self.inside("cycling_cadence", a, b)
        cadence = [r["value"] for r in turns]
        meters = self.amount_inside("cycling_distance", a, b)
        kcal = self.amount_inside("active_energy", a, b)
        if power:
            watts = mean(r["value"] for r in power)
            stats.append([f"{watts:.0f} W", "Avg output"])
        if cadence:
            stats.append([f"{mean(cadence):.0f} rpm", "Cadence"])
        if meters:
            stats.append([f"{self.distance(meters)} {self.far}", "Distance"])
        if beats:
            stats.append([f"{mean(r['value'] for r in beats):.0f} bpm", "Average HR"])
        if kcal:
            stats.append([f"{kcal:.0f}", "Active kcal"])
        if power:
            stats += [[f"{max(r['value'] for r in power):.0f} W", "Peak output"], [f"{watts * sec / 1000:.0f} kJ", "Total output"]]
        if beats:
            stats.append([f"{max(r['value'] for r in beats):.0f} bpm", "Peak HR"])
        past = []
        for x in [x for x in self.sessions if "cycling" in str(x["activity"]).lower()][:8]:
            s, e = when(x["start"]), when(x["end"])
            w8, m = [r["value"] for r in self.inside("cycling_power", s, e)], self.amount_inside("cycling_distance", s, e)
            past.append((s, round((e - s).total_seconds() / 60), round(mean(w8)) if w8 else 0, m))
        on_watts = sum(1 for x in past if x[2]) > 1       # rides without a power meter are left out, not drawn as 0
        back = [x for x in past[::-1] if x[2] or not on_watts]
        more = some([
            panel("Heart rate", self.trace(beats, a, b, "bpm"), f"{mean(r['value'] for r in beats):.0f} bpm avg") if beats else None,
            panel("Cadence", self.trace(turns, a, b, "rpm"), f"{mean(cadence):.0f} rpm avg") if cadence else None,
            panel(f"{'Average output' if on_watts else 'Minutes'}, last {plural(len(back), 'ride')}", {
                "type": "bars", "values": [x[2 if on_watts else 1] for x in back], "unit": "W" if on_watts else "min",
                "names": [nice(x[0]) for x in back], "labels": [[i, nice(x[0])] for i, x in enumerate(back)]}),
            panel("Recent rides", table={"head": ["", "Time", "Output" if any(x[2] for x in past) else "", "Distance"], "rows": [
                [nice(s), f"{long} min", f"{w8} W" if w8 else "", f"{self.distance(m)} {self.far}" if m else ""] for s, long, w8, m in past[:4]]})])
        rows, title = (power, "Output, watts") if len(power) >= 5 else (beats, "Heart rate, bpm")
        if len(rows) >= 5:
            slots = max(5, min(30, round(sec / 60)))
            into = [[] for _ in range(slots)]
            for r in rows:
                into[min(slots - 1, max(0, int((when(r["start"]) - a).total_seconds() / sec * slots)))].append(r["value"])
            v = [round(mean(x)) if x else 0 for x in into]
            chart = {"type": "bars", "values": v, "unit": "W" if rows is power else "bpm", "names": [f"Minute {(i + 1) * sec / 60 / slots:.0f}" for i in range(slots)], "labels": spread([str(round((i + 1) * sec / 60 / slots)) for i in range(slots)], slots)}
        else:
            chart, title = self.recent("cycling", "Your last rides, minutes")
        return {"id": "ride", "more": more, "app": source_of([w]), "metric": "Ride", "big": f"{sec / 60:.0f}", "unit": "min", "note": f"min ride, {self.ago(a)}",
                "detail": f"ride, {self.ago(a)}", "title": title, "updated": f"{nice(a)}, {a:%H:%M}", "chart": chart, "stats": stats}

    def strength(self):
        log = self.m.tool("strength_log", days=180) or {}
        sets = [s for s in log.get("sets") or [] if s["set_type"] != "warmup" and s["reps"] and s["weight"]]
        if not sets:
            return None
        day = max(s["time"][:10] for s in sets)
        last = [s for s in sets if s["time"][:10] == day]
        best = max(last, key=lambda s: s["weight"])
        name, unit = best["exercise"], best["unit"] or self.heavy
        same = [s for s in last if s["exercise"] == name and s["weight"] == best["weight"]]
        num = lambda x: f"{x:,.1f}".removesuffix(".0")
        scheme = f"{len(same)} x {same[0]['reps']}" if len({s["reps"] for s in same}) == 1 else f"{len(same)} sets"
        past = next((e["sessions"] for e in log["exercises"] if e["exercise"] == name), [])[-8:]
        at = datetime.fromisoformat(day)
        done, rows, volume, dates = defaultdict(list), [], defaultdict(float), lambda n: [nice(date.fromisoformat(x)) for x in n]
        for s in last:
            done[s["exercise"]].append(s)
        for ex, ss in sorted(done.items(), key=lambda x: -sum(s["weight"] * s["reps"] for s in x[1]))[:5]:
            reps = {s["reps"] for s in ss}
            rows.append([ex, f"{len(ss)} x {min(reps)}" + (f" to {max(reps)}" if len(reps) > 1 else ""), f"{num(max(s['weight'] for s in ss))} {ss[0]['unit'] or unit}",
                         f"{sum(s['weight'] * s['reps'] for s in ss):,.0f}"])
        for s in sets:
            if (s["unit"] or unit) == unit:
                volume[s["time"][:10]] += s["weight"] * s["reps"]
        volume = dict(sorted(volume.items())[-8:])
        groups = sorted((self.m.tool("strength_log", days=7) or {}).get("muscle_groups") or [], key=lambda g: -g["set_credits"])[:5]
        more = some([
            panel("The session", table={"head": ["", "Sets", "Top weight", "Volume"], "rows": rows}),
            panel(f"{name}, est. one rep max", {"type": "line", "values": [s["est_1rm"] for s in past], "unit": unit, "names": dates(s["date"] for s in past),
                                                "labels": spread(dates(s["date"] for s in past), len(past), 3)}, f"{past[-1]['est_1rm'] - past[0]['est_1rm']:+,.0f} {unit}") if past else None,
            panel(f"Volume, last {plural(len(volume), 'session')}", {**dated("bars", volume, round, unit=unit), "plain": True}),
            panel("Sets by muscle, 7 days", {"type": "rows", "rows": [[g["group"].replace("_", " ").capitalize(), num(g["set_credits"]), g["set_credits"] / (groups[0]["set_credits"] or 1)] for g in groups]}) if groups else None])
        return {"id": "strength", "more": more, "title": "On the bar for the top set", "app": "", "metric": "Strength", "big": num(best["weight"]), "unit": unit,
                "note": f"{unit} {name.lower()}", "detail": f"{name.lower()}, {scheme}", "updated": nice(at),
                "chart": {"type": "barbell", "weight": best["weight"], "unit": unit, 
                          "history": [[nice(date.fromisoformat(s["date"])), s["top_weight"]] for s in past]},
                "stats": [[f"{sum(s['weight'] * s['reps'] for s in last):,.0f} {unit}", "Volume"], [str(len(last)), "Sets"],
                          [str(len({s["exercise"] for s in last})), "Exercises"], [f"{max(s['est_1rm'] for s in same):.0f} {unit}", "Est. one rep max"],
                          [str(sum(s["reps"] for s in last)), "Reps"], [str(len({s["time"][:10] for s in sets if s["time"][:10] >= self.days_back(6)})), "Training days, 7 days"]]}

    def mind(self):
        rows = self.m.samples("mindful_session", self.days_back(29), self.today, 2)
        if not rows:
            return None
        long = lambda r: (when(r["end"]) - when(r["start"])).total_seconds() / 60
        by = defaultdict(float)
        for r in rows:
            by[when(r["start"]).date()] += long(r)
        week = [self.day - timedelta(days=i) for i in range(6, -1, -1)]
        at, total = when(rows[-1]["start"]), sum(by.get(d, 0) for d in week)
        month = {self.days_back(i): round(by.get(self.day - timedelta(days=i), 0)) for i in range(29, -1, -1)}
        best = run = 0
        for x in month.values():
            run = run + 1 if x else 0
            best = max(best, run)
        hour, on = [0] * 24, sum(1 for x in month.values() if x)
        for r in rows:
            hour[when(r["start"]).hour] += 1
        sums = {self.days_back(7 * i): sum(month[self.days_back(7 * i + k)] for k in range(7)) for i in range(3, -1, -1)}
        more = some([
            panel("Minutes, 30 days", dated("bars", month, unit="min"), f"{sum(month.values())} min"), panel("Weekly total", {**dated("bars", sums, unit="min"), "names": [f"Week to {nice(date.fromisoformat(d))}" for d in sums]}),
            panel("Time of day, 30 days", {"type": "bars", "values": hour, "unit": "sessions", "names": [f"{i:02d}:00 to {i + 1:02d}:00" for i in range(24)],
                                           "labels": [[i, f"{i:02d}"] for i in (0, 6, 12, 18, 23)]}),
            panel("Latest sessions", table={"head": ["", "Started", "Length"], "rows": [
                [f"{when(r['start']):%a} {nice(when(r['start']))}", f"{when(r['start']):%H:%M}", f"{long(r):.0f} min"] for r in rows[:-5:-1]]})])
        return {"id": "mind", "more": more, "app": source_of(rows), "metric": "Meditation", "big": f"{long(rows[-1]):.0f}", "unit": "min",
                "note": f"min {self.ago(at)}", "detail": f"{self.ago(at)} at {at:%H:%M}", "title": "Minutes this week",
                "chart": {"type": "breath", "days": [[f"{d:%a}"[0], round(by.get(d, 0))] for d in week]},
                "stats": [[f"{sum(1 for d in week if by.get(d))} of 7", "Days this week"], [f"{total:.0f} min", "This week"],
                          [f"{max(long(r) for r in rows):.0f} min", "Longest"], [f"{on} of 30", "Days this month"], [f"{sum(month.values())} min", "Last 30 days"],
                          [f"{best} day{'s' if best != 1 else ''}", "Best streak"], [f"{mean(long(r) for r in rows):.0f} min", "Usual session"]]}


class Server(ThreadingHTTPServer):
    request_queue_size = 64        # the page asks for a dozen logos at once
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):      # a closed tab is not an error
            super().handle_error(request, client_address)


class Page(SimpleHTTPRequestHandler):
    # Said here, because Windows can have its own ideas about these.
    extensions_map = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                      ".woff2": "font/woff2", ".webp": "image/webp", "": "application/octet-stream"}
    board, lock, kept = None, threading.Lock(), (0, (), None)

    def local(self):
        """Only this computer's own names, so another site can't point its address here."""
        host = re.sub(r":\d+$", "", self.headers.get("Host") or "")
        return host in ("127.0.0.1", "localhost", "[::1]")

    def do_GET(self):
        path = self.path.split("?")[0].split("#")[0]
        if not self.local():
            return self.send_error(403)
        if path == "/api/board":
            return self.answer()
        name = path.lstrip("/") or "index.html"
        if name not in PAGE and not re.fullmatch(r"fonts/[a-z0-9-]+\.woff2|logos/[a-z0-9]+\.webp", name):
            return self.send_error(404)
        return super().do_GET()

    do_HEAD = do_GET

    def answer(self):
        if not self.board:
            return self.send_error(404, "Demo mode")
        code, want = 200, tuple(sorted(set(re.findall(r"[a-z0-9-]+", (self.path.partition("?more=")[2])[:8000]))))
        with self.lock:
            at, had, body = Page.kept
            if body is None or had != want or time.time() - at > KEEP_S:
                try:
                    body = json.dumps(self.board.build(want)).encode()
                    Page.kept = (time.time(), want, body)
                except MarrowError as e:
                    code, body = 502, json.dumps({"error": str(e)}).encode()
                except Exception:
                    traceback.print_exc()
                    code, body = 502, json.dumps({"error": "Something in the data tripped the board. The terminal running serve.py says what."}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser(description="OpenQuilt")
    ap.add_argument("--url", default=os.environ.get("MARROW_URL") or "http://127.0.0.1:8800", help="your Marrow server")
    ap.add_argument("--data", type=Path, help="the --data folder of a marrow-server on this computer, to read its token from")
    ap.add_argument("--port", type=int, default=8900)
    ap.add_argument("--units", choices=("us", "metric"), default="us")
    ap.add_argument("--max-hr", type=int, default=190, help="your maximum heart rate, for the zones")
    ap.add_argument("--routes", type=Path, default=HERE / "routes", help="folder of GPX files exported from Marrow")
    args = ap.parse_args()
    token = os.environ.get("MARROW_TOKEN", "").strip()
    if args.data:
        try:
            token = (args.data / ".mcp-token").read_text().strip()
        except OSError:
            sys.exit(f"No Marrow token in {args.data.resolve()}. Start marrow-server first, and give both the same --data folder.")
    if token:
        Page.board = Board(Marrow(args.url, token), args.units, args.max_hr, args.routes)
    try:
        server = Server(("127.0.0.1", args.port), partial(Page, directory=str(HERE)))
    except OSError as e:
        sys.exit(f"Can't use port {args.port} ({e.strerror}). Is the board already running? Otherwise try --port {args.port + 1}.")
    print(f"{'Your board' if token else 'Demo board, made-up data (add --data for your own)'}: http://127.0.0.1:{args.port}", flush=True)
    if token:
        try:
            Page.board.m.hello()
        except MarrowError as e:
            print(f"Heads up: {e}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
