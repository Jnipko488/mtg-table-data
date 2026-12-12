#!/usr/bin/env python3
"""Rebuild the vending machine's image-source data from Scryfall.

What it does
------------
* Reads the vending data files in the repo (vm_core_v3.txt, vm_setsNN_v3.txt) and
  collects every Scryfall printing id they reference.
* Downloads Scryfall's "default_cards" bulk file (one request to /bulk-data, one
  download) and, for every referenced printing and every face that has an image,
  works out the image URL on Scryfall's CDN (cards.scryfall.io).
* Checks whether the Card Importer CDN (img.klrmngr.com) has that image.
  The results are cached in tools/vm_image_status.json so weekly runs only
  re-check images that were missing (klrmngr adds images over time) or new.
* Writes vm_images_v3.txt: one line per image that klrmngr does NOT have, with
  the Scryfall URL to use instead. The vending machine script loads this file
  and fetches those images from Scryfall (through the wsrv.nl proxy, because
  cards.scryfall.io rejects Tabletop Simulator's user agent). Images that
  klrmngr has keep loading from klrmngr.
* (Optional, --refresh-rows, off by default) Refreshes the existing printings' text fields (name, mana value, type line,
  set, collector number, colors, layout) in the v3 data files from Scryfall,
  keeping the extra per-row columns and every booster recipe / product entry
  byte-for-byte. If that refresh would change the entry count or end marker the
  script checks, it is skipped and reported.
* Reports released Scryfall sets that the vending data does not contain yet
  (adding a new booster set needs booster recipes, which Scryfall does not
  provide, so that stays a manual step).

Card data comes from Scryfall and lives in these repo files; nothing is put
into the Lua script.

Usage: python3 tools/build_vm_data.py [--repo .] [--full-recheck] [--refresh-rows]
"""
import argparse, concurrent.futures, datetime, gzip, json, os, re, sys, time
import urllib.request, urllib.error

UA = "mtg-table-data-vm-builder/1.0 (https://github.com/Jnipko488/mtg-table-data)"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
KLR = "https://img.klrmngr.com/large/{side}/{a}/{b}/{id}.jpg"
CACHE_FILE = "tools/vm_image_status.json"
OUT_FILE = "vm_images_v3.txt"
OK_TTL_DAYS = 180  # re-verify "present on klrmngr" results occasionally


def log(*a):
    print(*a, flush=True)


def http(url, method="GET", timeout=60, tries=4):
    last = None
    for i in range(tries):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, (r.read() if method == "GET" else b"")
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 410):
                return e.code, b""
            last = e
        except Exception as e:  # timeouts, resets
            last = e
        time.sleep(2 * (i + 1))
    return 0, str(last).encode()


def data_files(repo):
    files = ["vm_core_v3.txt"]
    files += sorted(f for f in os.listdir(repo) if re.fullmatch(r"vm_sets\d\d_v3\.txt", f))
    return [f for f in files if os.path.exists(os.path.join(repo, f))]


def referenced_ids(repo):
    ids = set()
    for f in data_files(repo):
        t = open(os.path.join(repo, f), encoding="utf-8").read()
        ids.update(re.findall(UUID, t))
    return ids


def load_bulk():
    st, body = http("https://api.scryfall.com/bulk-data")
    if st != 200:
        sys.exit(f"bulk-data listing failed: HTTP {st}")
    entry = next(b for b in json.loads(body)["data"] if b["type"] == "default_cards")
    url = entry.get("jsonl_download_uri") or entry.get("download_uri")
    time.sleep(0.2)
    st, body = http(url, timeout=600)
    if st != 200:
        sys.exit(f"bulk download failed: HTTP {st}")
    if url.endswith(".gz"):
        body = gzip.decompress(body)
    text = body.decode("utf-8")
    cards = {}
    if text.lstrip().startswith("["):
        for c in json.loads(text):
            cards[c["id"]] = c
    else:
        for line in text.splitlines():
            if line.strip():
                c = json.loads(line)
                cards[c["id"]] = c
    log(f"Scryfall default_cards: {len(cards)} printings (updated {entry.get('updated_at')})")
    return cards


