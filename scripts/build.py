#!/usr/bin/env python3
import json
import math
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "route-conditions (generic client)"
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
TC = "https://www.tripcheck.com/Scripts/map/data/"
TC_FEEDS = ["rw", "RWIS", "INCD", "EVENT", "ALRT", "cctvinventory"]
FAA = "https://weathercams.faa.gov/api"
FETCH_WORKERS = 16
CLINE_BUTTE = ("Cline Butte", 44.2584, -121.2974, "Cline Butte FAA weather cam, next to Eagle Crest",
               [(13181, "north"), (13182, "southeast"), (13183, "south"), (13184, "west")])
WSDOT_GORGE = {
    "CapeHorn": "Across the river: SR-14 at Cape Horn (WA)",
    "Bridge of the Gods": "Across the river: SR-14 at Bridge of the Gods (WA)",
    "SR 14 at MP 65: Hood River Bridge": "Across the river: SR-14 at Hood River Bridge (WA)",
    "Bingen Roundabout": "Across the river: SR-14 at Bingen (WA)",
    "Dallesport": "Across the river: SR-14 at Dallesport (WA)",
}
BACKUP_TC = ["US97 at Biggs Jct", "I-84 at US97 Biggs Jct.", "US97 at Wasco", "US97 at Kent", "US97 at Shaniko NB", "US97 at Shaniko SB"]

