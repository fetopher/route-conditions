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
OUT = os.path.join(ROOT, "site", "data.json")
UA = "route-conditions (generic client)"
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
TC = "https://www.tripcheck.com/Scripts/map/data/"
ROUTES = {"I-205", "I-84", "US-197", "US-97"}
CAM_ROUTES = re.compile(r"^(I-205|I-84|US197|US97|US 97|US-97|US-197)$")

FAA = "https://weathercams.faa.gov/api"
FAA_CAMS = [
    ("Shaniko", 45.0258, -120.8373, "Shaniko FAA weather cam, near the US-97 high point",
     [(13506, "north"), (13507, "east"), (13508, "southeast"), (13509, "northwest")]),
    ("Cline Butte", 44.2584, -121.2974, "Cline Butte FAA weather cam, next to Eagle Crest",
     [(13181, "north"), (13182, "southeast"), (13183, "south"), (13184, "west")]),
]
WSDOT_GORGE = {
    "CapeHorn": "Across the river: SR-14 at Cape Horn (WA)",
    "Bridge of the Gods": "Across the river: SR-14 at Bridge of the Gods (WA)",
    "SR 14 at MP 65: Hood River Bridge": "Across the river: SR-14 at Hood River Bridge (WA)",
    "Bingen Roundabout": "Across the river: SR-14 at Bingen (WA)",
    "Dallesport": "Across the river: SR-14 at Dallesport (WA)",
}
BACKUP_TC = ["US97 at Biggs Jct", "I-84 at US97 Biggs Jct.", "US97 at Wasco", "US97 at Kent", "US97 at Shaniko NB", "US97 at Shaniko SB"]

