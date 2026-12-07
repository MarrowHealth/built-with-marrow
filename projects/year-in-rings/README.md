# A Year in Rings

A year of your Apple Watch in one picture.

![Six ring charts: heart rate, sleep, steps, calories burned, sound and daylight](rings.webp)

That's my real year. Each ring is one day, with the oldest day in the middle and today on the outside. Read it like a clock: midnight at the top, noon at the bottom. The color is how much happened in that hour.

A few things jump out once you know how to read it:

- **The dark wedge at the top of heart rate** is sleep, every night of the year.
- **White streaks** are hours that went past the top of the scale: runs, a hard workout, a loud concert. Nothing gets cut off.
- **Gray stripes** are days with no data. The wide band is the month my watch broke. Steps kept going because my phone still counted them.
- **Daylight** grows in late summer and nearly disappears in winter.

It also draws the same year unrolled, one column per day. Each column runs from noon to the next noon, so a night sits in one piece in the middle:

![The same year unrolled: six strips, one column per day](unrolled.webp)

## Make your own

Plan on about 20 minutes, most of it waiting for your phone to send a year of data. You need:

- [Marrow](https://marrowhealthapp.com) on your iPhone or Android phone. Everything used here is free.
- A computer with [Docker](https://www.docker.com/products/docker-desktop/) and Python 3.9 or newer. Nothing else to install.

### 1. Start a database on your computer

Marrow sends your data to InfluxDB, a database made for readings over time. Run this once. Pick your own password and token (the token is like a second password, any long random string works):

```sh
docker run -d --name influx --restart unless-stopped -p 8086:8086 -v influx:/var/lib/influxdb2 \
  -e DOCKER_INFLUXDB_INIT_MODE=setup \
  -e DOCKER_INFLUXDB_INIT_USERNAME=me \
  -e DOCKER_INFLUXDB_INIT_PASSWORD=pick-a-password \
  -e DOCKER_INFLUXDB_INIT_ORG=marrow \
  -e DOCKER_INFLUXDB_INIT_BUCKET=health \
  -e DOCKER_INFLUXDB_INIT_ADMIN_TOKEN=pick-a-long-token \
  influxdb:2
```

Then find your computer's address on your Wi-Fi. On a Mac it's in System Settings, Wi-Fi, Details. It looks like `192.168.1.23`.

### 2. Connect Marrow to it

On your phone, on the same Wi-Fi:

1. Open Marrow, go to **Connects**, then **Exports**, and tap **InfluxDB**.
2. Fill in:
   - **Address**: `http://192.168.1.23:8086`, with your computer's address from step 1
   - **API token**: the token you picked
   - **Organization**: `marrow`
   - **Bucket**: `health`
3. Tap **Test connection**. If your iPhone asks about Local Network access, allow it.
4. Turn on **Raw samples**, set **History** to **365 days**, and tap **Save**.

Marrow now sends your last year over, then keeps sending new data every hour on its own. To start the first copy right away, open the connection and tap **Run now** with Marrow open.

### 3. Draw your rings

Download this folder (or clone the repo), then:

```sh
python3 rings.py --token pick-a-long-token --tz America/New_York
```

Use your own time zone, like `Europe/London` or `Asia/Tokyo`. It prints how many hours of each kind it found, then writes two pages to `out/`:

- `out/rings.html`: the six rings
- `out/unrolled.html`: the same year as strips

Open one in your browser and press **Download PNG** for a 3000 by 2440 picture. That's it.

## Good to know

- **No sound or daylight ring?** Those two come from an Apple Watch. Heart rate, sleep, steps and calories work with any watch that writes to Apple Health or Health Connect. A ring with no data is left out.
- **Rings look thin or empty?** Your phone may still be sending. Open Marrow, tap **Run now** again, wait a minute and run the script once more.
- **Only have a few months?** Try `--days 90`.
- **A gap you want to explain?** `--note "my watch broke"` adds those words to the key at the bottom.
- **Database somewhere else?** Any InfluxDB 2 your phone can reach works. Give the script its address with `--url`, and its organization with `--org` if it isn't `marrow`. InfluxDB Cloud's free plan keeps only 30 days, so for a full year run your own.

## Change it

All six charts are a short list at the top of `charts.js`: the title, the colors, and where each scale tops out (120 bpm, 3,000 steps, 300 kcal, 90 dB). Change a color, drop a ring, or swap in another metric Marrow sends, like `respiratory_rate` or `walking_speed`. `rings.py` has the matching list of what it reads from InfluxDB.

## Your data stays yours

The script only talks to your own database, and nothing leaves your computer. The HTML pages have your data inside them, so share the PNG, not the HTML.

---

MIT license. Made by [DukeAidanHall](https://github.com/DukeAidanHall), the developer of Marrow, as part of [Built with Marrow](../../README.md). Made something with it? [Show us](https://github.com/MarrowHealth/built-with-marrow/issues/new?template=submit-project.yml).