ROUTE_CONFIGS = [
    {
        "id": "gorge", "name": "Gorge", "file": "route.json", "out": "data.json",
        "via": "through the Gorge",
        "highways": {"I-205", "I-84", "US-197", "US-97"},
        "cam_routes": {"I-205", "I-84", "US197", "US97", "US 97", "US-97", "US-197"},
        "alert_pat": re.compile(r"I-?84|US-?197|US-?97|I-?205|HWY ?(002|004|042|053)|Columbia (River )?Gorge", re.I),
        "checkpoints": [
            ("I-205, Vancouver", 45.660, -122.556, ""),
            ("I-84 at Troutdale", 45.539, -122.387, ""),
            ("Multnomah Falls", 45.578, -122.115, "2020 burn area: debris-flow and rockfall risk in heavy rain"),
            ("Cascade Locks", 45.670, -121.890, ""),
            ("Hood River", 45.708, -121.520, "Gas"),
            ("The Dalles", 45.601, -121.184, "Gas. Turn south on US-197"),
            ("Tygh Ridge", 45.3226, -121.1509, "High point, about 2,680 ft"),
            ("Maupin", 45.175, -121.081, "Maupin grade"),
            ("US-97 plateau", 44.9934, -120.9951, "Highest point, about 3,325 ft"),
            ("Cow Canyon", 44.820, -120.935, "Steep grade, shaded curves"),
            ("Madras", 44.633, -121.129, ""),
            ("Terrebonne", 44.353, -121.178, ""),
            ("Eagle Crest", 44.302, -121.268, "Arrive"),
        ],
        "speeds": [("I-205, Vancouver", 58), ("The Dalles", 50)],
        "stops": [("The Dalles", 15)],
        "speed_note": "58 mph on I-84, 50 mph after The Dalles and a 15-minute stop there",
        "regions": [("Portland and Vancouver", 0), ("Columbia Gorge", 22), ("US-197", 88), ("US-97 to Eagle Crest", 140)],
        "urban": [(0, 22)],
        "faa": [
            ("Shaniko", 45.0258, -120.8373, "Shaniko FAA weather cam, near the US-97 high point",
             [(13506, "north"), (13507, "east"), (13508, "southeast"), (13509, "northwest")]),
            CLINE_BUTTE,
        ],
        "wsdot_extra": WSDOT_GORGE,
        "backup": True,
        "backup_note": "If I-84 closes: WA-14 east to Maryhill, cross to Biggs, then US-97 south through Wasco and Shaniko to Madras.",
    },
    {
        "id": "santiam", "name": "Santiam Pass", "file": "route-santiam.json", "out": "data-santiam.json",
        "via": "over Santiam Pass",
        "highways": {"I-205", "I-5", "OR-22", "US-20", "OR-126"},
        "cam_routes": {"I-205", "I-5", "OR22", "US20", "OR126"},
        "alert_pat": re.compile(r"Santiam|\b(Sisters|Detroit|Marion Forks|Idanha|Mill City|Gates|Stayton|Lyons|Hoodoo|Suttle Lake|Black Butte|Camp Sherman|Cline Falls|Eagle Crest)\b"
                                r"|I-?205|I-5[^.;]*\b(Portland|Tualatin|Wilsonville|Woodburn|Salem|Keizer|Aurora|Donald)\b|ORE?-? ?22\b[^.;]*\bSalem\b"),
        "checkpoints": [
            ("I-205, Vancouver", 45.660, -122.556, ""),
            ("I-205 at Oregon City", 45.367, -122.596, ""),
            ("I-5 at Wilsonville", 45.300, -122.770, ""),
            ("Salem", 44.9078, -122.9639, "Gas and food. Turn east on OR-22"),
            ("OR-22 at Stayton", 44.80, -122.79, ""),
            ("Mill City", 44.754, -122.477, "2020 burn area: rockfall risk in heavy rain"),
            ("Detroit", 44.7262, -122.1356, "Detroit Lake. Climb starts here"),
            ("Marion Forks", 44.6107, -121.9475, "About 2,500 ft"),
            ("Santiam Junction", 44.4363, -121.9381, "Join US-20 east, about 3,750 ft"),
            ("Santiam Pass", 44.422, -121.8573, "Summit, 4,817 ft. Hoodoo turnoff"),
            ("Camp Sherman junction", 44.3862, -121.6646, "Suttle Lake and Black Butte"),
            ("Sisters", 44.291, -121.549, "Gas. Take OR-126 toward Redmond"),
            ("Eagle Crest", 44.302, -121.268, "Arrive"),
        ],
        "speeds": [("I-205, Vancouver", 58), ("Salem", 50), ("Detroit", 40), ("Sisters", 50)],
        "stops": [("Salem", 15)],
        "speed_note": "58 mph to Salem, 50 mph up the canyon, 40 mph from Detroit over the pass, 50 mph after Sisters and a 15-minute stop in Salem",
        "regions": [("Portland to Salem", 0), ("North Santiam Canyon", "Salem"), ("Santiam Pass", "Marion Forks"), ("Sisters to Eagle Crest", "Sisters")],
        "urban": [(0, 46), (60, 74)],
        "faa": [
            ("McCully Mtn", 44.7633, -122.6312, "McCully Mountain FAA weather cam, above the canyon near Lyons",
             [(13254, "east"), (13253, "northeast")]),
            ("Henkle Butte", 44.3355, -121.4859, "Henkle Butte FAA weather cam, east of Sisters",
             [(13260, "northwest"), (13257, "northeast"), (13258, "southeast")]),
            CLINE_BUTTE,
        ],
        "wsdot_extra": {},
        "backup": False,
        "backup_note": "",
    },
    {
        "id": "hood", "name": "Mt Hood", "file": "route-hood.json", "out": "data-hood.json",
        "via": "over Mt Hood",
        "highways": {"I-205", "I-84", "US-26", "US-97"},
        "cam_routes": {"I-205", "I-84", "US26", "US97", "US 97", "US-97"},
        "alert_pat": re.compile(r"\b(Mt\.? Hood|Mount Hood|Government Camp|Sandy|Welches|Zigzag|Rhododendron|Brightwood|Timberline|Blue Box|Wapinitia|Warm Springs|Madras|Terrebonne|Eagle Crest)\b"
                                r"|I-?205|US-?26[^.;]*\b(Gresham|Sandy|Hood|Government|Warm Springs|Madras)\b|US-?97[^.;]*\b(Madras|Culver|Terrebonne|Redmond)\b"),
        "checkpoints": [
            ("I-205, Vancouver", 45.660, -122.556, ""),
            ("Gresham", 45.4995, -122.4115, "Join US-26 east"),
            ("Sandy", 45.397, -122.261, "Gas. Last big town before the climb"),
            ("Rhododendron", 45.326, -121.900, "About 1,700 ft"),
            ("Government Camp", 45.3026, -121.7542, "About 3,900 ft. Ski area traffic"),
            ("Blue Box Pass", 45.2096, -121.6990, "Highest point, about 4,020 ft"),
            ("Warm Springs", 44.763, -121.266, "Steep grade down into the Deschutes canyon. Gas"),
            ("Madras", 44.633, -121.129, "Gas. Join US-97 south"),
            ("Terrebonne", 44.353, -121.178, ""),
            ("Eagle Crest", 44.302, -121.268, "Arrive"),
        ],
        "speeds": [("I-205, Vancouver", 50), ("Sandy", 42), ("Warm Springs", 55)],
        "stops": [("Madras", 15)],
        "speed_note": "50 mph to Sandy, 42 mph over the mountain, 55 mph after Warm Springs and a 15-minute stop in Madras",
        "regions": [("Portland to Sandy", 0), ("Mt Hood", "Rhododendron"), ("Warm Springs to Eagle Crest", 90)],
        "urban": [(0, 30)],
        "faa": [CLINE_BUTTE],
        "wsdot_extra": {},
        "backup": False,
        "backup_note": "",
    },
]


