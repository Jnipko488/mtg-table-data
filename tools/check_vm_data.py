#!/usr/bin/env python3
"""Sanity-check the vending machine data files before they are committed.

Checks
* vm_core_v3.txt and every vm_setsNN_v3.txt end with the end marker the vending
  script expects (Z\\1sVMDATA3-...\\1), the core marker is exactly the one the
  installed script pins, and each set file's marker matches the bundle list in
  vm_core_v3.txt.
* The files parse with the same rules as the script's parser (every entry is a
  known op with the right number of arguments, tables open/close, end marker
  and entry count match).
* Card row counts did not drop sharply compared with the version on main.
* vm_images_v3.txt parses, ends with VMIMG1-END <count>, and its count matches.
* A sample of image URLs returns HTTP 200: klrmngr URLs for printings not in the
  fallback list, and the Scryfall URLs in the fallback list through wsrv.nl.
"""
import glob, json, os, random, re, subprocess, sys, time, urllib.request, urllib.error
from urllib.parse import quote

REPO = sys.argv[1] if len(sys.argv) > 1 else "."
BASE = sys.argv[2] if len(sys.argv) > 2 else None  # git ref to compare counts with, e.g. origin/main
UA = "mtg-table-data-vm-check/1.0 (https://github.com/Jnipko488/mtg-table-data)"
CORE_TOKEN = "VMDATA3-core-34e7f28b14fb7c6e-95100"
CORE_COUNT = 95100
ARGS = {"G": 2, "L": 2, "I": 1, "J": 2, "T": 1, "K": 2, "Z": 1, "B": 2, "W": 2}
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
errors = []


def err(msg):
    errors.append(msg)
    print("ERROR:", msg)


def parse(text, token, count):
    """Mirror of the vending script's data parser. Returns number of card rows."""
    toks = text.split("\x01")
    if toks and toks[-1] == "":
        toks = toks[:-1]
    stack, op, args, entries, end = [], None, [], 0, None
    rows = 0
    for tok in toks:
        entries += 1
        if op is None and not stack:
            if tok not in ARGS:
                raise ValueError(f"unknown entry {tok[:20]!r} at entry {entries}")
            op = tok
            continue
        c = tok[:1]
        if c == "{":
            stack.append({"t": {}, "hk": False, "k": None}); have = False; v = None
        else:
            have = True
            if c == "}":
                if not stack or stack[-1]["hk"]:
                    raise ValueError(f"bad table end at entry {entries}")
                v = stack.pop()["t"]
            elif c == "s":
                v = tok[1:]
            elif c == "n":
                v = float(tok[1:])
            elif c in "tf":
                v = c == "t"
            else:
                raise ValueError(f"bad value {tok[:20]!r} at entry {entries}")
        if not have:
            continue
        if stack:
            fr = stack[-1]
            if fr["hk"]:
                fr["hk"] = False
            else:
                fr["k"] = v; fr["hk"] = True
        else:
            args.append(v)
            if len(args) == ARGS[op]:
                if op == "Z":
                    if args[0] != token:
                        raise ValueError(f"version mismatch (got {args[0]})")
                    if count is not None and entries != count:
                        raise ValueError(f"entry count {entries} expected {count}")
                    end = entries
                if op == "B" and isinstance(args[1], str):
                    rows += sum(1 for l in args[1].split("\n") if UUID.match(l.split("\t")[0]))
                op, args = None, []
    if end is None:
        raise ValueError("no end marker parsed")
    return rows


def read(fn):
    return open(os.path.join(REPO, fn), encoding="utf-8").read()


