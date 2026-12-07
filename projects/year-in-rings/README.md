# A Year in Rings

One picture of a year. Six clock rings: one ring per day, oldest in the middle. One slice per hour, midnight at the top. The color is that hour's value.

![Six ring charts: heart rate, sleep, steps, calories burned, sound and daylight](rings.webp)

![The same year unrolled: six strips, one column per day, noon to noon](unrolled.webp)

*A real year, drawn by running this code on the author's own data. Marrow sends it straight to InfluxDB, and nothing else sits in between.*

| Ring | What it shows | From |
|---|---|---|
| Heart rate | average beats per minute that hour | raw heart rate samples |
| Sleep | one arc per night, from falling asleep to waking up, colored by how long it was | nightly sleep totals |
| Steps | steps that hour | raw step samples |
| Calories burned | active energy that hour | raw active energy samples |
| Sound | average decibels that hour | raw environmental sound samples |
| Daylight | minutes in daylight that hour | raw daylight samples |

**Past the top of the scale is white.** Each scale stops at a top value (120 bpm, 3,000 steps, 300 kcal, 90 dB) so everyday hours keep their colors. Anything above it, like a run, a race or a concert, is drawn white and glowing instead of being cut off.

**No data is hatched.** Days with nothing recorded get gray stripes, so a broken watch does not look like a quiet week. Steps can keep going on those days when the phone counted them.

It also draws **the same year unrolled**: one column per day, one row per hour. Each column runs from noon to the next noon, so a night sits in one piece in the middle.

## What you need

- **Marrow** on iPhone or Android, free.
- **InfluxDB 2** that your phone can reach. Your own is best, since a year of raw samples is more than the free InfluxDB Cloud plan keeps. With Docker:

  ```sh
  docker run -d -p 8086:8086 -v influx:/var/lib/influxdb2 \
    -e DOCKER_INFLUXDB_INIT_MODE=setup -e DOCKER_INFLUXDB_INIT_USERNAME=me \
    -e DOCKER_INFLUXDB_INIT_PASSWORD=pick-a-password -e DOCKER_INFLUXDB_INIT_ORG=marrow \
    -e DOCKER_INFLUXDB_INIT_BUCKET=health influxdb:2
  ```

- **The connection.** In Marrow: **Connects**, **InfluxDB**. Fill in the address, an API token, organization `marrow` and bucket `health`. Turn on **Raw samples** and set **History** to **365 days**. The first copy of a year is a few hundred thousand readings and takes a few minutes.
- Python 3.9 or newer, nothing to install.

Any watch that writes to Apple Health or Health Connect works for heart rate, sleep, steps and calories. Sound and daylight come from an Apple Watch. A ring with no samples is left out.

## Run it

```sh
python3 rings.py --token <your INFLUX_TOKEN> --tz America/New_York
```

It writes `out/rings.html` and `out/unrolled.html` with your data inside. Open one in a browser and press **Download PNG** for the 3000 by 2440 picture. With Playwright installed (`pip install playwright && playwright install chromium`) it writes both PNGs for you.

Options:

| Option | What it does |
|---|---|
| `--days 180` | a shorter span |
| `--note "my watch broke"` | a few words after "no data" in the key |
| `--url`, `--org` | another InfluxDB (default `http://127.0.0.1:8086`, org `marrow`) |

## Make it yours

The six charts are a list at the top of `charts.js`: a title, the metric, the color stops, the top value and the legend ends. Change a scale, drop a ring, or add one for any metric Marrow samples (`respiratory_rate`, `headphone_audio_exposure`, `walking_speed`). `rings.py` has the matching list of metrics and how each adds up within an hour (sum for counts, mean for rates).

## Privacy

The script talks only to your InfluxDB. The pages it writes contain your data, so share the PNG, not the HTML, unless you mean to.

MIT license. Part of [Built with Marrow](../../README.md).