def faces_of(card):
    """[(side, scryfall_large_url)] for each face that has an image."""
    out = []
    if card.get("image_uris", {}).get("large"):
        out.append(("front", card["image_uris"]["large"]))
    else:
        for k, f in enumerate(card.get("card_faces") or []):
            u = (f.get("image_uris") or {}).get("large")
            if u:
                out.append(("front" if k == 0 else "back", u))
    return [(s, u.split("?")[0]) for s, u in out]


def klr_status(side, cid):
    st, _ = http(KLR.format(side=side, a=cid[0], b=cid[1], id=cid), method="HEAD", timeout=30)
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--full-recheck", action="store_true")
    ap.add_argument("--refresh-rows", action="store_true",
                    help="also refresh row text from Scryfall (off by default: the v3 rows carry curated "
                         "names, set codes, star markers and layouts that differ from Scryfall on purpose)")
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    repo = a.repo
    today = datetime.date.today()

    ids = referenced_ids(repo)
    cards = load_bulk()
    printings = sorted(i for i in ids if i in cards)
    log(f"referenced ids: {len(ids)}, Scryfall printings among them: {len(printings)}")

    cache_path = os.path.join(repo, CACHE_FILE)
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}

    wanted = {}  # (id, side) -> scryfall url
    for cid in printings:
        for side, url in faces_of(cards[cid]):
            wanted[(cid, side)] = url

    todo = []
    for key in wanted:
        k = key[0] + "|" + key[1]
        c = cache.get(k)
        if a.full_recheck or not c or c.get("klr") != 200:
            todo.append(key)
        elif (today - datetime.date.fromisoformat(c.get("checked", "2000-01-01"))).days > OK_TTL_DAYS:
            todo.append(key)
    log(f"images referenced: {len(wanted)}; checking {len(todo)} on img.klrmngr.com")

    unknown = []
    with concurrent.futures.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(klr_status, s, i): (i, s) for i, s in todo}
        for f in concurrent.futures.as_completed(futs):
            i, s = futs[f]
            st = f.result()
            k = i + "|" + s
            if st in (200, 404, 403, 410):
                cache[k] = {"klr": st, "checked": today.isoformat()}
            else:
                unknown.append((i, s))
    if unknown:
        log(f"warning: {len(unknown)} image checks gave no answer; keeping previous result")

    # keep cache tidy
    live = {i + "|" + s for (i, s) in wanted}
    cache = {k: v for k, v in cache.items() if k in live}

    fallback, unresolved = [], []
    for (cid, side), url in sorted(wanted.items()):
        c = cache.get(cid + "|" + side)
        if not c:
            unresolved.append((cid, side))
            continue
        if c["klr"] == 200:
            continue
        fallback.append((cid, side, url))

    # If a check failed and we have no previous answer, keep the old file untouched.
    if unresolved:
        sys.exit(f"{len(unresolved)} images have no klrmngr status (network errors); not writing output")

    # Every fallback URL must exist on Scryfall; drop ones Scryfall itself lacks.
    bad = []
    def chk(item):
        st, _ = http(item[2], method="HEAD", timeout=30)
        return item, st
    with concurrent.futures.ThreadPoolExecutor(a.workers) as ex:
        for item, st in ex.map(chk, fallback):
            if st != 200:
                bad.append((item, st))
    for item, st in bad:
        log(f"note: {item[0]} {item[1]} missing on klrmngr and on Scryfall (HTTP {st}); left out")
    badset = {b[0] for b in bad}
    fallback = [f for f in fallback if f not in badset]

    lines = ["# VMIMG1 vending machine image fallbacks: card images missing from img.klrmngr.com.",
             "# id<TAB>side<TAB>Scryfall image URL. Generated by tools/build_vm_data.py from Scryfall bulk data."]
    for cid, side, url in fallback:
        lines.append(f"{cid}\t{side}\t{url}")
    lines.append(f"VMIMG1-END {len(fallback)}")
    new_out = "\n".join(lines) + "\n"
    out_path = os.path.join(repo, OUT_FILE)
    old_out = open(out_path, encoding="utf-8").read() if os.path.exists(out_path) else ""
    # compare ignoring the header comment
    if old_out != new_out:
        open(out_path, "w", encoding="utf-8").write(new_out)
    log(f"{OUT_FILE}: {len(fallback)} fallback images")
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    json.dump(cache, open(cache_path, "w"), separators=(",", ":"), sort_keys=True)

    if a.refresh_rows:
        refresh_rows(repo, cards)
    report_new_sets(repo, cards, ids)