def base_text(fn):
    if not BASE:
        return None
    r = subprocess.run(["git", "-C", REPO, "show", f"{BASE}:{fn}"], capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


core = read("vm_core_v3.txt")
if not core.endswith("Z\x01s" + CORE_TOKEN + "\x01"):
    err("vm_core_v3.txt end marker changed; the installed script would reject it")
try:
    rows = parse(core, CORE_TOKEN, CORE_COUNT)
    print("vm_core_v3.txt parses,", rows, "card rows in set texts")
except Exception as e:
    err(f"vm_core_v3.txt does not parse: {e}")

# bundle list from core
parts = core.split("\x01")
bundles = {}
try:
    i = parts.index("sVM_V3_BUNDLES")
    seg = parts[i:]
    for k in range(len(seg) - 5):
        if seg[k] == "sname" and seg[k + 2] == "stoken" and seg[k + 4] == "scount":
            bundles[seg[k + 1][1:]] = (seg[k + 3][1:], int(seg[k + 5][1:]))
except ValueError:
    err("VM_V3_BUNDLES missing from core")
print("bundles listed in core:", len(bundles))

setfiles = sorted(os.path.basename(f) for f in glob.glob(os.path.join(REPO, "vm_sets*_v3.txt")))
if set(setfiles) != set(bundles):
    err(f"set files {sorted(set(setfiles))} do not match bundles in core {sorted(bundles)}")
total_rows = 0
for fn in setfiles:
    t = read(fn)
    tok, cnt = bundles.get(fn, (None, None))
    if tok and not t.endswith("Z\x01s" + tok + "\x01"):
        err(f"{fn}: end marker does not match core bundle list ({tok})")
        continue
    try:
        n = parse(t, tok, cnt)
        total_rows += n
    except Exception as e:
        err(f"{fn} does not parse: {e}")
print("set files parse; card rows:", total_rows)

# count drops
def card_rows(t):
    return sum(1 for l in t.split("\n") for s in [l.split("\x01")[-1]] if UUID.match(s.split("\t")[0]))

for fn in ["vm_core_v3.txt"] + setfiles:
    b = base_text(fn)
    if b is None:
        continue
    old, new = card_rows(b), card_rows(read(fn))
    if old and new < old * 0.95:
        err(f"{fn}: card rows dropped from {old} to {new}")

# image fallback file
img = read("vm_images_v3.txt")
fb = []
for line in img.splitlines():
    if not line or line.startswith("#"):
        continue
    if line.startswith("VMIMG1-END"):
        endn = int(line.split()[1]); continue
    p = line.split("\t")
    if len(p) != 3 or not UUID.match(p[0]) or p[1] not in ("front", "back") or not p[2].startswith("https://cards.scryfall.io/"):
        err(f"vm_images_v3.txt bad line: {line[:80]}")
        continue
    fb.append(p)
if "endn" not in dir() or endn != len(fb):
    err("vm_images_v3.txt end marker missing or count mismatch")
if not img.endswith("\n") or "VMIMG1-END" not in img:
    err("vm_images_v3.txt has no end marker")
print("vm_images_v3.txt fallback entries:", len(fb))
b = base_text("vm_images_v3.txt")
if b is not None:
    old = sum(1 for l in b.splitlines() if l[:1] in "0123456789abcdef" and "\t" in l)
    if old and len(fb) < old * 0.5:
        err(f"vm_images_v3.txt shrank from {old} to {len(fb)} entries")


def status(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": UA, "Range": "bytes=0-0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return e.code
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return 0


random.seed()
fbkeys = {(p[0], p[1]) for p in fb}
ids = set()
for fn in ["vm_core_v3.txt"] + setfiles:
    ids.update(re.findall(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", read(fn)))
klr_sample = random.sample(sorted(i for i in ids if UUID.match(i) and (i, "front") not in fbkeys), 40)
bad = 0; checked = 0
for i in klr_sample:
    st = status(f"https://img.klrmngr.com/large/front/{i[0]}/{i[1]}/{i}.jpg")
    if st == 404:
        # not an image? (some referenced ids are oracle ids) -> ignore only if Scryfall has no such printing
        if status(f"https://cards.scryfall.io/large/front/{i[0]}/{i[1]}/{i}.jpg") == 404:
            continue
        checked += 1
        bad += 1; err(f"klrmngr sample {i}: HTTP 404 but not in vm_images_v3.txt")
        continue
    checked += 1
    if st != 200 and st != 206:
        bad += 1; err(f"klrmngr sample {i}: HTTP {st}")
print(f"klrmngr sample: {checked} checked, {bad} bad")
for p in random.sample(fb, min(25, len(fb))):
    st = status("https://wsrv.nl/?url=" + quote(p[2], safe="") + "&output=jpg&q=86")
    if st not in (200, 206):
        err(f"fallback sample {p[0]} {p[1]} via proxy: HTTP {st}")
print("fallback sample checked")

if errors:
    print(f"{len(errors)} problem(s)"); sys.exit(1)
print("all checks passed")
