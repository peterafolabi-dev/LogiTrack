# LogiTrack

**Flood any road. The parcel still gets there.**

A dispatch desk for small Nigerian delivery companies, built on a 3D map of the country's real main roads.
Report a flood once and every truck heading for it finds another way, every arrival time changes, and customers are told.

**Live:** [logitrack-demo-kappa.vercel.app](https://logitrack-demo-kappa.vercel.app). Press **Open the sample depot**, no account needed.

![LogiTrack](static/img/share.jpg)

## What it does

| | |
|---|---|
| **The game** | On the front page, try to stop the yellow truck from reaching Maiduguri. The fewest floods needed is worked out with max-flow min-cut, so the site always knows the best possible score. |
| **Road reports** | Tap a road and say what happened. Each driver turns back, goes round, or waits, whichever arrives first. |
| **Time slider** | Drag up to three days ahead and see where every truck will be. |
| **Leave by** | Give a promised time and it works backwards to the latest departure that keeps it. |
| **Share a truck** | Finds waiting parcels on the same way and shows the kilometres saved. |
| **Customer page** | The road as a strip: every town, every night parked, the arrival time. |
| Also | Label scanning, CSV import with row checks, PIN + signature + photo on delivery, signed webhooks, emails. |

## The desk

![LogiTrack pages](docs/every-page.jpg)

## How the road brain works

`shipments/services/roads.py`, about 400 lines and no routing library.

- **The map.** `tools/build_map.py` turns [Natural Earth](https://www.naturalearthdata.com/) lines (public domain) into a network: it cuts lines where they cross, joins ends that nearly touch, and puts 75 towns on it. Three missing highways are added by hand. Trip lengths come out within 12% of the real ones and a test keeps it that way.
- **Time, not distance.** Dijkstra runs on arrival times. Drivers park from 20:00 to 05:00, and a road that opens at 14:00 can be worth waiting for, so the best road depends on when you reach it.
- **Trucks never jump.** A trip is a list of road pieces plus (time, km) points. When a road closes, the driven part is kept and only the rest is planned again, even from the middle of a road.
- **Two copies that must agree.** The browser has the same brain in `static/src/engine.js` so the game answers at once. `tests/parity` compares them on 60 random trips with floods.

## Honest limits

- Positions are worked out from departure time, road length and driver check-ins. **There is no GPS.**
- The map has main roads only and no live traffic. Speeds are averages: 70, 55 and 40 km/h.
- The live demo has no permanent database. It resets every few hours and does not send email.

## Run it

```bash
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo      # sign in as demo / demo12345
python manage.py runserver
```

The built scripts are in the repository. To change the map or the pages' scripts: `npm install`, edit `static/src`, `npm run build`.

```bash
python manage.py test    # server
npm test                 # browser brain against server brain
```

Production needs Postgres, Redis with a Celery worker (`celery -A logitrack worker`) and S3 or R2 storage for signatures and photos.
`render.yaml` describes it and `.env.example` lists the settings. Photos and signatures are private; their links last five minutes.

## Built with

Django, Celery, three.js, esbuild. Letters: [Overpass](https://overpassfont.org/), the open relative of the lettering on road signs.
Hills: NASA elevation data through three-globe.