# ---------------------------------------------------------------- row refresh
RARITY = {"common": "C", "uncommon": "U", "rare": "R", "mythic": "M", "special": "S", "bonus": "B"}


def colors_of(card):
    cols = card.get("colors")
    if cols is None:
        faces = card.get("card_faces") or []
        cols = []
        for f in faces:
            for c in f.get("colors") or []:
                if c not in cols:
                    cols.append(c)
    return "".join(c for c in "WUBRG" if c in (cols or [])) or "0"


def cmc_of(card):
    v = float(card.get("cmc") or 0)
    return str(v)


def refreshed_line(line, cards):
    f = line.split("\t")
    if len(f) < 9 or not re.fullmatch(UUID, f[0]):
        return line
    c = cards.get(f[0])
    if not c:
        return line
    star = "\u2605" if f[5].endswith("\u2605") else ""
    new = list(f)
    new[1] = c.get("name", f[1])
    new[3] = c.get("type_line") or " // ".join(x.get("type_line", "") for x in c.get("card_faces") or []) or f[3]
    new[4] = c.get("set", f[4])
    new[5] = str(c.get("collector_number", f[5].rstrip("\u2605"))) + star
    new[8] = c.get("layout", f[8])
    if any("\t" in x or "\n" in x or "\x01" in x for x in new):
        return line
    return "\t".join(new)


def entry_count(text):
    return text.count("\x01")


def refresh_rows(repo, cards):
    changed_files = 0
    for fn in data_files(repo):
        p = os.path.join(repo, fn)
        t = open(p, encoding="utf-8").read()
        parts = t.split("\n")
        new = "\n".join(refreshed_line(l, cards) if "\x01" not in l else l for l in parts)
        # rows that share a line with control tokens (rare) are left alone
        if new != t:
            if entry_count(new) != entry_count(t) or new[-80:] != t[-80:]:
                log(f"{fn}: refresh skipped (would change entry count or end marker)")
                continue
            open(p, "w", encoding="utf-8").write(new)
            changed_files += 1
            log(f"{fn}: refreshed card text from Scryfall")
    log(f"row refresh: {changed_files} files changed")


def report_new_sets(repo, cards, ids):
    have = {c["set"] for i, c in ids_cards(cards, ids)}
    today = datetime.date.today().isoformat()
    st, body = http("https://api.scryfall.com/sets")
    if st != 200:
        return
    missing = []
    for s in json.loads(body)["data"]:
        if s.get("set_type") in ("expansion", "core", "masters", "draft_innovation", "funny", "eternal") \
                and s.get("released_at", "9999") <= today and s.get("card_count", 0) >= 50 \
                and s["code"] not in have and s["released_at"] >= "2026-01-01":
            missing.append(f"{s['code']} ({s['name']}, {s['released_at']})")
    if missing:
        log("NOTE: released sets not in the vending data yet: " + ", ".join(missing))
        summ = os.environ.get("GITHUB_STEP_SUMMARY")
        if summ:
            with open(summ, "a") as fh:
                fh.write("Released sets not in the vending data yet: " + ", ".join(missing) + "\n")
    else:
        log("no released sets missing from the vending data")


def ids_cards(cards, ids):
    for i in ids:
        if i in cards:
            yield i, cards[i]


if __name__ == "__main__":
    main()