def get(url, tries=3, accept="application/json", ua=UA, referer=None):
    last = None
    for i in range(tries):
        try:
            headers = {"User-Agent": ua, "Accept": accept}
            if referer:
                headers["Referer"] = referer
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
            return json.loads(text)
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    print("FAILED", url, last, file=sys.stderr)
    return None


def merc_to_ll(x, y):
    lon = x / 6378137.0 * 180 / math.pi
    lat = (2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2) * 180 / math.pi
    return lat, lon


def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


class Route:
    def __init__(self, cfg):
        self.cfg = cfg
        self.pts = json.load(open(os.path.join(ROOT, cfg["file"])))
        self.cum = [0.0]
        for i in range(1, len(self.pts)):
            a, b = self.pts[i - 1], self.pts[i]
            self.cum.append(self.cum[-1] + km(a[1], a[0], b[1], b[0]))
        self.total_mi = self.cum[-1] / 1.609

    def locate(self, lat, lon):
        best, bi = 1e9, 0
        for i, (x, y) in enumerate(self.pts):
            if abs(y - lat) > 0.2 or abs(x - lon) > 0.3:
                continue
            d = km(lat, lon, y, x)
            if d < best:
                best, bi = d, i
        return best, round(self.cum[bi] / 1.609, 1)

    def cp_mi(self, name):
        cp = next(c for c in self.cfg["checkpoints"] if c[0] == name)
        return self.locate(cp[1], cp[2])[1]

    def mile_of(self, ref):
        return ref if isinstance(ref, (int, float)) else max(0, self.cp_mi(ref) - 1)


