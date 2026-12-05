"""Replace the iPhone screenshots of one App Store version through the App Store Connect API.
Run by .github/workflows/asc-shots.yml:  python3 ios/ci/asc_shots.py 3.0.0
6.7"/6.9" set  <- store/shots/*.png     (1284x2778)
6.1"/6.3" set  <- store/shots-6.1/*.png (1179x2556), only if that set already exists.
The key never leaves the runner and is never printed."""
import glob, hashlib, json, os, sys, time, urllib.request, urllib.error
import jwt

APP = "6818137675"
API = "https://api.appstoreconnect.apple.com/v1"
key = open(os.environ["ASC_KEY_PATH"]).read()
now = int(time.time())
TOK = jwt.encode({"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now + 1100, "aud": "appstoreconnect-v1"},
                 key, algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"]})


def call(method, path, body=None):
    req = urllib.request.Request(path if path.startswith("http") else API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        print(f"{method} {path} -> {e.code}: {e.read().decode()[:1500]}")
        raise SystemExit(1)


SOURCES = {"APP_IPHONE_67": "store/shots", "APP_IPHONE_69": "store/shots", "APP_IPHONE_61": "store/shots-6.1", "APP_IPHONE_63": "store/shots-6.1"}

ver = sys.argv[1]
vs = call("GET", f"/apps/{APP}/appStoreVersions?filter[platform]=IOS&filter[versionString]={ver}")["data"]
if not vs:
    print("no version", ver); raise SystemExit(2)
vid = vs[0]["id"]
for loc in call("GET", f"/appStoreVersions/{vid}/appStoreVersionLocalizations")["data"]:
    print("locale", loc["attributes"]["locale"])
    sets = call("GET", f"/appStoreVersionLocalizations/{loc['id']}/appScreenshotSets")["data"]
    have = {s["attributes"]["screenshotDisplayType"]: s["id"] for s in sets}
    print("  sets:", list(have))
    if not any(t in have for t in ("APP_IPHONE_67", "APP_IPHONE_69")):
        have["APP_IPHONE_67"] = call("POST", "/appScreenshotSets", {"data": {"type": "appScreenshotSets",
            "attributes": {"screenshotDisplayType": "APP_IPHONE_67"},
            "relationships": {"appStoreVersionLocalization": {"data": {"type": "appStoreVersionLocalizations", "id": loc["id"]}}}}})["data"]["id"]
    for dtype, sid in have.items():
        if dtype not in SOURCES:
            print("  leaving", dtype); continue
        for old in call("GET", f"/appScreenshotSets/{sid}/appScreenshots")["data"]:
            call("DELETE", f"/appScreenshots/{old['id']}")
        for f in sorted(glob.glob(SOURCES[dtype] + "/*.png")):
            data = open(f, "rb").read()
            shot = call("POST", "/appScreenshots", {"data": {"type": "appScreenshots",
                "attributes": {"fileName": os.path.basename(f), "fileSize": len(data)},
                "relationships": {"appScreenshotSet": {"data": {"type": "appScreenshotSets", "id": sid}}}}})["data"]
            for op in shot["attributes"]["uploadOperations"]:
                part = data[op["offset"]:op["offset"] + op["length"]]
                req = urllib.request.Request(op["url"], data=part, method=op["method"],
                                             headers={h["name"]: h["value"] for h in op["requestHeaders"]})
                urllib.request.urlopen(req).read()
            call("PATCH", f"/appScreenshots/{shot['id']}", {"data": {"type": "appScreenshots", "id": shot["id"],
                 "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
            print("  ", dtype, os.path.basename(f), "uploaded")
time.sleep(20)
for loc in call("GET", f"/appStoreVersions/{vid}/appStoreVersionLocalizations")["data"]:
    for s in call("GET", f"/appStoreVersionLocalizations/{loc['id']}/appScreenshotSets")["data"]:
        st = [x["attributes"]["assetDeliveryState"]["state"] for x in call("GET", f"/appScreenshotSets/{s['id']}/appScreenshots")["data"]]
        print("check", loc["attributes"]["locale"], s["attributes"]["screenshotDisplayType"], st)
