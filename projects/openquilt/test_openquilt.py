"""Puts made-up people through a real Marrow server and checks what the board makes of them.

    pip install marrow-mcp
    python test_openquilt.py
"""
import contextlib
import io
import json
import random
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

import marrow_server
import serve

Q, MIN, DAY = "HKQuantityTypeIdentifier", timedelta(minutes=1), timedelta(days=1)


class Person:
    """A phone that pushes to its own Marrow server."""

    def __init__(self, offset=-18000, **targets):
        self.dir, self.offset, self.seq = tempfile.TemporaryDirectory(ignore_cleanup_errors=True), offset, 0
        self.mirror = marrow_server.Mirror(Path(self.dir.name))
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), marrow_server.make_handler(self.mirror, "app", "mcp", {}))
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.now = datetime.now(timezone(timedelta(seconds=offset))).replace(microsecond=0)
        self.midnight = self.now.replace(hour=0, minute=0, second=0)
        self.post("/device", {"write_enabled": False, "tz_offset_seconds": offset, "targets": targets})

    def close(self):
        self.http.shutdown()
        self.http.server_close()
        self.mirror.conn.close()
        self.dir.cleanup()

    def post(self, path, body):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(), {"X-HealthBridge-Token": "app", "Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def push(self, stream, rows, unit="", kind="", offset=None):
        """rows: [(start, end, value, app, stage or None), ...]"""
        self.seq += 1
        utc = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.post("/ingest", {"stream": stream, "hk_type": kind and Q + kind, "seq": self.seq, "tz_offset_seconds": self.offset if offset is None else offset, "deleted": [], "added": [
            {"uuid": str(uuid.uuid4()).upper(), "start": utc(a), "end": utc(b), "value": v, "unit": unit, "source": app, **({"stage": s} if s else {})} for a, b, v, app, s in rows]})

    def point(self, stream, values, app, unit="", kind="", at=420):
        """One reading a day, today first."""
        self.push(stream, [(self.midnight - i * DAY + (at if i else 0) * MIN,) * 2 + (v, app, None) for i, v in enumerate(values)], unit, kind)

    def workout(self, name, app, back, minutes, hr=140, every=1.0):
        a = self.midnight - back * DAY + 17 * 60 * MIN
        self.push("workout", [(a, a + minutes * MIN, minutes, app, name)], "min")
        if hr:
            self.push("heart_rate", [(a + i * timedelta(seconds=every),) * 2 + (hr, app, None) for i in range(int(minutes * 60 / every))], "count/min")
        return a

    def night(self, back=0, app="Oura", stages=(("core", 200), ("deep", 60), ("rem", 90), ("awake", 10), ("core", 60))):
        t, rows = self.midnight - back * DAY - 40 * MIN, []
        for stage, n in stages:
            rows.append((t, t + n * MIN, n, app, stage))
            t += n * MIN
        self.push("sleep", rows)

    def lift(self, back, sets, unit="lb"):
        self.seq += 1
        at = (self.midnight - back * DAY + MIN).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.post("/ingest", {"stream": "strength_session", "unit": unit, "seq": self.seq, "tz_offset_seconds": self.offset, "session": {"id": str(uuid.uuid4()), "name": "Gym"}, "sets": [
            {"id": str(uuid.uuid4()), "exercise": e, "idx": i, "weight": w, "reps": r, "kind": "work", "done_at": at, "muscles": []} for i, (e, w, r) in enumerate(sets)]})

    def board(self, units="us"):
        return serve.Board(serve.Marrow(self.url, "mcp"), units, 190, Path(self.dir.name) / "routes")


class Boards(unittest.TestCase):
    def look(self, person, units="us"):
        """Build everything there is. Nothing may be skipped, and it has to be JSON a browser reads."""
        self.addCleanup(person.close)
        board, said = person.board(units), io.StringIO()
        with contextlib.redirect_stderr(said):
            first = board.build()
            full = board.build(tuple(t["id"] for t in first["tiles"]))
        self.assertEqual(said.getvalue(), "")
        json.dumps(full, allow_nan=False)
        for t in full["tiles"]:
            self.assertTrue(t["big"] and t["metric"] and t["chart"], t["id"])
            self.assertNotRegex(json.dumps(t), r"None|\bnan\b", t["id"])
        self.assertEqual(len(full["tiles"]), len({t["id"] for t in full["tiles"]}))
        return {t["id"]: t for t in full["tiles"]}, [t["id"] for t in first["tiles"] if not t.get("off")]

    def test_nothing_yet(self):
        self.assertEqual(self.look(Person())[0], {})

    def test_one_reading(self):
        p = Person()
        p.point("vo2_max", [44.2], "COROS", "mL/min·kg", "VO2Max")
        tiles, on = self.look(p)
        self.assertEqual(on, ["m-v-o2-max"])
        self.assertEqual(tiles["m-v-o2-max"]["app"], "COROS")

    def test_an_app_shows_up_once(self):
        p = Person()
        p.point("step_count", [5000, 6000], "Garmin Forerunner 265", "count")
        for i, sport in enumerate(("Swimming", "Yoga", "Hiking")):
            p.workout(sport, "Garmin Forerunner 265", i + 1, 30)
            p.workout(sport, "Fitbit", i + 5, 30)
        tiles, on = self.look(p)
        self.assertEqual([tiles[i]["app"] for i in on].count("Fitbit"), 1)
        self.assertIn("act-hiking-garmin-forerunner-265", tiles)
        self.assertNotIn("act-hiking-garmin-forerunner-265", on)

    def test_a_long_workout_is_read_whole(self):
        # Three hours at one reading a second, easy first and hard at the end.
        p = Person()
        a = p.workout("Cycling", "Strava", 1, 180, hr=None)
        p.push("heart_rate", [(a + timedelta(seconds=i),) * 2 + (100 if i < 7200 else 180, "Strava", None) for i in range(10800)], "count/min")
        t = self.look(p)[0]["training"]
        zones = [z[1] for z in t["chart"]["rows"]]
        self.assertAlmostEqual(zones[0], 120, delta=1)
        self.assertAlmostEqual(zones[4], 60, delta=1)
        self.assertEqual(t["big"], "127")

    def test_steps_before_the_first_sync_of_the_day(self):
        p = Person(steps=9000)
        p.push("step_count", [(p.midnight - 10 * 60 * MIN, p.midnight - 9 * 60 * MIN, 7000, "iPhone", None)], "count")
        p.point("body_mass", [80], "Withings", "kg")
        t = self.look(p)[0]["steps"]
        self.assertEqual((t["big"], t["note"]), ("7,000", "of 9,000, yesterday"))

    def test_android(self):
        p = Person(offset=19800)
        p.point("heart_rate_variability_rmssd", [40, 45, 50], "Samsung Health", "ms")
        p.point("resting_heart_rate", [55, 56, 57], "Samsung Health", "count/min")
        p.workout("Running", "Samsung Health", 1, 30)
        t = self.look(p, "metric")[0]["recovery"]
        self.assertIn("HRV", [s[1] for s in t["stats"]])

    def test_metric_units(self):
        p = Person()
        p.point("body_mass", [80, 81], "Withings", "kg")
        p.point("blood_glucose", [5.4, 6.1], "Dexcom G7", "mmol/L", "BloodGlucose")
        a = p.workout("Running", "Strava", 1, 30)
        p.push("walking_running_distance", [(a + i * MIN, a + (i + 1) * MIN, 200, "Strava", None) for i in range(30)], "m")
        tiles = self.look(p, "metric")[0]
        self.assertEqual((float(tiles["weight"]["big"]), tiles["weight"]["unit"]), (80, "kg"))
        self.assertEqual((tiles["run"]["big"], tiles["run"]["unit"]), ("6.0", "km"))
        self.assertIn(tiles["glucose"]["unit"], ("mmol/L", "mg/dL"))

    def test_odd_records(self):
        p = Person()
        p.workout("Running", "Strava", 1, 0, hr=None)                    # no length at all
        p.workout("Cycling", "Some App Nobody Knows", 2, 1)
        p.workout("", "Other", 3, 20)
        p.night(0, stages=(("asleep", 3),))                              # a three minute night
        p.night(2, app="Fitbit", stages=(("awake", 30),))                # awake all along
        p.point("blood_pressure_systolic", [120], "OMRON", "mmHg", "BloodPressureSystolic")      # half a reading
        p.point("dietary_energy", [0], "Cronometer", "kcal", "DietaryEnergyConsumed")
        p.point("body_fat_percentage", [0], "Withings", "%", "BodyFatPercentage")
        p.lift(1, [("Pull Up", 0, 8), ("Squat", 100, 5)])
        p.lift(3, [("Squat", 45, 5)], "kg")
        self.look(p)

    def test_travel(self):
        p = Person()
        for back, offset in ((1, 32400), (2, -28800), (3, 0)):
            a = p.midnight - back * DAY + 600 * MIN
            p.push("workout", [(a, a + 30 * MIN, 30, "Strava", "Running")], "min", offset=offset)
            p.push("heart_rate", [(a + i * MIN / 6,) * 2 + (150, "Polar", None) for i in range(180)], "count/min", offset=offset)
            p.push("sleep", [(a - 600 * MIN, a - 200 * MIN, 400, "Oura", "core")], offset=offset)
        self.assertIn("run", self.look(p)[0])

    def test_anyone(self):
        """People at random. The seed is in the message when one fails."""
        points = [("step_count", "count", "", 9000), ("resting_heart_rate", "count/min", "", 55), ("respiratory_rate", "count/min", "", 14), ("blood_oxygen", "%", "", 97),
                  ("body_mass", "kg", "", 80), ("blood_glucose", "mg/dL", "BloodGlucose", 110), ("dietary_energy", "kcal", "DietaryEnergyConsumed", 2200),
                  ("dietary_water", "mL", "DietaryWater", 1800), ("flights_climbed", "count", "", 9), ("bmi", "count", "BodyMassIndex", 24), ("daylight", "min", "TimeInDaylight", 60),
                  ("body_temperature", "degC", "BodyTemperature", 36.6), ("walking_speed", "m/s", "WalkingSpeed", 1.3), ("active_energy", "kcal", "", 400)]
        apps = ["Apple Watch", "iPhone", "Garmin Venu 3", "Oura", "WHOOP", "Fitbit", "Strava", "Withings", "Samsung Health", "Health Connect", "小米运动", "A & B <app> \"x\"", ""]
        for seed in range(25):
            r = random.Random(seed)
            with self.subTest(seed=seed):
                p = Person(r.choice([-28800, 0, 19800, 43200]), **r.choice([{}, {"steps": 8000}, {"kcal": 2000, "protein_g": 120, "steps": 0}]))
                for stream, unit, kind, usual in r.sample(points, r.randint(1, 9)):
                    p.point(stream, [round(usual * r.uniform(.6, 1.4), 2) for _ in range(r.choice([1, 2, 8, 40]))], r.choice(apps), unit, kind, r.randint(0, 1400))
                for _ in range(r.randint(0, 8)):
                    p.workout(r.choice(["Running", "Cycling", "Yoga", "TraditionalStrengthTraining", "Swimming", "HighIntensityIntervalTraining"]), r.choice(apps), r.randint(1, 50), r.randint(1, 90), r.choice([None, 130]), 10)
                for back in r.sample(range(12), r.randint(0, 6)):
                    p.night(back, r.choice(apps[:6]))
                self.look(p, r.choice(["us", "metric"]))


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.person = Person()
        cls.person.point("body_mass", [80], "Withings", "kg")
        cls.addClassCleanup(cls.person.close)

    def get(self, path, token="mcp", host=None, url=None):
        page = type("P", (serve.Page,), {"kept": (0, (), None), "board": token and serve.Board(serve.Marrow(url or self.person.url, token), "us", 190, Path("none"))})
        serve.Page.kept = (0, (), None)
        http = serve.Server(("127.0.0.1", 0), partial(page, directory=str(serve.HERE)))
        threading.Thread(target=http.serve_forever, daemon=True).start()
        req = urllib.request.Request(f"http://127.0.0.1:{http.server_address[1]}{path}", headers={"Host": host} if host else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers["Content-Type"], e.read()
        finally:
            http.shutdown()
            http.server_close()

    def test_page_and_data(self):
        self.assertEqual(self.get("/")[0], 200)
        self.assertIn("javascript", self.get("/app.js")[1])
        code, _, body = self.get("/api/board")
        self.assertEqual((code, json.loads(body)["tiles"][0]["id"]), (200, "weight"))
        self.assertNotIn(b"mcp", body)

    def test_nothing_else_is_served(self):
        for path in ("/serve.py", "/data/.mcp-token", "/routes/", "/../../README.md", "/logos/", "/.gitignore"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.get("/api/board", host="evil.example")[0], 403)

    def test_what_goes_wrong_is_said(self):
        self.assertEqual(self.get("/api/board", token="")[0], 404)
        code, _, body = self.get("/api/board", token="wrong")
        self.assertEqual(code, 502)
        self.assertIn("refused the token", json.loads(body)["error"])
        self.assertIn("Can't reach", json.loads(self.get("/api/board", url="http://127.0.0.1:9")[2])["error"])


if __name__ == "__main__":
    unittest.main()