def clean(s):
    s = re.sub(r"<!--.*?-->", "", s or "", flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tripcheck(name):
    return get(TC + name + ".js", accept="*/*", ua=BROWSER_UA)


def is_stale(iso, hours):
    try:
        t = datetime.fromisoformat(re.sub(r"\.\d+", "", iso))
    except (TypeError, ValueError):
        return True
    return (datetime.now(timezone.utc) - t).total_seconds() > hours * 3600


def build_reports(r, d):
    out = []
    for f in (d or {}).get("features", []):
        a, g = f["attributes"], f.get("geometry") or {}
        if "x" not in g:
            continue
        lat, lon = merc_to_ll(g["x"], g["y"])
        dist, mi = r.locate(lat, lon)
        if dist > 6 or is_stale(a.get("entryTime"), 48):
            continue
        zones = "; ".join(z.get("description", "") for z in a.get("snowZones") or [])
        out.append({
            "mi": mi, "name": a["locationName"].title(), "route": a["linkName"],
            "pavement": a.get("pavementConditionDesc"), "weather": a.get("weatherConditionDesc"),
            "temp": a.get("tempCurr"), "chain": a.get("chainRestrictionCode") or 0,
            "chainText": a.get("chainRestrictionDesc"), "snowfall": a.get("snowfall"),
            "snowDepth": a.get("snowDepth"), "note": clean(a.get("furtherText")),
            "zones": zones, "updated": a.get("entryTime"),
        })
    return out


def build_stations(r, d):
    out = []
    for f in (d or {}).get("features", []):
        a = f["attributes"]
        if a.get("latitude") is None:
            continue
        dist, mi = r.locate(a["latitude"], a["longitude"])
        if dist > 3:
            continue
        out.append({
            "mi": mi, "name": a.get("tripcheckName") or a.get("locationName"),
            "temp": a.get("currTemp"), "road": a.get("roadTemp"), "wind": a.get("windSpeed"),
            "gust": a.get("windSpeedGust"), "dir": a.get("windDirection"),
            "vis": a.get("visibility"), "precip": a.get("precip"), "updated": a.get("updateTime"),
        })
    return out


def build_incidents(r, *feeds):
    out, seen = [], set()
    for d in feeds:
        for f in (d or {}).get("features", []):
            a = f["attributes"]
            if a.get("route") not in r.cfg["highways"] or a["incidentId"] in seen:
                continue
            if is_stale(a.get("lastUpdated"), 72):
                continue
            pts = [(a.get("startLatitude"), a.get("startLongitude")), (a.get("endLatitude"), a.get("endLongitude"))]
            hits = [r.locate(la, lo) for la, lo in pts if la and lo]
            hits = [h for h in hits if h[0] < 1.5]
            if not hits:
                continue
            seen.add(a["incidentId"])
            out.append({
                "mi": min(h[1] for h in hits), "kind": a.get("type"), "route": a.get("route"),
                "type": a.get("eventTypeName"), "sub": (a.get("eventSubTypeName") or "").capitalize(),
                "category": a.get("odotCategoryDescript"), "severity": a.get("odotSeverityID") or 0,
                "severityText": a.get("odotSeverityDescript"), "where": a.get("beginMarker"),
                "dir": a.get("incidentDirection"), "text": clean(a.get("comments")),
                "updated": a.get("lastUpdated"), "start": a.get("startTime"),
            })
    return out


def build_alerts(r, d):
    out = []
    pat = r.cfg["alert_pat"]
    for f in (d or {}).get("features", []):
        a = f["attributes"]
        if a.get("alertType") == "ALRTWTHR" or a.get("title") == "Weather Alert":
            continue
        blob = " ".join(str(a.get(k) or "") for k in ("areaAffected", "header", "title", "messageText"))
        if not pat.search(blob):
            continue
        out.append({"title": a.get("title"), "area": a.get("areaAffected"), "text": clean(a.get("header")),
                    "updated": a.get("updateTime")})
    return out


def build_cams(r, tc, wsdot):
    cams = []
    for f in (tc or {}).get("features", []):
        a = f["attributes"]
        if (a.get("route") or "").strip().upper() not in r.cfg["cam_routes"]:
            continue
        dist, mi = r.locate(a["latitude"], a["longitude"])
        if dist > 0.8:
            continue
        cams.append({"mi": mi, "title": a["title"], "src": "tripcheck",
                     "url": "https://tripcheck.com/RoadCams/cams/" + urllib.request.quote(a["filename"])})
    for f in (wsdot or {}).get("features", []):
        a, g = f["attributes"], f.get("geometry") or {}
        if "x" not in g or "I-205" not in (a.get("CameraTitle") or ""):
            continue
        lat, lon = merc_to_ll(g["x"], g["y"])
        if lat < 45.6:
            continue
        dist, mi = r.locate(lat, lon)
        if dist > 0.5:
            continue
        cams.append({"mi": mi, "title": a["CameraTitle"], "src": "wsdot", "url": a["ImageURL"]})
    for f in (wsdot or {}).get("features", []):
        a, g = f["attributes"], f.get("geometry") or {}
        t = a.get("CameraTitle") or ""
        label = next((v for k, v in r.cfg["wsdot_extra"].items() if k in t), None)
        if not label or "x" not in g:
            continue
        lat, lon = merc_to_ll(g["x"], g["y"])
        cams.append({"mi": r.locate(lat, lon)[1], "title": label, "src": "wsdot", "url": a["ImageURL"]})
    cams.sort(key=lambda c: c["mi"])
    in_urban = lambda mi: any(a <= mi < b for a, b in r.cfg["urban"])
    urban, rest = [c for c in cams if in_urban(c["mi"])], [c for c in cams if not in_urban(c["mi"])]
    thinned, last = [], -99
    for c in urban:
        if c["mi"] - last >= 3:
            thinned.append(c)
            last = c["mi"]
    out, seen, titles = [], set(), {}
    for c in thinned + rest:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        titles[c["title"]] = titles.get(c["title"], 0) + 1
        if titles[c["title"]] > 1:
            c["title"] += f" (view {titles[c['title']]})"
        out.append(c)
    return out


def faa_latest(cam_id):
    return get(f"{FAA}/cameras/{cam_id}/images/last/1", tries=2, ua=BROWSER_UA, referer="https://weathercams.faa.gov/map")


def faa_cams(r, latest):
    out = []
    for site, lat, lon, label, cams in r.cfg["faa"]:
        mi = r.locate(lat, lon)[1]
        for cam_id, facing in cams:
            img = ((latest[cam_id] or {}).get("payload") or [None])[0]
            if not img or is_stale(img.get("imageDatetime", "").replace("Z", "+00:00"), 3):
                continue
            out.append({"mi": mi, "title": f"{label}, looking {facing}", "src": "faa",
                        "url": img["imageUri"], "taken": img["imageDatetime"]})
    return out


def backup_cams(r, tc, wsdot):
    out = []
    if not r.cfg["backup"]:
        return out
    for f in (wsdot or {}).get("features", []):
        a = f["attributes"]
        if "SR14 Maryhill" in (a.get("CameraTitle") or ""):
            out.append({"order": 0, "title": "US-97 at Maryhill (WA side of Biggs bridge)", "src": "wsdot", "url": a["ImageURL"]})
    for f in (tc or {}).get("features", []):
        a = f["attributes"]
        if a["title"].strip() in BACKUP_TC:
            out.append({"order": BACKUP_TC.index(a["title"].strip()) + 1, "title": a["title"].strip(), "src": "tripcheck",
                        "url": "https://tripcheck.com/RoadCams/cams/" + urllib.request.quote(a["filename"])})
    out.sort(key=lambda c: c["order"])
    return out


def nws_hourly(lat, lon):
    p = get(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", accept="application/geo+json")
    h = p and get(p["properties"]["forecastHourly"], accept="application/geo+json")
    if not h:
        return None
    return [{"t": x["startTime"], "temp": x["temperature"], "pop": (x.get("probabilityOfPrecipitation") or {}).get("value"),
             "wind": x.get("windSpeed"), "dir": x.get("windDirection"), "sky": x.get("shortForecast")}
            for x in h["properties"]["periods"]]


def nws_alerts(lat, lon):
    a = get(f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}", accept="application/geo+json")
    return [{"id": x["properties"]["id"], "event": x["properties"]["event"], "severity": x["properties"]["severity"],
             "headline": x["properties"].get("headline"), "area": x["properties"].get("areaDesc"),
             "ends": x["properties"].get("ends") or x["properties"].get("expires"),
             "desc": x["properties"].get("description"), "instr": x["properties"].get("instruction")}
            for x in (a or {}).get("features", [])]


def fetch_all(configs):
    points = {(lat, lon) for cfg in configs for _, lat, lon, _ in cfg["checkpoints"]}
    cam_ids = {cam_id for cfg in configs for *_, cams in cfg["faa"] for cam_id, _ in cams}
    with ThreadPoolExecutor(FETCH_WORKERS) as ex:
        feeds = {n: ex.submit(tripcheck, n) for n in TC_FEEDS}
        wsdot = ex.submit(get, "https://data.wsdot.wa.gov/travelcenter/Cameras.json")
        hourly = {p: ex.submit(nws_hourly, *p) for p in points}
        alerts = {p: ex.submit(nws_alerts, *p) for p in points}
        faa = {c: ex.submit(faa_latest, c) for c in cam_ids}
    done = lambda futures: {k: f.result() for k, f in futures.items()}
    return done(feeds), wsdot.result(), done(hourly), done(alerts), done(faa)


def build_route(cfg, feeds, wsdot, hourly_at, alerts_at, faa):
    r = Route(cfg)
    alerts = {}
    checkpoints = []
    for name, lat, lon, note in cfg["checkpoints"]:
        hourly = hourly_at[lat, lon]
        mi = r.locate(lat, lon)[1]
        ids = []
        for x in alerts_at[lat, lon]:
            alerts.setdefault(x["id"], dict(x, at=[]))["at"].append(name)
            ids.append(x["id"])
        checkpoints.append({"name": name, "mi": mi, "lat": lat, "lon": lon, "note": note,
                            "hourly": (hourly or [])[:96], "alerts": ids, "wxOk": hourly is not None})
    regions = [[name, r.mile_of(ref)] for name, ref in cfg["regions"]]
    for i, reg in enumerate(regions):
        reg.append(regions[i + 1][1] if i + 1 < len(regions) else 9999)
    data = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "meta": {
            "id": cfg["id"], "name": cfg["name"], "via": cfg["via"],
            "speeds": [[r.cp_mi(n), mph] for n, mph in cfg["speeds"]],
            "stops": [[r.cp_mi(n), mins / 60] for n, mins in cfg["stops"]],
            "speedNote": cfg["speed_note"], "regions": regions, "backupNote": cfg["backup_note"],
        },
        "totalMi": round(r.total_mi, 1),
        "checkpoints": checkpoints,
        "route": [[r.pts[i][0], r.pts[i][1], round(r.cum[i] / 1.609, 2)] for i in range(0, len(r.pts), 2)] + [[r.pts[-1][0], r.pts[-1][1], round(r.total_mi, 2)]],
        "nwsAlerts": list(alerts.values()),
        "reports": build_reports(r, feeds["rw"]),
        "stations": build_stations(r, feeds["RWIS"]),
        "incidents": build_incidents(r, feeds["INCD"], feeds["EVENT"]),
        "tcAlerts": build_alerts(r, feeds["ALRT"]),
        "cams": sorted(build_cams(r, feeds["cctvinventory"], wsdot) + faa_cams(r, faa), key=lambda c: c["mi"]),
        "backupCams": backup_cams(r, feeds["cctvinventory"], wsdot),
        "sources": {k: v is not None for k, v in dict(feeds, wsdot=wsdot).items()},
    }
    out = os.path.join(ROOT, "site", cfg["out"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"{cfg['id']}: {len(data['cams'])} cams + {len(data['backupCams'])} backup, {len(data['reports'])} reports, {len(data['stations'])} stations, "
          f"{len(data['incidents'])} incidents, {len(data['tcAlerts'])} tc alerts, {len(data['nwsAlerts'])} nws alerts, "
          f"{sum(c['wxOk'] for c in checkpoints)}/{len(checkpoints)} forecasts")


def main():
    fetched = fetch_all(ROUTE_CONFIGS)
    for cfg in ROUTE_CONFIGS:
        build_route(cfg, *fetched)


if __name__ == "__main__":
    main()