CHECKPOINTS = [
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


route = json.load(open(os.path.join(ROOT, "route.json")))
cum = [0.0]
for i in range(1, len(route)):
    a, b = route[i - 1], route[i]
    cum.append(cum[-1] + km(a[1], a[0], b[1], b[0]))
TOTAL_MI = cum[-1] / 1.609


def locate(lat, lon):
    best, bi = 1e9, 0
    for i, (x, y) in enumerate(route):
        if abs(y - lat) > 0.2 or abs(x - lon) > 0.3:
            continue
        d = km(lat, lon, y, x)
        if d < best:
            best, bi = d, i
    return best, round(cum[bi] / 1.609, 1)


def clean(s):
    s = re.sub(r"<!--.*?-->", "", s or "", flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tripcheck():
    feeds = {}
    with ThreadPoolExecutor(6) as ex:
        names = ["rw", "RWIS", "INCD", "EVENT", "ALRT", "cctvinventory"]
        for n, d in zip(names, ex.map(lambda n: get(TC + n + ".js", accept="*/*", ua=BROWSER_UA), names)):
            feeds[n] = d
    return feeds


def is_stale(iso, hours):
    try:
        t = datetime.fromisoformat(re.sub(r"\.\d+", "", iso))
    except (TypeError, ValueError):
        return True
    return (datetime.now(timezone.utc) - t).total_seconds() > hours * 3600


def build_reports(d):
    out = []
    for f in (d or {}).get("features", []):
        a, g = f["attributes"], f.get("geometry") or {}
        if "x" not in g:
            continue
        lat, lon = merc_to_ll(g["x"], g["y"])
        dist, mi = locate(lat, lon)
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


def build_stations(d):
    out = []
    for f in (d or {}).get("features", []):
        a = f["attributes"]
        if a.get("latitude") is None:
            continue
        dist, mi = locate(a["latitude"], a["longitude"])
        if dist > 3:
            continue
        out.append({
            "mi": mi, "name": a.get("tripcheckName") or a.get("locationName"),
            "temp": a.get("currTemp"), "road": a.get("roadTemp"), "wind": a.get("windSpeed"),
            "gust": a.get("windSpeedGust"), "dir": a.get("windDirection"),
            "vis": a.get("visibility"), "precip": a.get("precip"), "updated": a.get("updateTime"),
        })
    return out


def build_incidents(*feeds):
    out, seen = [], set()
    for d in feeds:
        for f in (d or {}).get("features", []):
            a = f["attributes"]
            if a.get("route") not in ROUTES or a["incidentId"] in seen:
                continue
            if is_stale(a.get("lastUpdated"), 72):
                continue
            pts = [(a.get("startLatitude"), a.get("startLongitude")), (a.get("endLatitude"), a.get("endLongitude"))]
            hits = [locate(la, lo) for la, lo in pts if la and lo]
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


def build_alerts(d):
    out = []
    pat = re.compile(r"I-?84|US-?197|US-?97|I-?205|HWY ?(002|004|042|053)|Columbia (River )?Gorge", re.I)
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


def build_cams(tc, wsdot):
    cams = []
    for f in (tc or {}).get("features", []):
        a = f["attributes"]
        if not CAM_ROUTES.match((a.get("route") or "").strip()):
            continue
        dist, mi = locate(a["latitude"], a["longitude"])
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
        dist, mi = locate(lat, lon)
        if dist > 0.5:
            continue
        cams.append({"mi": mi, "title": a["CameraTitle"], "src": "wsdot", "url": a["ImageURL"]})
    for f in (wsdot or {}).get("features", []):
        a, g = f["attributes"], f.get("geometry") or {}
        t = a.get("CameraTitle") or ""
        label = next((v for k, v in WSDOT_GORGE.items() if k in t), None)
        if not label or "x" not in g:
            continue
        lat, lon = merc_to_ll(g["x"], g["y"])
        cams.append({"mi": locate(lat, lon)[1], "title": label, "src": "wsdot", "url": a["ImageURL"]})
    cams.sort(key=lambda c: c["mi"])
    urban, rest = [c for c in cams if c["mi"] < 22], [c for c in cams if c["mi"] >= 22]
    thinned, last = [], -99
    for c in urban:
        if c["mi"] - last >= 3:
            thinned.append(c)
            last = c["mi"]
    out, seen = [], set()
    for c in thinned + rest:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        out.append(c)
    return out


def faa_cams():
    out = []
    for site, lat, lon, label, cams in FAA_CAMS:
        mi = locate(lat, lon)[1]
        for cam_id, facing in cams:
            last = get(f"{FAA}/cameras/{cam_id}/images/last/1", tries=2, ua=BROWSER_UA, referer="https://weathercams.faa.gov/map")
            img = ((last or {}).get("payload") or [None])[0]
            if not img or is_stale(img.get("imageDatetime", "").replace("Z", "+00:00"), 3):
                continue
            out.append({"mi": mi, "title": f"{label}, looking {facing}", "src": "faa",
                        "url": img["imageUri"], "taken": img["imageDatetime"]})
    return out


def backup_cams(tc, wsdot):
    out = []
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


def nws_point(cp):
    name, lat, lon, note = cp
    p = get(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", accept="application/geo+json")
    hourly, alerts = None, None
    if p:
        h = get(p["properties"]["forecastHourly"], accept="application/geo+json")
        if h:
            hourly = [{"t": x["startTime"], "temp": x["temperature"], "pop": (x.get("probabilityOfPrecipitation") or {}).get("value"),
                       "wind": x.get("windSpeed"), "dir": x.get("windDirection"), "sky": x.get("shortForecast")}
                      for x in h["properties"]["periods"]]
    a = get(f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}", accept="application/geo+json")
    if a:
        alerts = [{"id": x["properties"]["id"], "event": x["properties"]["event"], "severity": x["properties"]["severity"],
                   "headline": x["properties"].get("headline"), "area": x["properties"].get("areaDesc"),
                   "ends": x["properties"].get("ends") or x["properties"].get("expires"),
                   "desc": x["properties"].get("description"), "instr": x["properties"].get("instruction")}
                  for x in a.get("features", [])]
    return hourly, alerts


def main():
    feeds = tripcheck()
    wsdot = get("https://data.wsdot.wa.gov/travelcenter/Cameras.json")
    with ThreadPoolExecutor(5) as ex:
        wx = list(ex.map(nws_point, CHECKPOINTS))
    alerts = {}
    checkpoints = []
    for cp, (hourly, al) in zip(CHECKPOINTS, wx):
        name, lat, lon, note = cp
        mi = locate(lat, lon)[1]
        ids = []
        for x in al or []:
            alerts.setdefault(x["id"], dict(x, at=[]))["at"].append(name)
            ids.append(x["id"])
        checkpoints.append({"name": name, "mi": mi, "lat": lat, "lon": lon, "note": note,
                            "hourly": (hourly or [])[:96], "alerts": ids, "wxOk": hourly is not None})
    data = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "totalMi": round(TOTAL_MI, 1),
        "checkpoints": checkpoints,
        "route": [[route[i][0], route[i][1], round(cum[i] / 1.609, 2)] for i in range(0, len(route), 2)] + [[route[-1][0], route[-1][1], round(TOTAL_MI, 2)]],
        "nwsAlerts": list(alerts.values()),
        "reports": build_reports(feeds["rw"]),
        "stations": build_stations(feeds["RWIS"]),
        "incidents": build_incidents(feeds["INCD"], feeds["EVENT"]),
        "tcAlerts": build_alerts(feeds["ALRT"]),
        "cams": sorted(build_cams(feeds["cctvinventory"], wsdot) + faa_cams(), key=lambda c: c["mi"]),
        "backupCams": backup_cams(feeds["cctvinventory"], wsdot),
        "sources": {k: v is not None for k, v in dict(feeds, wsdot=wsdot).items()},
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"ok: {len(data['cams'])} cams + {len(data['backupCams'])} backup, {len(data['reports'])} reports, {len(data['stations'])} stations, "
          f"{len(data['incidents'])} incidents, {len(data['tcAlerts'])} tc alerts, {len(data['nwsAlerts'])} nws alerts, "
          f"{sum(c['wxOk'] for c in checkpoints)}/{len(checkpoints)} forecasts")


if __name__ == "__main__":
    main()
