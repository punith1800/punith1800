#!/usr/bin/env python3
"""
profile/render.py  --  generates every animated SVG card for the GitHub profile README.

    python profile/render.py              # animated cards  -> profile/cards/*.svg
    STATIC=1 python profile/render.py     # final-frame cards (no animation at all)

Environment
    GITHUB_TOKEN   enables live data from the GraphQL API (otherwise labelled SAMPLE data is used)
    STATIC=1       render the final frame only
    OUT_DIR        override output directory (default: profile/cards)

Everything is self-contained SVG: no JavaScript, one inline <style> block (CSS keyframes) plus a
little SMIL, fonts subset to exactly the characters used and embedded as base64 WOFF.
"""
from __future__ import annotations

import base64, colorsys, datetime as dt, hashlib, io, json, math, os, random, re, sys, urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

# ───────────────────────────────────────────────────────────────────────────────
#  CONFIG  —  edit this block, everything else follows
# ───────────────────────────────────────────────────────────────────────────────
CONFIG = {
    "username": "punith1800",
    "name": "Punith",
    "roles": ["DevOps Engineer", "CI/CD Pipeline Builder", "Kubernetes Tinkerer", "Automation Enthusiast"],
    "location": "Bengaluru, India",
    "college": "Best College, Bangalore",          # TODO: put your real college name (and years) here
    "learning": "DevOps Engineering",
    "status": "learning in public",
    # 36 tools shown on the rings (slug must exist in profile/icons.json)
    "rings": [
        ("CI/CD & AUTOMATION", "#FF8A3D", ["git", "github", "gitlab", "githubactions", "jenkins", "argo",
                                           "helm", "ansible", "sonarqubeserver", "trivy", "apachemaven", "gradle"]),
        ("CONTAINERS & PLATFORMS", "#FFD45C", ["docker", "kubernetes", "podman", "istio", "harbor", "linux",
                                               "ubuntu", "redhat", "nginx", "vagrant", "rancher", "k3s"]),
        ("CLOUD, IaC & OBSERVABILITY", "#8FD694", ["terraform", "googlecloud", "cloudflare", "prometheus", "grafana",
                                                   "datadog", "elasticsearch", "python", "gnubash", "go",
                                                   "postgresql", "redis"]),
    ],
    # logos orbiting the avatar
    "orbit": ["docker", "kubernetes", "terraform", "jenkins", "githubactions", "linux", "python", "prometheus"],
    # chat about section  (question, answer)
    "chat": [
        ("Hey! Who are you?", "I'm Punith, a DevOps engineering student from Bengaluru who loves automating everything."),
        ("What are you learning right now?", "DevOps Engineering: CI/CD, containers, Kubernetes and infrastructure as code."),
        ("Which tools do you reach for?", "Docker, Kubernetes, Terraform, Jenkins, GitHub Actions and a lot of Linux."),
        ("Open to opportunities?", "Always. DevOps internships and junior roles especially. Scroll down for my links."),
    ],
    # TODO: replace with your real counts + handles (these are SAMPLE numbers)
    "platforms": [
        {"slug": "leetcode", "name": "LeetCode", "solved": 150, "goal": 300, "handle": "punith1800", "color": "#FF8A3D"},
        {"slug": "codechef", "name": "CodeChef", "solved": 60, "goal": 150, "handle": "punith1800", "color": "#FF9EB1"},
        {"slug": "geeksforgeeks", "name": "GeeksforGeeks", "solved": 120, "goal": 250, "handle": "punith1800", "color": "#8FD694"},
        {"slug": "hackerrank", "name": "HackerRank", "solved": 90, "goal": 200, "handle": "punith1800", "color": "#FFD45C"},
    ],
    # TODO: replace with your real projects (these are SAMPLE placeholders)
    "projects": [
        {"repo": "ci-cd-pipeline", "desc": "Jenkins and GitHub Actions pipeline that builds, tests and ships containers on every push.",
         "lang": "Shell", "tech": ["jenkins", "docker", "githubactions"], "color": "#FF8A3D"},
        {"repo": "k8s-gitops", "desc": "Kubernetes manifests, Helm charts and Argo CD apps for a GitOps-driven cluster.",
         "lang": "YAML", "tech": ["kubernetes", "helm", "argo"], "color": "#FF9EB1"},
        {"repo": "terraform-infra", "desc": "Reusable Terraform modules that provision cloud networks, VMs and storage.",
         "lang": "HCL", "tech": ["terraform", "googlecloud", "ansible"], "color": "#8FD694"},
        {"repo": "observability-stack", "desc": "Prometheus and Grafana dashboards with alerting for containerised services.",
         "lang": "Python", "tech": ["prometheus", "grafana", "docker"], "color": "#FFD45C"},
    ],
    # TODO: replace with your real links
    "links": {
        "email": "mailto:your-email@example.com",
        "linkedin": "https://www.linkedin.com/in/your-handle/",
        "leetcode": "https://leetcode.com/u/punith1800/",
        "codechef": "https://www.codechef.com/users/punith1800",
        "geeksforgeeks": "https://www.geeksforgeeks.org/user/punith1800/",
        "hackerrank": "https://www.hackerrank.com/profile/punith1800",
    },
    "footer": "Thanks for stopping by — let's build something that scales.",
}

# ───────────────────────────────────────────────────────────────────────────────
#  constants
# ───────────────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
OUT = Path(os.environ.get("OUT_DIR", ROOT / "cards"))
STATIC = os.environ.get("STATIC") == "1"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
USER = CONFIG["username"]

W, HALF = 1280, 630
BG, BORDER, TEXT, MUTED = "#0F1012", "#26292E", "#F3EEE6", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
DARK = "#17130D"          # dark text on solid colour cards
PANEL = "#16181B"

ICONS = json.loads((ROOT / "icons.json").read_text())


def esc(s: object) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def f(n: float, p: int = 2) -> str:
    s = f"{n:.{p}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def hex2rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(c) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in c)


def mix(a: str, b: str, t: float) -> str:
    A, B = hex2rgb(a), hex2rgb(b)
    return rgb2hex([A[i] + (B[i] - A[i]) * t for i in range(3)])


def shade(h: str, k: float) -> str:
    """k<1 darkens, k>1 lightens"""
    return mix(h, "#000000", 1 - k) if k < 1 else mix(h, "#FFFFFF", k - 1)


def lum(h: str) -> float:
    r, g, b = [v / 255 for v in hex2rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def brand_color(slug: str) -> str:
    """brand colour, darkened when it would vanish on a cream ball"""
    h = "#" + ICONS[slug]["hex"]
    if lum(h) > 0.62:
        h = shade(h, 0.62)
    return h


# ───────────────────────────────────────────────────────────────────────────────
#  fonts: Bricolage Grotesque 500/700/800 + Fragment Mono  (@fontsource), subset per card
# ───────────────────────────────────────────────────────────────────────────────
FONT_DIR = ROOT / "fonts"
FONT_SPECS = {   # key -> (npm package, file stem, weight, local fallback)
    ("BG", 500): ("bricolage-grotesque", "bricolage-grotesque", 500, "BricolageGrotesque-Regular.ttf"),
    ("BG", 700): ("bricolage-grotesque", "bricolage-grotesque", 700, "BricolageGrotesque-Bold.ttf"),
    ("BG", 800): ("bricolage-grotesque", "bricolage-grotesque", 800, "BricolageGrotesque-Bold.ttf"),
    ("FM", 400): ("fragment-mono", "fragment-mono", 400, "LiberationMono-Regular.ttf"),
}
FONT_NOTES: list[str] = []


def _download(url: str, dest: Path) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-cards"})
        with urllib.request.urlopen(req, timeout=12) as r:
            data = r.read()
        if len(data) < 2000:
            return False
        dest.write_bytes(data)
        return True
    except Exception:
        return False


class Face:
    def __init__(self, key):
        pkg, stem, weight, local = FONT_SPECS[key]
        self.key = key
        cached = FONT_DIR / f"{stem}-latin-{weight}-normal.woff"
        if not cached.exists():
            FONT_DIR.mkdir(exist_ok=True)
            url = f"https://cdn.jsdelivr.net/npm/@fontsource/{pkg}@5/files/{stem}-latin-{weight}-normal.woff"
            _download(url, cached)
        if cached.exists():
            self.path, self.source = cached, "@fontsource"
        else:
            self.path, self.source = FONT_DIR / local, "local fallback"
            FONT_NOTES.append(f"{key[0]} {key[1]}: using {local} (could not fetch @fontsource/{pkg})")
        tt = TTFont(str(self.path))
        self.upm = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hmtx = tt["hmtx"]
        self.space = self.hmtx[self.cmap[32]][0] / self.upm if 32 in self.cmap else 0.3

    def adv(self, ch: str) -> float:
        g = self.cmap.get(ord(ch))
        return self.hmtx[g][0] / self.upm if g else self.space

    def width(self, text: str, size: float) -> float:
        return sum(self.adv(c) for c in text) * size

    def subset_b64(self, chars: set[str]) -> str:
        opts = subset.Options()
        opts.flavor = "woff"
        opts.layout_features = ["kern", "liga", "calt"]
        opts.name_IDs = [1, 2]
        opts.notdef_outline = True
        opts.hinting = False
        opts.desubroutinize = True
        sub = subset.Subsetter(opts)
        tt = TTFont(str(self.path))
        sub.populate(text="".join(sorted(chars | {" "})))
        sub.subset(tt)
        tt.flavor = "woff"
        buf = io.BytesIO()
        tt.save(buf)
        return base64.b64encode(buf.getvalue()).decode()


_FACES: dict = {}


def face(fam: str, w: int) -> Face:
    key = (fam, w)
    if key not in _FACES:
        _FACES[key] = Face(key)
    return _FACES[key]


def tw(text: str, size: float, fam: str = "BG", w: int = 500) -> float:
    return face(fam, w).width(text, size)


def wrap(text: str, size: float, maxw: float, fam: str = "BG", w: int = 500) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if tw(trial, size, fam, w) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


# ───────────────────────────────────────────────────────────────────────────────
#  Card builder
# ───────────────────────────────────────────────────────────────────────────────
class Card:
    def __init__(self, name: str, w: int, h: int, title: str = "", bg: bool = True, sample: bool = False):
        self.name, self.w, self.h, self.title = name, w, h, title
        self.defs: list[str] = []
        self.css: list[str] = []
        self.body: list[str] = []
        self.chars: dict = {}
        self.sample = sample
        self.bg = bg

    # -- collection helpers
    def add(self, s: str):
        self.body.append(s)

    def d(self, s: str):
        self.defs.append(s)

    def anim(self, css: str):
        """CSS that only exists in animated mode (STATIC=1 renders the base = final frame)"""
        if not STATIC:
            self.css.append(css)

    def smil(self, s: str) -> str:
        return "" if STATIC else s

    def _reg(self, text: str, fam: str, w: int):
        self.chars.setdefault((fam, w), set()).update(text)

    def t(self, x, y, text, size=14, fam="BG", w=500, fill=TEXT, anchor="start", extra="", op=None) -> float:
        """add <text>, register glyphs for subsetting, return advance width"""
        text = str(text)
        self._reg(text, fam, w)
        cls = f"{'b' if fam == 'BG' else 'm'}{w // 100}"
        o = f' opacity="{f(op)}"' if op is not None else ""
        self.add(f'<text x="{f(x)}" y="{f(y)}" class="{cls}" font-size="{f(size)}" fill="{fill}" '
                 f'text-anchor="{anchor}"{o} {extra}>{esc(text)}</text>')
        return tw(text, size, fam, w)

    def txt_el(self, x, y, text, size, fam, w, fill, anchor="start", extra="") -> str:
        """like t() but returns the string (so it can be wrapped in animated groups)"""
        text = str(text)
        self._reg(text, fam, w)
        cls = f"{'b' if fam == 'BG' else 'm'}{w // 100}"
        return (f'<text x="{f(x)}" y="{f(y)}" class="{cls}" font-size="{f(size)}" fill="{fill}" '
                f'text-anchor="{anchor}" {extra}>{esc(text)}</text>')

    def logo(self, slug, cx, cy, size, fill) -> str:
        d = ICONS[slug]["d"]
        s = size / 24
        return f'<path d="{d}" transform="translate({f(cx - size / 2)} {f(cy - size / 2)}) scale({f(s, 4)})" fill="{fill}"/>'

    def frame(self):
        """card background, border"""
        self.add(f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="18" fill="{BG}" stroke="{BORDER}"/>')

    def heading(self, text, sub=""):
        self.t(34, 50, text, 26, "BG", 800, TEXT)
        if sub:
            self.t(34, 74, sub, 12, "FM", 400, MUTED)

    def build(self) -> str:
        faces = []
        for (fam, w), chars in sorted(self.chars.items()):
            fc = face(fam, w)
            b64 = fc.subset_b64(chars)
            name = fam
            faces.append(f"@font-face{{font-family:{name};font-weight:{w};src:url(data:font/woff;base64,{b64}) format('woff')}}")
        base = (".b5{font-family:BG,'Segoe UI',Arial,sans-serif;font-weight:500}"
                ".b7{font-family:BG,'Segoe UI',Arial,sans-serif;font-weight:700}"
                ".b8{font-family:BG,'Segoe UI',Arial,sans-serif;font-weight:800}"
                ".m4{font-family:FM,ui-monospace,Menlo,Consolas,monospace;font-weight:400}"
                ".still{display:none}"
                "[class]{transform-box:fill-box;transform-origin:center}"
                ".vb{transform-box:view-box}")
        rm = ""
        if STATIC:
            base += ".motion{display:none}.still{display:inline}"
        else:
            rm = ("@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}"
                  ".motion{display:none}.still{display:inline}}")
        style = "<style>" + "".join(faces) + base + "".join(self.css) + rm + "</style>"
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                 f'width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img" '
                 f'aria-label="{esc(self.title or self.name)}">',
                 f"<title>{esc(self.title or self.name)}</title>",
                 style, "<defs>", "".join(self.defs), "</defs>"]
        if self.bg:
            parts.append(f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="18" fill="{BG}" stroke="{BORDER}"/>')
        parts.append("".join(self.body))
        parts.append("</svg>")
        return "".join(parts)

    def save(self):
        if self.sample and self.bg:
            self.t(self.w - 22, self.h - 16, "sample data", 10, "FM", 400, MUTED, "end", 'opacity=".55"')
        svg = self.build()
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{self.name}.svg").write_text(svg, encoding="utf-8")
        print(f"  {self.name}.svg  {len(svg) / 1024:.0f} KB")


# ───────────────────────────────────────────────────────────────────────────────
#  Data  (GitHub GraphQL + achievements scrape + avatar)  with SAMPLE fallback
# ───────────────────────────────────────────────────────────────────────────────
def gql(query: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-cards"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        out = json.loads(r.read())
    if "errors" in out and "data" not in out:
        raise RuntimeError(out["errors"])
    return out["data"]


def sample_calendar(today: dt.date):
    rnd = random.Random(1800)
    start = today - dt.timedelta(days=((today.weekday() + 1) % 7) + 52 * 7)   # a Sunday, 53 columns
    weeks, d = [], start
    burst = {rnd.randrange(8, 50) for _ in range(5)}
    while d <= today:
        days = []
        for _ in range(7):
            if d > today:
                break
            wk = (d - start).days // 7
            base = rnd.random()
            n = 0
            if d.weekday() < 5 and base > 0.38:
                n = int(rnd.expovariate(1 / 3.2)) + 1
            elif base > 0.8:
                n = rnd.randint(1, 3)
            if wk in burst and n:
                n += rnd.randint(4, 12)
            if wk < 3:
                n = 0
            if (today - d).days < 9:
                n = max(n, rnd.randint(1, 6))
            days.append({"date": d.isoformat(), "contributionCount": n})
            d += dt.timedelta(days=1)
        weeks.append({"contributionDays": days})
    return weeks


def levels_for(counts: list[int]):
    nz = sorted(c for c in counts if c > 0)

    def q(p):
        return nz[min(len(nz) - 1, int(len(nz) * p))] if nz else 1

    cuts = [q(0.25), q(0.5), q(0.75), q(0.92)]

    def lv(c):
        if c <= 0:
            return 0
        if c <= cuts[0]:
            return 1
        if c <= cuts[1]:
            return 2
        if c <= cuts[2]:
            return 3
        if c <= cuts[3]:
            return 4
        return 5

    return lv


def fetch_achievements() -> list | None:
    try:
        req = urllib.request.Request(f"https://github.com/{USER}?tab=achievements",
                                     headers={"User-Agent": "Mozilla/5.0 (profile-cards)"})
        html = urllib.request.urlopen(req, timeout=20).read().decode("utf8", "ignore")
        out, seen = [], set()
        for m in re.finditer(r'alt="Achievement: ([^"]+)"', html):
            name = m.group(1).strip()
            if name in seen:
                continue
            seen.add(name)
            tier = re.search(r">\s*x(\d+)\s*<", html[m.end(): m.end() + 700])
            out.append({"name": name, "tier": int(tier.group(1)) if tier else 1})
        return out or None
    except Exception as e:
        print("  achievements scrape failed:", e)
        return None


def get_data() -> dict:
    today = dt.date.today()
    data = {
        "sample": True, "today": today,
        "name": CONFIG["name"], "created": dt.date(today.year - 2, 6, 1),
        "followers": 14, "stars": 21, "repos": 18, "contributed_to": 6,
        "commits": 842, "prs": 37, "issues": 12, "reviews": 9,
        "weeks": sample_calendar(today),
        "langs": [("Shell", 31, "#89E051"), ("Python", 26, "#3572A5"), ("YAML", 14, "#CB171E"), ("HCL", 11, "#844FBA"),
                  ("Go", 8, "#00ADD8"), ("Dockerfile", 6, "#384D54")],
        "achievements": [{"name": "Pull Shark", "tier": 2}, {"name": "Quickdraw", "tier": 1}, {"name": "YOLO", "tier": 1},
                         {"name": "Starstruck", "tier": 1}, {"name": "Pair Extraordinaire", "tier": 1},
                         {"name": "Galaxy Brain", "tier": 1}],
        "ach_sample": True,
    }
    if TOKEN:
        try:
            created = gql('query{user(login:"%s"){createdAt}}' % USER)["user"]["createdAt"][:10]
            cy = int(created[:4])
            years = "".join(
                f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
                f'{{totalCommitContributions restrictedContributionsCount}} '
                for y in range(cy, today.year + 1))
            q = """query{user(login:"%s"){
              name createdAt followers{totalCount}
              repositories(ownerAffiliations:OWNER,isFork:false,first:100){totalCount nodes{stargazerCount
                languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}
              repositoriesContributedTo(first:1,contributionTypes:[COMMIT,ISSUE,PULL_REQUEST,REPOSITORY]){totalCount}
              pullRequests{totalCount} issues{totalCount}
              contributionsCollection{totalPullRequestReviewContributions
                contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}
              %s }}""" % (USER, years)
            u = gql(q)["user"]
            langs: dict = {}
            for r in u["repositories"]["nodes"]:
                for e in r["languages"]["edges"]:
                    n = e["node"]
                    langs.setdefault(n["name"], [0, n["color"] or "#888888"])
                    langs[n["name"]][0] += e["size"]
            tot = sum(v[0] for v in langs.values()) or 1
            top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:6]
            data.update(
                sample=False, name=u["name"] or CONFIG["name"], created=dt.date.fromisoformat(u["createdAt"][:10]),
                followers=u["followers"]["totalCount"], repos=u["repositories"]["totalCount"],
                stars=sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
                contributed_to=u["repositoriesContributedTo"]["totalCount"],
                prs=u["pullRequests"]["totalCount"], issues=u["issues"]["totalCount"],
                reviews=u["contributionsCollection"]["totalPullRequestReviewContributions"],
                commits=sum(u[k]["totalCommitContributions"] + u[k]["restrictedContributionsCount"]
                            for k in u if re.fullmatch(r"y\d{4}", k)),
                weeks=u["contributionsCollection"]["contributionCalendar"]["weeks"],
                langs=[(n, round(v[0] * 100 / tot, 1), v[1]) for n, v in top])
            print("  live data loaded from the GitHub API")
        except Exception as e:
            print("  GraphQL failed, using SAMPLE data:", e)
    else:
        print("  no GITHUB_TOKEN, using SAMPLE data")
    ach = fetch_achievements()
    if ach:
        data["achievements"], data["ach_sample"] = ach, False
    return data


def get_avatar_b64() -> tuple[str, "Image"]:
    from PIL import Image
    local = ROOT / "avatar.jpg"
    img = None
    if local.exists():
        img = Image.open(local).convert("RGB")
    else:
        try:
            req = urllib.request.Request(f"https://avatars.githubusercontent.com/{USER}?s=360", headers={"User-Agent": "profile-cards"})
            img = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=15).read())).convert("RGB")
        except Exception:
            img = Image.new("RGB", (360, 360), "#2A2D32")
    img = img.resize((360, 360))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), img


def derive(data: dict) -> dict:
    """streaks, totals, rank, ordered day list"""
    days = [d for w in data["weeks"] for d in w["contributionDays"]]
    data["days"] = days
    counts = [d["contributionCount"] for d in days]
    data["total_year"] = sum(counts)
    data["lv"] = levels_for(counts)
    # streaks
    longest, cur, start, best = 0, 0, None, (None, None)
    run_start = None
    for d in days:
        if d["contributionCount"] > 0:
            if cur == 0:
                run_start = d["date"]
            cur += 1
            if cur > longest:
                longest, best = cur, (run_start, d["date"])
        else:
            cur = 0
    cur_streak, cs_end = 0, None
    i = len(days) - 1
    if i >= 0 and days[i]["contributionCount"] == 0:
        i -= 1                                   # today may still be empty
    j = i
    while j >= 0 and days[j]["contributionCount"] > 0:
        cur_streak += 1
        j -= 1
    data["streak_cur"] = cur_streak
    data["streak_cur_range"] = (days[j + 1]["date"], days[i]["date"]) if cur_streak else (None, None)
    data["streak_best"] = longest
    data["streak_best_range"] = best
    # rank (simplified github-readme-stats curve)
    ecdf = lambda x: 1 - 2 ** (-x)
    lcdf = lambda x: x / (1 + x)
    score = (2 * ecdf(data["commits"] / 250) + 3 * ecdf(data["prs"] / 50) + ecdf(data["issues"] / 25)
             + ecdf(data["reviews"] / 2) + 4 * lcdf(data["stars"] / 50) + lcdf(data["followers"] / 10)) / 12
    pct = (1 - score) * 100
    for lim, nm in ((1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+")):
        if pct < lim:
            data["rank"] = nm
            break
    else:
        data["rank"] = "B"
    data["rank_pct"] = pct
    data["years"] = max(1, round((data["today"] - data["created"]).days / 365.25))
    return data


def fmt_date(s: str | None, year=True) -> str:
    if not s:
        return "-"
    d = dt.date.fromisoformat(s)
    return d.strftime("%b ") + str(d.day) + (f", {d.year}" if year else "")


def fmt_num(n: float) -> str:
    n = int(n)
    return f"{n / 1000:.1f}k" if n >= 10000 else f"{n:,}"


# ───────────────────────────────────────────────────────────────────────────────
#  shared bits: glossy cream ball (header orbit + tech rings), small icons
# ───────────────────────────────────────────────────────────────────────────────
def ball_defs(c: Card):
    c.d('<radialGradient id="ballG" cx="38%" cy="32%" r="78%"><stop offset="0" stop-color="#FFFFFF"/>'
        '<stop offset=".55" stop-color="#E6DFD2"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>'
        '<radialGradient id="ballRim" cx="50%" cy="50%" r="50%"><stop offset=".7" stop-color="#000" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#3A2F1F" stop-opacity=".45"/></radialGradient>'
        '<radialGradient id="ballSpec" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#fff" stop-opacity=".95"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="ballSh" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#000" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')


def ball(c: Card, slug: str, r: float, with_shadow=True) -> str:
    """centred at 0,0"""
    col = brand_color(slug)
    s = (f'<ellipse cx="0" cy="{f(r * 1.12)}" rx="{f(r * .95)}" ry="{f(r * .3)}" fill="url(#ballSh)"/>'
         if with_shadow else "")
    s += (f'<circle r="{f(r)}" fill="url(#ballG)"/><circle r="{f(r)}" fill="url(#ballRim)"/>'
          f'<circle r="{f(r - .6)}" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="1"/>')
    size = r * 1.12
    s += f'<g transform="translate(0 {f(r * .02)})">{c.logo(slug, 0, 0, size, col)}</g>'
    s += (f'<ellipse cx="{f(-r * .34)}" cy="{f(-r * .5)}" rx="{f(r * .42)}" ry="{f(r * .24)}" fill="url(#ballSpec)" '
          f'transform="rotate(-28 {f(-r * .34)} {f(-r * .5)})"/>')
    return s


def ic_pin(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M9 1.5c-3.3 0-5.5 2.5-5.5 5.4 0 3.8 5.5 9.6 5.5 9.6s5.500-5.800 5.500-9.600C14.500 4 12.300 1.500 9 1.500z"/>'
            '<circle cx="9" cy="6.9" r="2"/></g>')


def ic_cap(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M1 6.500 9 2.500l8 4-8 4z"/><path d="M4.500 8.500v4c0 1.200 2 2.500 4.500 2.500s4.500-1.300 4.500-2.500v-4"/>'
            '<path d="M17 6.500v5"/></g>')


def ic_book(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M9 4C7.500 2.800 5 2.500 1.500 2.500v11c3.500 0 6 .3 7.500 1.500 1.500-1.200 4-1.500 7.500-1.500v-11C13 2.500 10.500 2.800 9 4z"/>'
            '<path d="M9 4v11"/></g>')


def ic_user(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.8" stroke-linecap="round">'
            '<circle cx="9" cy="5.500" r="3"/><path d="M2.500 15.500c.8-3.200 3.300-4.800 6.500-4.800s5.700 1.600 6.500 4.800"/></g>')


def ic_star(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.7" stroke-linejoin="round">'
            '<path d="M9 1.800l2.200 4.700 5.100.6-3.800 3.500 1 5.100L9 13.200 4.500 15.700l1-5.100L1.700 7.100l5.100-.6z"/></g>')


def ic_repo(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M3 2.500h10.500a1.500 1.500 0 0 1 1.500 1.500v10H4.500A1.500 1.500 0 0 1 3 12.500z"/><path d="M3 12.500A1.500 1.500 0 0 1 4.500 11H15"/>'
            '<path d="M6.500 5.500h5"/></g>')


def ic_commit(x, y, col):
    return (f'<g transform="translate({f(x)} {f(y)})" fill="none" stroke="{col}" stroke-width="1.7" stroke-linecap="round">'
            '<circle cx="9" cy="9" r="3.200"/><path d="M1 9h4.800M12.200 9H17"/></g>')


# ───────────────────────────────────────────────────────────────────────────────
#  (1) HEADER
# ───────────────────────────────────────────────────────────────────────────────
def card_header(data, av_uri, av_img):
    H = 560
    c = Card("01-header", W, H, f"{data['name']} · GitHub profile header", sample=data["sample"])
    ball_defs(c)
    cx, cy, R = 270, 282, 118
    # defs
    c.d(f'<clipPath id="avClip"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>')
    c.d('<linearGradient id="ringG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF8A3D"/>'
        '<stop offset=".35" stop-color="#FFD45C"/><stop offset=".7" stop-color="#8FD694"/><stop offset="1" stop-color="#FF8A3D"/></linearGradient>')
    c.d('<radialGradient id="glow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#FF8A3D" stop-opacity=".16"/>'
        '<stop offset="1" stop-color="#FF8A3D" stop-opacity="0"/></radialGradient>')
    c.d('<linearGradient id="scanG" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.d('<linearGradient id="hdrWash" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF8A3D" stop-opacity=".07"/>'
        '<stop offset="1" stop-color="#8FD694" stop-opacity=".04"/></linearGradient>')
    c.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="url(#hdrWash)"/>')
    c.add(f'<circle cx="{cx}" cy="{cy}" r="250" fill="url(#glow)"/>')

    # faint dot grid on the right
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="1.1"/>' for x in range(600, 1260, 28) for y in range(26, 540, 28))
    c.add(f'<g fill="#fff" opacity=".045">{dots}</g>')

    # --- halo of 52 radial bars (weekly contributions)
    wk = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in data["weeks"]][-52:]
    wk = [0] * (52 - len(wk)) + wk
    mx = max(wk) or 1
    lv = levels_for(wk)
    r0 = 140
    bars = []
    for i, v in enumerate(wk):
        a = -90 + i * 360 / 52
        ln = 8 + 44 * (v / mx) ** 0.65
        col = HEAT[max(1, lv(v))] if v else HEAT[0]
        bars.append(f'<g transform="rotate({f(a)} {cx} {cy})"><rect class="hb" x="{cx + r0}" y="{cy - 2.7}" width="{f(ln)}" height="5.4" '
                    f'rx="2.7" fill="{col}" style="animation-delay:{f(i * .035)}s"/></g>')
    c.add("".join(bars))
    c.anim("@keyframes hbIn{0%{transform:scaleX(0)}10%{transform:scaleX(1.12)}15%,86%{transform:scaleX(1)}94%,100%{transform:scaleX(0)}}"
           ".hb{transform-origin:0 50%;animation:hbIn 14s ease-in-out infinite both}")

    # --- orbit
    orb = CONFIG["orbit"]
    OR = 218
    c.add(f'<circle class="odash" cx="{cx}" cy="{cy}" r="{OR}" fill="none" stroke="#3A3E45" stroke-width="1.4" stroke-dasharray="3 9"/>')
    items = []
    for i, slug in enumerate(orb):
        a = i * 2 * math.pi / len(orb) - math.pi / 2
        x, y = cx + OR * math.cos(a), cy + OR * math.sin(a)
        items.append(f'<g transform="translate({f(x)} {f(y)})"><g class="ounspin">{ball(c, slug, 17)}</g></g>')
    c.add(f'<g class="orbit">{"".join(items)}</g>')
    c.anim("@keyframes spin{to{transform:rotate(360deg)}}@keyframes unspin{to{transform:rotate(-360deg)}}"
           ".orbit{transform-origin:%dpx %dpx;transform-box:view-box;animation:spin 60s linear infinite}"
           ".ounspin{transform-origin:0 0;transform-box:view-box;animation:unspin 60s linear infinite}"
           ".odash{transform-origin:%dpx %dpx;transform-box:view-box;animation:spin 120s linear infinite reverse}" % (cx, cy, cx, cy))

    # --- spinning gradient ring + avatar
    c.add(f'<circle class="ring" cx="{cx}" cy="{cy}" r="{R + 11}" fill="none" stroke="url(#ringG)" stroke-width="6"/>')
    c.anim("@keyframes spin2{to{transform:rotate(360deg)}}.ring{transform-origin:center;animation:spin2 7s linear infinite}")
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{R + 2}" fill="#1C1E22"/>')
    # tiles
    cols = 24
    cell = 2 * R / cols
    px = av_img.size[0] / cols
    rnd = random.Random(42)
    tiles = []
    if not STATIC:
        for gy in range(cols):
            for gx in range(cols):
                mx_, my_ = cx - R + (gx + .5) * cell, cy - R + (gy + .5) * cell
                if math.hypot(mx_ - cx, my_ - cy) > R + cell * .35:
                    continue
                box = (int(gx * px), int(gy * px), int((gx + 1) * px), int((gy + 1) * px))
                avg = av_img.crop(box).resize((1, 1)).getpixel((0, 0))
                ang = math.atan2(my_ - cy, mx_ - cx) + rnd.uniform(-.7, .7)
                dist = rnd.uniform(220, 460)
                dx, dy, rot = dist * math.cos(ang), dist * math.sin(ang), rnd.uniform(-420, 420)
                delay = rnd.uniform(0, 1.9)
                tiles.append(f'<rect class="tl" x="{f(mx_ - cell / 2 - .25)}" y="{f(my_ - cell / 2 - .25)}" width="{f(cell + .5)}" height="{f(cell + .5)}" '
                             f'fill="{rgb2hex(avg)}" style="--dx:{dx:.0f}px;--dy:{dy:.0f}px;--r:{rot:.0f}deg;animation-delay:{delay:.2f}s"/>')
        c.add(f'<g>{"".join(tiles)}</g>')
        c.anim("@keyframes tileIn{0%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.25);opacity:0}"
               "22%{transform:none;opacity:1}86%{transform:none;opacity:1}96%,100%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.25);opacity:0}}"
               ".tl{transform-origin:center;animation:tileIn 14s cubic-bezier(.22,.75,.25,1) infinite both}")
    c.add(f'<g clip-path="url(#avClip)"><image class="ph" href="{av_uri}" x="{cx - R}" y="{cy - R}" width="{2 * R}" height="{2 * R}" preserveAspectRatio="xMidYMid slice"/>'
          f'<rect class="scan" x="{cx - R - 70}" y="{cy - R}" width="70" height="{2 * R}" fill="url(#scanG)" opacity="0"/></g>')
    c.anim("@keyframes phIn{0%,30%{opacity:0}40%,82%{opacity:1}89%,100%{opacity:0}}.ph{animation:phIn 14s ease-in-out infinite both}"
           "@keyframes scan{0%,41%{transform:translateX(0);opacity:0}43%{opacity:1}57%{transform:translateX(SWPpx);opacity:1}58%,100%{transform:translateX(SWPpx);opacity:0}}"
           ".scan{animation:scan 14s ease-in-out infinite both}".replace("SWP", str(2 * R + 80)))

    # --- status bubble
    label = CONFIG["status"]
    pw = tw(label, 12, "FM", 400) + 44
    px0, py0 = cx - pw / 2 + 4, cy + R + 44
    c.add(f'<g class="float"><rect x="{f(px0)}" y="{py0}" width="{f(pw)}" height="30" rx="15" fill="#1C1E22" stroke="#3A3E45"/>'
          f'<circle class="pulse" cx="{f(px0 + 17)}" cy="{py0 + 15}" r="4.5" fill="{SAGE}"/>')
    c.t(px0 + 30, py0 + 19.5, label, 12, "FM", 400, TEXT)
    c.add("</g>")
    c.anim("@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}.float{animation:float 4.5s ease-in-out infinite}"
           "@keyframes pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.45;transform:scale(1.5)}}.pulse{animation:pulse 2s ease-in-out infinite}")

    # --- right column
    X = 575
    wd = c.t(X, 78, "~/github", 17, "FM", 400, SAGE)
    wd += c.t(X + wd, 78, " $", 17, "FM", 400, TANG)
    c.t(X + wd, 78, " whoami", 17, "FM", 400, MUTED)
    c.t(X - 3, 168, data["name"], 70, "BG", 800, TEXT)
    c.add(f'<rect class="uline" x="{X}" y="182" width="86" height="5" rx="2.5" fill="{TANG}"/>'
          f'<rect x="{X + 94}" y="182" width="30" height="5" rx="2.5" fill="{BUTTER}"/><rect x="{X + 132}" y="182" width="14" height="5" rx="2.5" fill="{SAGE}"/>')

    # typewriter roles
    roles = CONFIG["roles"]
    N = len(roles)
    SLOT = 3.8
    T = SLOT * N
    FS = 27
    ty = 246
    kf = []
    for i, role in enumerate(roles):
        wpx = tw(role, FS, "FM", 400)
        n = len(role)
        s = i / N * 100
        step = 100 / N
        a, b, e1, e2 = s, s + step * .34, s + step * .80, s + step * .93
        hide = "opacity:0" if True else ""
        c.d(f'<clipPath id="tc{i}"><rect class="tcr tcr{i}" x="{X}" y="{ty - 28}" width="{f(wpx + 4)}" height="40"/></clipPath>')
        vis = "" if i == 0 else ' style="opacity:0"'
        c.add(f'<g class="role role{i}"{vis}>'
              f'<g clip-path="url(#tc{i})">{c.txt_el(X, ty, role, FS, "FM", 400, TEXT)}</g>'
              f'<g class="tcur tcur{i}" transform="translate({f(wpx)} 0)"><rect x="{X}" y="{ty - 25}" width="15" height="32" fill="{TANG}" class="blink"/></g></g>')
        pre = f"0%,{f(a - .01)}%{{opacity:0}}" if a > .02 else ""
        kf.append(f"@keyframes rl{i}{{{pre}{f(a)}%,{f(e2 + .6)}%{{opacity:1}}{f(s + step)}%,100%{{opacity:0}}}}"
                  f".role{i}{{animation:rl{i} {T}s linear infinite both}}")
        kf.append(f"@keyframes tr{i}{{0%,{f(a)}%{{transform:scaleX(0)}}{f(b)}%,{f(e1)}%{{transform:scaleX(1)}}{f(e2)}%,100%{{transform:scaleX(0)}}}}"
                  f".tcr{i}{{transform-origin:0 50%;animation:tr{i} {T}s steps({n}) infinite both}}")
        kf.append(f"@keyframes tc{i}{{0%,{f(a)}%{{transform:translateX(0)}}{f(b)}%,{f(e1)}%{{transform:translateX({f(wpx)}px)}}{f(e2)}%,100%{{transform:translateX(0)}}}}"
                  f".tcur{i}{{animation:tc{i} {T}s steps({n}) infinite both}}")
    # static / reduced-motion: show the first role with cursor at its end
    c.anim("".join(kf) + "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.25}}.blink{animation:blink 1s steps(1) infinite}"
           ".tcur{transform-box:view-box}")

    # info lines
    info = [(ic_pin, TANG, "", data_loc()), (ic_cap, BUTTER, "", CONFIG["college"]), (ic_book, SAGE, "Learning ", CONFIG["learning"])]
    for i, (icon, col, pre, val) in enumerate(info):
        y = 306 + i * 40
        c.add(f'<g class="rise" style="animation-delay:{f(.3 + i * .15)}s">{icon(X, y - 15, col)}')
        w0 = c.t(X + 32, y, pre, 18, "BG", 500, MUTED) if pre else 0
        c.t(X + 32 + w0, y, val, 18, "BG", 700, TEXT)
        c.add("</g>")
    c.anim("@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}.rise{animation:rise .8s cubic-bezier(.2,.8,.2,1) both}")

    # stats
    stats = [(ic_user, TANG, data["followers"], "followers"), (ic_star, BUTTER, data["stars"], "stars"),
             (ic_repo, SAGE, data["repos"], "repos"), (ic_commit, BLUSH, data["total_year"], "contributions / yr")]
    bw, gap, y0 = 160, 15, 440
    for i, (icon, col, val, lab) in enumerate(stats):
        x = X + i * (bw + gap)
        c.add(f'<g class="rise" style="animation-delay:{f(.7 + i * .12)}s"><rect x="{x}" y="{y0}" width="{bw}" height="84" rx="14" fill="{PANEL}" stroke="{BORDER}"/>'
              f'<rect x="{x}" y="{y0 + 14}" width="3.5" height="56" rx="1.7" fill="{col}"/>')
        c.add(icon(x + 20, y0 + 14, col))
        c.t(x + 20, y0 + 58, fmt_num(val), 32, "BG", 800, TEXT)
        c.t(x + 20, y0 + 76, lab, 11, "FM", 400, MUTED)
        c.add("</g>")
    c.save()


def data_loc():
    return CONFIG["location"]


def rrect(x, y, w, h, tl, tr, br, bl) -> str:
    return (f"M{f(x + tl)} {f(y)}H{f(x + w - tr)}Q{f(x + w)} {f(y)} {f(x + w)} {f(y + tr)}V{f(y + h - br)}"
            f"Q{f(x + w)} {f(y + h)} {f(x + w - br)} {f(y + h)}H{f(x + bl)}Q{f(x)} {f(y + h)} {f(x)} {f(y + h - bl)}"
            f"V{f(y + tl)}Q{f(x)} {f(y)} {f(x + tl)} {f(y)}Z")


# ───────────────────────────────────────────────────────────────────────────────
#  (2) ABOUT as a chat app
# ───────────────────────────────────────────────────────────────────────────────
def card_about(data, av_uri):
    chat = CONFIG["chat"]
    FS, LH, PADX, PADY, GAP = 17, 24, 20, 13, 15
    top = 112
    lay, y = [], top
    for i, (q, a) in enumerate(chat):
        for who, text in (("q", q), ("a", a)):
            maxw = 470 if who == "q" else 700
            wgt = 500 if who == "q" else 700
            lines = wrap(text, FS, maxw - 2 * PADX - 6, "BG", wgt)
            wid = max(tw(l, FS, "BG", wgt) for l in lines) + 2 * PADX + 4
            h = len(lines) * LH + 2 * PADY - 2
            lay.append((who, lines, wid, h, y))
            y += h + GAP
    H = int(y + 78)
    c = Card("02-about", W, H, "About me, as a chat", sample=False)
    c.d('<clipPath id="mini"><circle cx="58" cy="48" r="23"/></clipPath>')
    c.add(f'<path d="M0 18Q0 0 18 0H{W - 18}Q{W} 0 {W} 18V92H0Z" fill="#14161A"/><rect y="92" width="{W}" height="1" fill="{BORDER}"/>')
    c.add(f'<circle cx="58" cy="48" r="26" fill="none" stroke="{TANG}" stroke-width="2"/>'
          f'<image href="{av_uri}" x="35" y="25" width="46" height="46" clip-path="url(#mini)" preserveAspectRatio="xMidYMid slice"/>'
          f'<circle class="pulse" cx="77" cy="67" r="7" fill="#14161A"/><circle cx="77" cy="67" r="5" fill="{SAGE}"/>')
    c.anim("@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}.pulse{animation:pulse 2.2s ease-in-out infinite}")
    c.t(100, 44, data["name"], 21, "BG", 800, TEXT)
    c.t(100, 66, "online · usually replies in a commit", 12.5, "FM", 400, SAGE)
    c.t(W - 34, 54, "~/about.md", 13, "FM", 400, MUTED, "end")
    for i, col in enumerate((BLUSH, BUTTER, SAGE)):
        c.add(f'<circle cx="{W - 236 + i * 18}" cy="49" r="4.5" fill="{col}" opacity=".85"/>')

    L = 22.0
    kf = []
    n_b = len(lay)
    for i, (who, lines, wid, h, y0) in enumerate(lay):
        t0 = 1.3 + i * 2.5
        x = 34 if who == "q" else W - 34 - wid
        fill, stroke, tcol = ("#1E2024", "#2E3238", TEXT) if who == "q" else (TANG, TANG, DARK)
        path = rrect(x, y0, wid, h, 18, 18, 18 if who == "q" else 5, 5 if who == "q" else 18)
        tx = "".join(c.txt_el(x + PADX, y0 + PADY + 16 + k * LH, ln, FS, "BG", 500 if who == "q" else 700, tcol)
                     for k, ln in enumerate(lines))
        origin = "0 100%" if who == "q" else "100% 100%"
        c.add(f'<g class="bb bb{i}" style="transform-origin:{origin}"><path d="{path}" fill="{fill}" stroke="{stroke}"/>{tx}</g>')
        p = lambda s: f(s / L * 100, 3)
        kf.append(f"@keyframes bb{i}{{0%,{p(t0 - .01)}%{{opacity:0;transform:translateY(12px) scale(.9)}}{p(t0 + .35)}%{{opacity:1;transform:none}}"
                  f"{p(20.6)}%{{opacity:1;transform:none}}{p(21.4)}%,100%{{opacity:0;transform:none}}}}.bb{i}{{animation:bb{i} {L}s cubic-bezier(.2,.9,.25,1.1) infinite both}}")
        if not STATIC:
            # typing indicator sits where this bubble will appear
            dx = x if who == "q" else W - 34 - 66
            col = "#1E2024" if who == "q" else TANG
            dcol = MUTED if who == "q" else DARK
            dots = "".join(f'<circle class="dt" cx="{dx + 21 + k * 12}" cy="{y0 + 20}" r="3.6" fill="{dcol}" style="animation-delay:{k * .16}s"/>' for k in range(3))
            c.add(f'<g class="ty ty{i}" style="opacity:0"><path d="{rrect(dx, y0, 66, 40, 18, 18, 18 if who == "q" else 5, 5 if who == "q" else 18)}" fill="{col}" '
                  f'stroke="{"#2E3238" if who == "q" else TANG}"/>{dots}</g>')
            kf.append(f"@keyframes ty{i}{{0%,{p(t0 - 1.05)}%{{opacity:0}}{p(t0 - 1.0)}%,{p(t0 - .08)}%{{opacity:1}}{p(t0)}%,100%{{opacity:0}}}}"
                      f".ty{i}{{animation:ty{i} {L}s linear infinite both}}")
    # input bar
    iy = H - 64
    c.add(f'<rect x="34" y="{iy}" width="{W - 68}" height="44" rx="22" fill="#14161A" stroke="{BORDER}"/>')
    c.t(62, iy + 27.5, "Message " + CONFIG["username"] + "…", 14, "FM", 400, MUTED)
    c.add(f'<circle cx="{W - 56}" cy="{iy + 22}" r="16" fill="{TANG}"/><path d="M{W - 62} {iy + 22}h12M{W - 55} {iy + 15.5}l6.500 6.500-6.500 6.500" '
          f'fill="none" stroke="{DARK}" stroke-width="2.400" stroke-linecap="round" stroke-linejoin="round"/>')
    c.anim("".join(kf) + "@keyframes bnc{0%,60%,100%{transform:translateY(0);opacity:.5}30%{transform:translateY(-5px);opacity:1}}"
           ".dt{animation:bnc 1s ease-in-out infinite}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (3) TECH STACK  -  36 glossy balls on 3 tilted rings (SMIL)
# ───────────────────────────────────────────────────────────────────────────────
def card_tech(data):
    H = 545
    c = Card("03-tech-stack", W, H, "Tech stack: 36 tools on three rotating rings")
    ball_defs(c)
    c.heading("Tech Stack", "~/toolbox  ·  36 tools  ·  three rings, always spinning")
    cxs, cy, RX, RY = (222, 640, 1058), 305, 178, 80
    tilts = (-9, 9, -9)
    P, NS = 28.0, 40            # seconds per revolution, samples per revolution
    slugs_all = [s for _, _, ss in CONFIG["rings"] for s in ss]
    for s in dict.fromkeys(slugs_all):
        c.d(f'<g id="b_{s}">{ball(c, s, 25)}</g>')

    def pos(ri, th, kx=1.0, ky=1.0):
        px, py = RX * kx * math.cos(th), RY * ky * math.sin(th)
        a = math.radians(tilts[ri])
        return cxs[ri] + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a), math.sin(th)

    back, front, still = [], [], []
    for ri, (title, col, slugs) in enumerate(CONFIG["rings"]):
        cx = cxs[ri]
        tl = tilts[ri]
        d = 1 if ri % 2 == 0 else -1
        c.d(f'<clipPath id="cb{ri}"><rect x="-400" y="-400" width="800" height="400" transform="translate({cx} {cy}) rotate({tl})"/></clipPath>'
            f'<clipPath id="cf{ri}"><rect x="-400" y="0" width="800" height="400" transform="translate({cx} {cy}) rotate({tl})"/></clipPath>')
        # title + ring art
        c.t(cx, 166, "// " + title, 13, "FM", 400, col, "middle")
        ringp = lambda kx, ky, dy=0: "M" + "L".join(
            f"{pos(ri, 2 * math.pi * j / 72, kx, ky)[0]:.1f} {pos(ri, 2 * math.pi * j / 72, kx, ky)[1] + dy:.1f}" for j in range(72)) + "Z"
        c.add(f'<path d="{ringp(1.07, 1.45, 8)}" fill="{col}" opacity=".055"/>'
              f'<path d="{ringp(1, 1)}" fill="none" stroke="#31353B" stroke-width="1.6" stroke-dasharray="2 7"/>')
        c.add(f'<text x="{cx}" y="{cy + 26}" text-anchor="middle" class="b8" font-size="92" fill="{col}" opacity=".06">0{ri + 1}</text>')
        c._reg(f"0{ri + 1}", "BG", 800)
        # tool names under the ring
        names = ", ".join(ICONS[s]["name"] for s in slugs)
        for k, ln in enumerate(wrap(names, 11.5, 390, "FM", 400)):
            c.t(cx, 452 + k * 17, ln, 11.5, "FM", 400, MUTED, "middle")
        n = len(slugs)
        for k, slug in enumerate(slugs):
            th0 = 2 * math.pi * k / n
            tr, sc, op = [], [], []
            for j in range(NS + 1):
                th = th0 + d * 2 * math.pi * j / NS
                x, y, z = pos(ri, th)
                tr.append(f"{x:.1f} {y:.1f}")
                sc.append(f"{.66 + .5 * (z + 1) / 2:.3f}")
                op.append(f"{.42 + .58 * (z + 1) / 2:.2f}")
            kt = ";".join(f"{j / NS:.4f}" for j in range(NS + 1))
            x0, y0, z0 = pos(ri, th0)
            s0 = .66 + .5 * (z0 + 1) / 2
            still.append((z0, f'<use href="#b_{slug}" transform="translate({x0:.1f} {y0:.1f}) scale({s0:.3f})" opacity="{.42 + .58 * (z0 + 1) / 2:.2f}"/>'))
            if STATIC:
                continue
            anim = (f'<animateTransform attributeName="transform" type="translate" values="{";".join(tr)}" keyTimes="{kt}" dur="{P}s" repeatCount="indefinite"/>'
                    f'<animateTransform attributeName="transform" type="scale" additive="sum" values="{";".join(sc)}" keyTimes="{kt}" dur="{P}s" repeatCount="indefinite"/>'
                    f'<animate attributeName="opacity" values="{";".join(op)}" keyTimes="{kt}" dur="{P}s" repeatCount="indefinite"/>')
            item = f'<g>{anim}<use href="#b_{slug}"/></g>'
            back.append(f'<g clip-path="url(#cb{ri})">{item}</g>')
            front.append(f'<g clip-path="url(#cf{ri})">{item}</g>')
    if not STATIC:
        c.add(f'<g class="motion">{"".join(back)}')
        # bright front arcs between back and front item layers
        for ri, (_, col, _) in enumerate(CONFIG["rings"]):
            arc = "M" + "L".join(f"{pos(ri, math.pi * j / 48)[0]:.1f} {pos(ri, math.pi * j / 48)[1]:.1f}" for j in range(49))
            c.add(f'<path d="{arc}" fill="none" stroke="{col}" stroke-opacity=".6" stroke-width="2" stroke-linecap="round"/>')
        c.add(f'{"".join(front)}</g>')
    c.add(f'<g class="still">{"".join(u for _, u in sorted(still, key=lambda t: t[0]))}</g>')
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (4a) GitHub Stats: isometric 3D bars + gold rank coin
# ───────────────────────────────────────────────────────────────────────────────
C30, S30 = math.cos(math.radians(30)), 0.5


def iso(ox, oy, x, y, z):
    return ox + (x - y) * C30, oy + (x + y) * S30 - z


def poly(pts, fill, extra=""):
    return f'<polygon points="{" ".join(f"{f(a, 1)},{f(b, 1)}" for a, b in pts)}" fill="{fill}" {extra}/>'


def card_stats(data):
    H = 520
    c = Card("04a-github-stats", HALF, H, "GitHub stats", sample=data["sample"])
    c.heading("GitHub Stats", f"@{USER} · {data['years']}y on GitHub")
    items = [("commits", data["commits"], TANG), ("PRs", data["prs"], BUTTER), ("issues", data["issues"], SAGE),
             ("reviews", data["reviews"], BLUSH), ("stars", data["stars"], TANG), ("follows", data["followers"], BUTTER)]
    vmax = max(10, max(v for _, v, _ in items))
    ox, oy = 86, 296
    bw, dp, step = 28, 28, 48
    # floor plate + grid
    X1 = step * (len(items) - 1) + bw + 18
    corners = [iso(ox, oy, -18, -18, 0), iso(ox, oy, X1, -18, 0), iso(ox, oy, X1, dp + 18, 0), iso(ox, oy, -18, dp + 18, 0)]
    c.add(poly(corners, "#14161A", f'stroke="{BORDER}" stroke-width="1.2"'))
    grid = []
    for gx in range(0, int(X1) + 1, 30):
        a, b = iso(ox, oy, gx, -18, 0), iso(ox, oy, gx, dp + 18, 0)
        grid.append(f'<line x1="{f(a[0], 1)}" y1="{f(a[1], 1)}" x2="{f(b[0], 1)}" y2="{f(b[1], 1)}"/>')
    for gy in (-18, 5, 28, 46):
        a, b = iso(ox, oy, -18, gy, 0), iso(ox, oy, X1, gy, 0)
        grid.append(f'<line x1="{f(a[0], 1)}" y1="{f(a[1], 1)}" x2="{f(b[0], 1)}" y2="{f(b[1], 1)}"/>')
    c.add(f'<g stroke="#2B2F35" stroke-width=".8">{"".join(grid)}</g>')
    kf = []
    for i, (lab, val, col) in enumerate(items):
        x0 = i * step
        h = 10 + 150 * math.log1p(val) / math.log1p(vmax) if val > 0 else 5
        top = [iso(ox, oy, x0, 0, h), iso(ox, oy, x0 + bw, 0, h), iso(ox, oy, x0 + bw, dp, h), iso(ox, oy, x0, dp, h)]
        right = [iso(ox, oy, x0 + bw, 0, 0), iso(ox, oy, x0 + bw, dp, 0), iso(ox, oy, x0 + bw, dp, h), iso(ox, oy, x0 + bw, 0, h)]
        left = [iso(ox, oy, x0, dp, 0), iso(ox, oy, x0 + bw, dp, 0), iso(ox, oy, x0 + bw, dp, h), iso(ox, oy, x0, dp, h)]
        sx, sy = iso(ox, oy, x0 + bw / 2, dp / 2, h)
        lx, ly = iso(ox, oy, x0 + bw / 2, dp, 0)
        dl = f(i * .13)
        c.add(f'<g class="ib" style="animation-delay:{dl}s">{poly(left, shade(col, .66))}{poly(right, shade(col, .84))}{poly(top, shade(col, 1.16))}'
              f'<path d="M{f(left[3][0], 1)} {f(left[3][1], 1)}L{f(left[2][0], 1)} {f(left[2][1], 1)}" stroke="#fff" stroke-opacity=".35" stroke-width="1"/></g>')
        c.add(f'<g class="ipop" style="animation-delay:{f(i * .13)}s">'
              + c.txt_el(sx, sy - 24, fmt_num(val), 15, "BG", 800, TEXT, "middle") + "</g>")
        c.t(lx, ly + 20, lab, 10.5, "FM", 400, MUTED, "middle")
    c.anim("@keyframes ibU{0%{transform:scaleY(0)}9%{transform:scaleY(1.07)}13%,86%{transform:scaleY(1)}95%,100%{transform:scaleY(0)}}"
           ".ib{transform-origin:50% 100%;animation:ibU 12s cubic-bezier(.2,.8,.2,1) infinite both}"
           "@keyframes ipP{0%,8%{transform:translateY(16px) scale(.3);opacity:0}15%{transform:translateY(-4px) scale(1.18);opacity:1}19%,86%{transform:none;opacity:1}"
           "94%,100%{transform:translateY(16px) scale(.3);opacity:0}}.ipop{transform-origin:50% 50%;animation:ipP 12s ease-out infinite both}")

    # --- gold rank coin
    ccx, ccy, R, th = 500, 150, 46, 9
    c.d('<radialGradient id="goldF" cx="35%" cy="30%" r="80%"><stop offset="0" stop-color="#FFF1B8"/><stop offset=".45" stop-color="#FFD45C"/>'
        '<stop offset="1" stop-color="#B8801E"/></radialGradient>'
        '<linearGradient id="goldR" x1="0" x2="1"><stop offset="0" stop-color="#8A5E12"/><stop offset=".35" stop-color="#F2C24E"/>'
        '<stop offset=".6" stop-color="#FFE9A0"/><stop offset="1" stop-color="#8A5E12"/></linearGradient>')
    c.add(f'<ellipse cx="{ccx}" cy="{ccy + R + 22}" rx="{R + 8}" ry="9" fill="#000" opacity=".4"/>')
    rank = data["rank"]
    coin = (f'<rect x="{ccx - R}" y="{ccy}" width="{2 * R}" height="{th}" fill="url(#goldR)"/>'
            f'<circle cx="{ccx}" cy="{ccy + th}" r="{R}" fill="#8A5E12"/>'
            f'<circle cx="{ccx}" cy="{ccy}" r="{R}" fill="url(#goldF)" stroke="#8A5E12" stroke-width="1.5"/>'
            f'<circle cx="{ccx}" cy="{ccy}" r="{R - 7}" fill="none" stroke="#9B6C16" stroke-width="1.6" stroke-dasharray="2 3"/>')
    front = (c.txt_el(ccx + 1.5, ccy + 15.5, rank, 40, "BG", 800, "#FFF2C4", "middle")
             + c.txt_el(ccx, ccy + 14, rank, 40, "BG", 800, "#6B4608", "middle")
             + c.txt_el(ccx, ccy - 20, "RANK", 9, "FM", 400, "#6B4608", "middle"))
    back = (c.txt_el(ccx, ccy + 4, f"top {max(1, round(data['rank_pct']))}%", 17, "BG", 800, "#6B4608", "middle")
            + c.txt_el(ccx, ccy + 20, "of devs", 9.5, "FM", 400, "#6B4608", "middle")
            + c.txt_el(ccx, ccy - 20, "GITHUB", 9, "FM", 400, "#6B4608", "middle"))
    c.add(f'<g class="coin">{coin}<g class="cf">{front}</g><g class="cb" opacity="0">{back}</g></g>')
    for k, (dx, dy, dl) in enumerate(((-62, -34, 0), (60, -42, .7), (68, 20, 1.4), (-58, 26, 2.1))):
        sx_, sy_ = ccx + dx, ccy + dy
        c.add(f'<path class="tw" d="M{sx_} {sy_ - 7}Q{sx_} {sy_} {sx_ + 7} {sy_}Q{sx_} {sy_} {sx_} {sy_ + 7}Q{sx_} {sy_} {sx_ - 7} {sy_}Q{sx_} {sy_} {sx_} {sy_ - 7}Z" '
              f'fill="{BUTTER}" style="animation-delay:{dl}s"/>')
    c.t(ccx, ccy + R + 52, f"rank {rank}", 11, "FM", 400, MUTED, "middle")
    c.anim("@keyframes flip{0%{transform:scaleX(.02)}6%,44%{transform:scaleX(1)}50%{transform:scaleX(.02)}56%,94%{transform:scaleX(1)}100%{transform:scaleX(.02)}}"
           ".coin{transform-origin:50% 50%;animation:flip 12s ease-in-out infinite}"
           "@keyframes cf{0%,49.9%{opacity:1}50%,100%{opacity:0}}@keyframes cb{0%,49.9%{opacity:0}50%,100%{opacity:1}}"
           ".cf{animation:cf 12s steps(1) infinite}.cb{opacity:0;animation:cb 12s steps(1) infinite}"
           "@keyframes tw{0%,100%{transform:scale(.2);opacity:0}50%{transform:scale(1);opacity:.95}}.tw{transform-origin:50% 50%;animation:tw 3s ease-in-out infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (4b) Most Used Languages: tilted 3D donut
# ───────────────────────────────────────────────────────────────────────────────
LANG_COL = [TANG, BUTTER, SAGE, BLUSH, "#D9A27A", "#B9D6A8"]


def card_langs(data):
    H = 520
    c = Card("04b-languages", HALF, H, "Most used languages", sample=data["sample"])
    c.heading("Most Used Languages", "by bytes across my repositories")
    langs = data["langs"][:6]
    tot = sum(p for _, p, _ in langs) or 1
    langs = [(n, p * 100 / tot, col) for (n, p, col) in langs]
    cx, cy, RX, RY, IX, IY, DEP = 315, 218, 150, 76, 80, 40, 26
    c.add(f'<ellipse cx="{cx}" cy="{cy + DEP + 14}" rx="{RX + 18}" ry="{RY + 12}" fill="#000" opacity=".35"/>')
    a = -math.pi / 2
    kf = []
    for i, (name, pct, _) in enumerate(langs):
        col = LANG_COL[i]
        sweep = 2 * math.pi * pct / 100
        a0, a1 = a, a + sweep
        a = a1
        e = lambda r1, r2, t: (cx + r1 * math.cos(t), cy + r2 * math.sin(t))
        large = 1 if sweep > math.pi else 0
        o0, o1, i0, i1 = e(RX, RY, a0), e(RX, RY, a1), e(IX, IY, a0), e(IX, IY, a1)
        top = (f"M{f(o0[0], 1)} {f(o0[1], 1)}A{RX} {RY} 0 {large} 1 {f(o1[0], 1)} {f(o1[1], 1)}L{f(i1[0], 1)} {f(i1[1], 1)}"
               f"A{IX} {IY} 0 {large} 0 {f(i0[0], 1)} {f(i0[1], 1)}Z")
        parts = []

        def clip_range(lo, hi):
            """intersection of [a0,a1] with [lo,hi] (angles mod 2pi), returns list of ranges"""
            out = []
            for k in range(-2, 3):
                s, t_ = max(a0, lo + 2 * math.pi * k), min(a1, hi + 2 * math.pi * k)
                if t_ - s > 1e-4:
                    out.append((s, t_))
            return out
        # inner back wall (sin<0 => angles in (pi, 2pi))
        for s, t_ in clip_range(math.pi, 2 * math.pi):
            p0, p1 = e(IX, IY, s), e(IX, IY, t_)
            lg = 1 if t_ - s > math.pi else 0
            parts.append(f'<path d="M{f(p0[0], 1)} {f(p0[1], 1)}A{IX} {IY} 0 {lg} 1 {f(p1[0], 1)} {f(p1[1], 1)}V{f(p1[1] + DEP, 1)}'
                         f'A{IX} {IY} 0 {lg} 0 {f(p0[0], 1)} {f(p0[1] + DEP, 1)}Z" fill="{shade(col, .42)}"/>')
        # outer front wall (sin>0 => angles in (0, pi))
        for s, t_ in clip_range(0, math.pi):
            p0, p1 = e(RX, RY, s), e(RX, RY, t_)
            lg = 1 if t_ - s > math.pi else 0
            parts.append(f'<path d="M{f(p0[0], 1)} {f(p0[1], 1)}A{RX} {RY} 0 {lg} 1 {f(p1[0], 1)} {f(p1[1], 1)}V{f(p1[1] + DEP, 1)}'
                         f'A{RX} {RY} 0 {lg} 0 {f(p0[0], 1)} {f(p0[1] + DEP, 1)}Z" fill="{shade(col, .6)}"/>')
        parts.append(f'<path d="{top}" fill="{col}"/>')
        cls = "sl top" if i == 0 else "sl"
        c.add(f'<g class="{cls}" style="animation-delay:{f(.12 * i)}s" stroke="{BG}" stroke-width="1.4" stroke-linejoin="round">{"".join(parts)}</g>')
    c.anim("@keyframes drop{0%{transform:translateY(-100px);opacity:0}8%{transform:translateY(7px);opacity:1}11%,86%{transform:none;opacity:1}94%,100%{transform:translateY(-100px);opacity:0}}"
           "@keyframes lift{0%{transform:translateY(-100px);opacity:0}8%{transform:translateY(7px);opacity:1}11%,30%{transform:none;opacity:1}"
           "38%,62%{transform:translateY(-16px);opacity:1}70%,86%{transform:none;opacity:1}94%,100%{transform:translateY(-100px);opacity:0}}"
           ".sl{animation:drop 12s cubic-bezier(.3,.7,.3,1) infinite both}.sl.top{animation-name:lift}")
    n0, p0_, _ = langs[0]
    c.t(cx, cy + 2, n0, 21, "BG", 800, TEXT, "middle")
    c.t(cx, cy + 20, f"{p0_:.0f}% top language", 10, "FM", 400, MUTED, "middle")
    # legend
    for i, (name, pct, _) in enumerate(langs):
        col = LANG_COL[i]
        x = 34 + (i % 2) * 296
        y = 370 + (i // 2) * 42
        c.add(f'<rect x="{x}" y="{y - 14}" width="12" height="12" rx="3.500" fill="{col}"/>')
        c.t(x + 22, y - 3, name, 14.5, "BG", 700, TEXT)
        c.t(x + 262, y - 3, f"{pct:.1f}%", 12.5, "FM", 400, MUTED, "end")
        c.add(f'<rect x="{x}" y="{y + 6}" width="262" height="5" rx="2.500" fill="#1F2226"/>'
              f'<rect class="lbar" x="{x}" y="{y + 6}" width="{f(262 * pct / 100)}" height="5" rx="2.500" fill="{col}" style="animation-delay:{f(.5 + i * .1)}s"/>')
    c.anim("@keyframes lb{0%,6%{transform:scaleX(0)}16%,88%{transform:scaleX(1)}96%,100%{transform:scaleX(0)}}"
           ".lbar{transform-origin:0 50%;animation:lb 12s ease-out infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (5) STREAK
# ───────────────────────────────────────────────────────────────────────────────
def card_streak(data):
    H = 310
    c = Card("05-streak", W, H, "Contribution streaks", sample=data["sample"])
    c.heading("Streak", "contribution calendar · last 12 months")
    colx = (213, 640, 1067)
    for x in (426, 853):
        c.add(f'<line x1="{x}" y1="96" x2="{x}" y2="270" stroke="{BORDER}" stroke-dasharray="3 6"/>')
    days = data["days"]
    rng = lambda a, b: f"{fmt_date(a, False)} – {fmt_date(b)}" if a else "no active streak"
    # total
    x = colx[0]
    c.t(x, 168, fmt_num(data["total_year"]), 64, "BG", 800, TANG, "middle")
    c.t(x, 208, "Total Contributions", 17, "BG", 700, TEXT, "middle")
    c.t(x, 234, rng(days[0]["date"], days[-1]["date"]), 12, "FM", 400, MUTED, "middle")
    # current streak: ring + flame
    x = colx[1]
    R = 66
    cyr = 160
    Cc = 2 * math.pi * R
    frac = min(1, data["streak_cur"] / max(1, data["streak_best"]))
    c.d('<linearGradient id="stkG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFD45C"/><stop offset="1" stop-color="#FF8A3D"/></linearGradient>'
        '<radialGradient id="flameG" cx="50%" cy="85%" r="80%"><stop offset="0" stop-color="#FFE08A"/><stop offset=".5" stop-color="#FF8A3D"/><stop offset="1" stop-color="#D9531E"/></radialGradient>')
    c.add(f'<circle cx="{x}" cy="{cyr}" r="{R}" fill="none" stroke="#1F2226" stroke-width="9"/>'
          f'<g transform="rotate(-90 {x} {cyr})"><circle class="prog" cx="{x}" cy="{cyr}" r="{R}" fill="none" stroke="url(#stkG)" stroke-width="9" stroke-linecap="round" '
          f'stroke-dasharray="{f(Cc)}" stroke-dashoffset="{f(Cc * (1 - frac))}" style="--c:{f(Cc)};--o:{f(Cc * (1 - frac))}"/></g>')
    c.add(f'<g transform="translate({x} {cyr - R})"><circle r="19" fill="{BG}"/><g class="flame">'
          '<path d="M0 -17C5 -10 11 -5 10.500 3.500 10 11 5 15 0 15-5 15-10 11-10.500 3.500-11 -2-6 -5-5 -12-2 -9-1 -13 0 -17Z" fill="url(#flameG)"/>'
          '<path d="M0 -4C3 0 6 3 5.500 7 5 11 2.500 12.500 0 12.500-2.500 12.500-5 11-5.500 7-6 4-2 1 0 -4Z" fill="#FFE9A8"/></g></g>')
    c.t(x, cyr + 18, str(data["streak_cur"]), 54, "BG", 800, TEXT, "middle")
    c.t(x, cyr + 40, "days", 12, "FM", 400, MUTED, "middle")
    c.t(x, 258, "Current Streak", 17, "BG", 700, TEXT, "middle")
    c.t(x, 282, rng(*data["streak_cur_range"]), 12, "FM", 400, MUTED, "middle")
    # longest
    x = colx[2]
    c.t(x, 168, str(data["streak_best"]), 64, "BG", 800, SAGE, "middle")
    c.t(x + tw(str(data["streak_best"]), 64, "BG", 800) / 2 + 8, 168, "days", 14, "FM", 400, MUTED)
    c.t(x, 208, "Longest Streak", 17, "BG", 700, TEXT, "middle")
    c.t(x, 234, rng(*data["streak_best_range"]), 12, "FM", 400, MUTED, "middle")
    c.anim("@keyframes fl{0%,100%{transform:scale(1,1) rotate(-2deg)}25%{transform:scale(.93,1.08) rotate(2deg)}50%{transform:scale(1.05,.95) rotate(-1deg)}75%{transform:scale(.95,1.06) rotate(2deg)}}"
           ".flame{transform-origin:50% 100%;animation:fl 1.2s ease-in-out infinite}"
           "@keyframes pr{0%{stroke-dashoffset:var(--c)}22%,88%{stroke-dashoffset:var(--o)}96%,100%{stroke-dashoffset:var(--c)}}"
           ".prog{animation:pr 9s cubic-bezier(.3,.8,.3,1) infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (6) CONTRIBUTION TETRIS  (+ gantry crane)
# ───────────────────────────────────────────────────────────────────────────────
def card_tetris(data):
    weeks = data["weeks"]
    ncol = len(weeks)
    CELL, GAP = 17, 4
    PITCH = CELL + GAP
    gx0 = 62
    gy0 = 168
    H = gy0 + 7 * PITCH + 92
    c = Card("06-contribution-tetris", W, H, "Contribution Tetris", sample=data["sample"])
    c.heading("Contribution Tetris", f"{data['total_year']:,} contributions · every day drops in as a block")
    lv = data["lv"]
    L = 16.0                     # loop
    STEP = .125                  # s per column
    T0 = .75                     # first drop
    HOLD0 = T0 + ncol * STEP + .6
    CLR0, CLR1 = 12.0, 13.1
    pc = lambda s: f(s / L * 100, 3)

    # month + weekday labels
    seen = set()
    for ci, w in enumerate(weeks):
        d0 = dt.date.fromisoformat(w["contributionDays"][0]["date"])
        key = (d0.year, d0.month)
        if d0.day <= 7 and key not in seen and ci < ncol - 2:
            seen.add(key)
            c.t(gx0 + ci * PITCH, gy0 - 12, d0.strftime("%b"), 11, "FM", 400, MUTED)
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.t(gx0 - 10, gy0 + r * PITCH + CELL - 3, lab, 10, "FM", 400, MUTED, "end")

    # cell geometry list (static copy used for mask + base)
    cells = []
    busiest = (-1, None)
    for ci, w in enumerate(weeks):
        for d in w["contributionDays"]:
            r = (dt.date.fromisoformat(d["date"]).weekday() + 1) % 7
            n = d["contributionCount"]
            cells.append((ci, r, n, d["date"]))
            if n > busiest[0]:
                busiest = (n, (ci, r, d["date"]))
    # per-column keyframes: synchronous clear, staggered build
    kf = []
    for ci in range(ncol):
        t = T0 + ci * STEP
        kf.append(f"@keyframes tc{ci}{{0%,{pc(t)}%{{opacity:0;transform:translateY(-190px) scale(1)}}"
                  f"{pc(t + .02)}%{{opacity:1}}{pc(t + .24)}%{{transform:translateY(0)}}{pc(t + .33)}%{{transform:translateY(-9px)}}{pc(t + .42)}%{{transform:translateY(0)}}"
                  f"{pc(CLR0 + ci * .004)}%{{transform:scale(1);opacity:1}}{pc(CLR0 + .5 + ci * .004)}%{{transform:scale(1.55);opacity:1}}"
                  f"{pc(CLR1 + ci * .004)}%,100%{{transform:scale(0);opacity:0}}}}.tc{ci}{{animation:tc{ci} {L}s linear infinite both}}")
    out = []
    for ci, r, n, date in cells:
        col = HEAT[lv(n)]
        x, y = gx0 + ci * PITCH, gy0 + r * PITCH
        rowd = f'style="animation-delay:{f(r * .012, 3)}s"' if not STATIC else ""
        out.append(f'<rect class="tc{ci}" x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="3.500" fill="{col}" {rowd}/>')
    # light sweep mask over the real squares
    mask = "".join(f'<rect x="{gx0 + ci * PITCH}" y="{gy0 + r * PITCH}" width="{CELL}" height="{CELL}" rx="3.500" fill="#fff"/>' for ci, r, _, _ in cells)
    c.d(f'<mask id="gm">{mask}</mask>'
        '<linearGradient id="sweepG" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".6"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add("".join(out))
    c.add(f'<g mask="url(#gm)"><rect class="sweep" x="{gx0 - 160}" y="{gy0 - 4}" width="140" height="{7 * PITCH + 8}" fill="url(#sweepG)" opacity="0" '
          f'transform="skewX(-18)"/></g>')

    # today pulses
    last = cells[-1]
    tx, ty = gx0 + last[0] * PITCH + CELL / 2, gy0 + last[1] * PITCH + CELL / 2
    c.add(f'<g class="tip"><circle class="today" cx="{tx}" cy="{ty}" r="{CELL / 2 + 2}" fill="none" stroke="{TEXT}" stroke-width="1.6"/></g>')

    # busiest tooltip
    bn, (bci, br, bdate) = busiest
    if bn > 0:
        bx, by = gx0 + bci * PITCH + CELL / 2, gy0 + br * PITCH
        label = f"{bn} contributions · {fmt_date(bdate, False)}"
        tw_ = tw(label, 12, "BG", 700) + 24
        tx0 = min(max(bx - tw_ / 2, gx0), W - 40 - tw_)
        ty0 = by + 7 * PITCH + 4 if br < 3 else by - 40
        ty0 = gy0 + 7 * PITCH + 8
        c.add(f'<g class="tip"><path d="M{f(bx)} {f(gy0 + br * PITCH + CELL + 1)}L{f(bx)} {f(ty0)}" stroke="{BUTTER}" stroke-width="1.2" stroke-dasharray="2 3"/>'
              f'<rect x="{f(tx0)}" y="{f(ty0)}" width="{f(tw_)}" height="28" rx="9" fill="{BUTTER}"/>')
        c.t(tx0 + 12, ty0 + 19, label, 12, "BG", 700, DARK)
        c.add(f'<circle cx="{f(bx)}" cy="{f(gy0 + br * PITCH + CELL / 2)}" r="{CELL / 2 + 3}" fill="none" stroke="{BUTTER}" stroke-width="1.6"/></g>')

    # legend
    lgx = W - 34 - 6 * 21 - 40
    c.t(lgx - 8, 52, "Less", 11, "FM", 400, MUTED, "end")
    for k in range(6):
        c.add(f'<rect x="{lgx + k * 21}" y="{52 - CELL + 3}" width="{CELL}" height="{CELL}" rx="3.500" fill="{HEAT[k]}"/>')
    c.t(lgx + 6 * 21 + 4, 52, "More", 11, "FM", 400, MUTED)

    # ---- gantry crane
    rail_y = 100
    c.add(f'<rect x="{gx0 - 22}" y="{rail_y}" width="{ncol * PITCH + 40}" height="9" rx="4.500" fill="#2B2F35"/>'
          f'<rect x="{gx0 - 22}" y="{rail_y + 9}" width="{ncol * PITCH + 40}" height="2" fill="#000" opacity=".4"/>')
    for px_ in (gx0 - 14, gx0 + ncol * PITCH + 4):          # gantry legs
        c.add(f'<rect x="{px_}" y="{rail_y - 6}" width="8" height="{gy0 - rail_y + 4}" rx="3" fill="#202328"/>'
              f'<path d="M{px_ + 4} {rail_y + 12}L{px_ + 4} {gy0 - 4}" stroke="{BUTTER}" stroke-width="1" stroke-dasharray="4 5" opacity=".45"/>')
    for k in range(0, ncol * PITCH + 40, 22):
        c.add(f'<rect x="{gx0 - 22 + k}" y="{rail_y + 3}" width="2" height="3" fill="#4B5059"/>')
    cw = 30
    tr_x0 = gx0 + CELL / 2 - cw / 2
    tr_dx = (ncol - 1) * PITCH
    # trolley (yellow) travels; parts inside are laid out around x=0 at tr_x0
    cable_short, cable_long = 26, 38
    claw = (lambda y: f'<path d="M-9 {y}L-9 {y + 12}M9 {y}L9 {y + 12}" stroke="#E5B93B" stroke-width="3" stroke-linecap="round"/>'
                      f'<path d="M-12 {y + 11}L-6 {y + 11}M12 {y + 11}L6 {y + 11}" stroke="#E5B93B" stroke-width="3" stroke-linecap="round"/>')
    trolley = (f'<g class="trolley" style="transform-box:view-box">'
               f'<g transform="translate({f(gx0 + CELL / 2)} 0)">'
               f'<rect x="{-cw / 2}" y="{rail_y - 9}" width="{cw}" height="17" rx="4" fill="#FFD45C"/>'
               f'<rect x="{-cw / 2 + 3}" y="{rail_y - 6}" width="{cw - 6}" height="4" rx="2" fill="#fff" opacity=".35"/>'
               f'<circle cx="-9" cy="{rail_y + 11}" r="3.500" fill="#4B5059"/><circle cx="9" cy="{rail_y + 11}" r="3.500" fill="#4B5059"/>'
               # idle claw (retracted) shown in hold/clear
               f'<g class="idle"><line x1="0" y1="{rail_y + 8}" x2="0" y2="{rail_y + cable_short}" stroke="#7A7F88" stroke-width="2"/>{claw(rail_y + cable_short)}</g>'
               # working claw: bobs once per column holding a block
               f'<g class="work" style="opacity:0"><g class="bob"><line x1="0" y1="{rail_y + 8}" x2="0" y2="{rail_y + cable_long}" stroke="#7A7F88" stroke-width="2"/>'
               f'{claw(rail_y + cable_long)}<rect x="{-CELL / 2}" y="{rail_y + cable_long + 8}" width="{CELL}" height="{CELL}" rx="3.500" fill="{TANG}"/></g></g>'
               f'</g></g>')
    c.add(trolley)
    ta, tb = T0 / L * 100, (T0 + (ncol - 1) * STEP) / L * 100
    c.anim("".join(kf) +
           f"@keyframes trav2{{0%,{f(ta, 3)}%{{transform:translateX(0);animation-timing-function:steps({ncol - 1},jump-end)}}{f(tb, 3)}%,{f(88, 3)}%{{transform:translateX({tr_dx}px);animation-timing-function:ease-in-out}}98%,100%{{transform:translateX(0)}}}}"
           f".trolley{{animation:trav2 {L}s linear infinite both}}"
           f"@keyframes wk{{0%,{f(ta - .2, 3)}%{{opacity:0}}{f(ta, 3)}%,{f(tb, 3)}%{{opacity:1}}{f(tb + .3, 3)}%,100%{{opacity:0}}}}.work{{animation:wk {L}s linear infinite both}}"
           f"@keyframes id{{0%,{f(ta - .2, 3)}%{{opacity:1}}{f(ta, 3)}%,{f(tb, 3)}%{{opacity:0}}{f(tb + .3, 3)}%,100%{{opacity:1}}}}.idle{{animation:id {L}s linear infinite both}}"
           f"@keyframes bobk{{0%,100%{{transform:translateY(-4px)}}45%{{transform:translateY(5px)}}}}.bob{{animation:bobk {STEP}s ease-in-out infinite}}"
           f"@keyframes sw{{0%,{pc(HOLD0)}%{{opacity:0;transform:skewX(-18deg) translateX(0)}}{pc(HOLD0 + .1)}%{{opacity:1}}{pc(CLR0 - .3)}%{{opacity:1;transform:skewX(-18deg) translateX({ncol * PITCH + 380}px)}}"
           f"{pc(CLR0 - .2)}%,100%{{opacity:0;transform:skewX(-18deg) translateX({ncol * PITCH + 380}px)}}}}.sweep{{animation:sw {L}s ease-in-out infinite both}}"
           f"@keyframes tp{{0%,{pc(HOLD0 + .2)}%{{opacity:0;transform:translateY(8px)}}{pc(HOLD0 + .8)}%,{pc(CLR0 - .4)}%{{opacity:1;transform:none}}{pc(CLR0)}%,100%{{opacity:0}}}}"
           f".tip{{animation:tp {L}s ease-out infinite both}}"
           "@keyframes td{0%{transform:scale(1);opacity:.9}70%,100%{transform:scale(1.9);opacity:0}}.today{transform-origin:50% 50%;animation:td 1.6s ease-out infinite}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (7) CONTRIBUTION ACTIVITY  (60 days, 3D extruded ribbon)
# ───────────────────────────────────────────────────────────────────────────────
def card_activity(data):
    H = 480
    c = Card("07-contribution-activity", W, H, "Contribution activity: last 60 days", sample=data["sample"])
    days = data["days"][-60:]
    cnt = [d["contributionCount"] for d in days]
    n = len(cnt)
    c.heading("Contribution Activity", f"last {n} days · {sum(cnt):,} contributions")
    mx = max(cnt) or 1
    fx0, fx1, fy = 70, 1090, 410          # floor front edge
    DX, DY = 90, -52                      # depth vector
    HMAX = 215
    stepx = (fx1 - fx0) / (n - 1)
    sm = [sum(cnt[max(0, i - 1): i + 2]) / len(cnt[max(0, i - 1): i + 2]) for i in range(n)]
    hs = [12 + HMAX * (v / mx) ** .8 for v in sm]
    pts = [(fx0 + i * stepx, fy - hs[i]) for i in range(n)]
    # floor (parallelogram) + isometric grid
    c.add(f'<polygon points="{fx0},{fy} {fx1},{fy} {fx1 + DX},{fy + DY} {fx0 + DX},{fy + DY}" fill="#14161A" stroke="{BORDER}"/>')
    g = []
    for i in range(0, n, 5):
        x = fx0 + i * stepx
        g.append(f'<line x1="{f(x, 1)}" y1="{fy}" x2="{f(x + DX, 1)}" y2="{fy + DY}"/>')
    for k in range(1, 5):
        g.append(f'<line x1="{fx0 + DX * k / 5:.1f}" y1="{fy + DY * k / 5:.1f}" x2="{fx1 + DX * k / 5:.1f}" y2="{fy + DY * k / 5:.1f}"/>')
    c.add(f'<g stroke="#2B2F35" stroke-width=".8">{"".join(g)}</g>')
    # ribbon
    c.d('<linearGradient id="frontG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFD45C" stop-opacity=".95"/>'
        '<stop offset=".55" stop-color="#FF8A3D" stop-opacity=".75"/><stop offset="1" stop-color="#FF8A3D" stop-opacity=".12"/></linearGradient>')
    front = "M" + f"{pts[0][0]:.1f} {fy}" + "".join(f"L{x:.1f} {y:.1f}" for x, y in pts) + f"L{pts[-1][0]:.1f} {fy}Z"
    roof = []
    for i in range(n - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        t = ((fy - y0) + (fy - y1)) / 2 / (HMAX + 12)
        col = mix(BUTTER, TANG, min(1, max(0, t * 1.15)))
        roof.append(f'<polygon points="{x0:.1f},{y0:.1f} {x1:.1f},{y1:.1f} {x1 + DX:.1f},{y1 + DY:.1f} {x0 + DX:.1f},{y0 + DY:.1f}" fill="{shade(col, .94)}" '
                    f'stroke="{shade(col, .78)}" stroke-width=".6" stroke-linejoin="round"/>')
    # side face (right end)
    xe, ye = pts[-1]
    side = f'<polygon points="{xe:.1f},{fy} {xe:.1f},{ye:.1f} {xe + DX:.1f},{ye + DY:.1f} {xe + DX:.1f},{fy + DY}" fill="{shade(TANG, .62)}"/>'
    c.add(f'<g class="rib"><path d="{front}" fill="url(#frontG)"/>{side}{"".join(roof)}'
          f'<path d="M{" L".join(f"{x:.1f} {y:.1f}" for x, y in pts)}" fill="none" stroke="{BUTTER}" stroke-width="2.200" stroke-linejoin="round"/></g>')
    c.anim("@keyframes rise3{0%{transform:scaleY(.01)}16%{transform:scaleY(1.04)}22%,86%{transform:scaleY(1)}95%,100%{transform:scaleY(.01)}}"
           ".rib{transform-origin:50% 100%;animation:rise3 10s cubic-bezier(.2,.8,.2,1) infinite both}")
    # peak tag
    pi_ = max(range(n), key=lambda i: cnt[i])
    px_, py_ = pts[pi_]
    lab = f"peak · {cnt[pi_]} on {fmt_date(days[pi_]['date'], False)}"
    lw = tw(lab, 12.5, "BG", 700) + 26
    tx0 = min(max(px_ + DX / 2 - lw / 2, 20), W - 20 - lw)
    ty0 = py_ + DY - 52
    c.add(f'<g class="peak"><path d="M{f(px_ + DX / 2)} {f(ty0 + 28)}L{f(px_ + DX / 2)} {f(py_ + DY * .5 - 2)}" stroke="{TEXT}" stroke-width="1.2" stroke-dasharray="2 3"/>'
          f'<rect x="{f(tx0)}" y="{f(ty0)}" width="{f(lw)}" height="28" rx="14" fill="{TEXT}"/>')
    c.t(tx0 + 13, ty0 + 19, lab, 12.5, "BG", 700, DARK)
    c.add("</g>")
    c.anim("@keyframes pk{0%,20%{opacity:0;transform:translateY(10px)}30%,86%{opacity:1;transform:none}95%,100%{opacity:0}}.peak{animation:pk 10s ease-out infinite both}")
    # dot riding the ridge (SMIL animateMotion) -- hidden in reduced motion via .motion
    ridge = "M" + " L".join(f"{x + DX * .5:.1f} {y + DY * .5:.1f}" for x, y in pts)
    if not STATIC:
        c.add(f'<g class="motion"><circle r="7" fill="{TEXT}" stroke="{TANG}" stroke-width="3"><animateMotion dur="9s" repeatCount="indefinite" path="{ridge}" '
              f'calcMode="linear"/></circle></g>')
    # axis
    c.t(fx0, fy + 30, fmt_date(days[0]["date"]), 11, "FM", 400, MUTED)
    c.t(fx1, fy + 30, fmt_date(days[-1]["date"]) + "  (today)", 11, "FM", 400, MUTED, "end")
    # side scale
    c.t(W - 34, 54, f"max/day {max(cnt)}", 12, "FM", 400, MUTED, "end")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (8) TROPHY CABINET
# ───────────────────────────────────────────────────────────────────────────────
TIERS = {   # light, mid, dark, label
    "gold": ("#FFF0B0", "#F2B636", "#8A5A0E", "GOLD"),
    "silver": ("#FFFFFF", "#C9CED6", "#6B7280", "SILVER"),
    "bronze": ("#FFD3A6", "#D9824A", "#6E3418", "BRONZE"),
}


def card_trophies(data):
    H = 500
    c = Card("08-trophy-cabinet", W, H, "Trophy cabinet", sample=data["sample"])
    c.heading("Trophy Cabinet", "ranked automatically · gold / silver / bronze by thresholds")
    metrics = [("Commits", data["commits"], (1000, 500, 100)), ("Stars", data["stars"], (100, 25, 5)),
               ("Pull Requests", data["prs"], (100, 30, 10)), ("Repos", data["repos"], (40, 20, 8)),
               ("Followers", data["followers"], (100, 30, 10)), ("Issues", data["issues"], (50, 20, 5)),
               ("Years", data["years"], (5, 3, 1))]
    for k, (nm, (lt, md, dk, _)) in enumerate(TIERS.items()):
        c.d(f'<linearGradient id="tr_{nm}" x1="0" x2="1"><stop offset="0" stop-color="{dk}"/><stop offset=".22" stop-color="{md}"/>'
            f'<stop offset=".42" stop-color="{lt}"/><stop offset=".62" stop-color="{md}"/><stop offset="1" stop-color="{dk}"/></linearGradient>'
            f'<linearGradient id="trs_{nm}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".7"/>'
            f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.d('<linearGradient id="spot" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF3D6" stop-opacity=".30"/><stop offset="1" stop-color="#FFF3D6" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="pedF" x1="0" x2="1"><stop offset="0" stop-color="#202328"/><stop offset=".5" stop-color="#2C3036"/><stop offset="1" stop-color="#1A1C20"/></linearGradient>')
    n = len(metrics)
    slot = (W - 60) / n
    top_y = 134
    kf = []
    for i, (nm, val, (g, s, b)) in enumerate(metrics):
        cx = 30 + slot * (i + .5)
        tier = "gold" if val >= g else "silver" if val >= s else "bronze"
        nxt = {"bronze": s, "silver": g, "gold": g}[tier]
        prev = {"bronze": 0, "silver": s, "gold": g}[tier]
        frac = 1 if tier == "gold" else min(1, max(0, (val - prev) / (nxt - prev)))
        lt, md, dk, lab = TIERS[tier]
        # spotlight cone
        c.add(f'<polygon class="spl" points="{f(cx - 14)},96 {f(cx + 14)},96 {f(cx + 74)},{top_y + 190} {f(cx - 74)},{top_y + 190}" fill="url(#spot)" style="animation-delay:{f(i * .35)}s"/>'
              f'<rect x="{f(cx - 17)}" y="86" width="34" height="12" rx="4" fill="#2B2F35"/><ellipse cx="{f(cx)}" cy="98" rx="12" ry="3" fill="#FFF3D6" opacity=".9"/>')
        # pedestal (3D box)
        pw_, ph_, pd_ = 118, 62, 18
        py_ = 330
        c.add(f'<g><rect x="{f(cx - pw_ / 2)}" y="{py_}" width="{pw_}" height="{ph_}" rx="3" fill="url(#pedF)" stroke="#34383F"/>'
              f'<path d="M{f(cx - pw_ / 2)} {py_}L{f(cx - pw_ / 2 + 10)} {py_ - 12}H{f(cx + pw_ / 2 - 10)}L{f(cx + pw_ / 2)} {py_}Z" fill="#363A41"/>'
              f'<ellipse cx="{f(cx)}" cy="{py_ + ph_ + 10}" rx="{pw_ / 2 + 14}" ry="8" fill="#000" opacity=".4"/></g>')
        c.t(cx, py_ + 25, nm, 15, "BG", 800, TEXT, "middle")
        c.t(cx, py_ + 45, f"{fmt_num(val)}  ·  {lab}", 11, "FM", 400, md, "middle")
        # progress bar
        c.add(f'<rect x="{f(cx - 52)}" y="{py_ + ph_ + 26}" width="104" height="6" rx="3" fill="#1F2226"/>'
              f'<rect class="pg" x="{f(cx - 52)}" y="{py_ + ph_ + 26}" width="{f(104 * frac)}" height="6" rx="3" fill="{md}" style="animation-delay:{f(.4 + i * .1)}s"/>')
        c.t(cx, py_ + ph_ + 52, "max tier" if tier == "gold" else f"next: {fmt_num(nxt)}", 10.5, "FM", 400, MUTED, "middle")
        # trophy (cup) floating above pedestal
        ty = py_ - 94
        cup = ('M-34 -62H34C34 -26 24 -4 10 4V18H22V34H-22V18H-10V4C-24 -4 -34 -26 -34 -62Z')
        handles = (f'<path d="M-34 -52C-60 -52-60 -18-26 -10M34 -52C60 -52 60 -18 26 -10" fill="none" stroke="url(#tr_{tier})" stroke-width="8" stroke-linecap="round"/>')
        c.d(f'<clipPath id="cupc{i}"><path d="{cup}"/></clipPath>')
        base = f'<rect x="-30" y="34" width="60" height="12" rx="3" fill="url(#tr_{tier})"/><rect x="-38" y="46" width="76" height="14" rx="4" fill="url(#tr_{tier})"/>'
        eng = (c.txt_el(.8, -28.5, lab, 11, "BG", 800, lt, "middle") + c.txt_el(0, -30, lab, 11, "BG", 800, dk, "middle"))
        c.add(f'<g class="flo" style="animation-delay:{f(i * .3)}s"><g transform="translate({f(cx)} {ty})">'
              f'<ellipse cx="0" cy="{py_ - ty + 6}" rx="42" ry="7" fill="#000" opacity=".28"/>'
              f'{handles}<path d="{cup}" fill="url(#tr_{tier})" stroke="{dk}" stroke-width="1"/>{base}'
              f'<g clip-path="url(#cupc{i})"><rect class="sheen" x="-70" y="-64" width="46" height="100" fill="url(#trs_{tier})" opacity=".85"/></g>'
              f'<ellipse cx="0" cy="-62" rx="34" ry="6" fill="{dk}"/><ellipse cx="0" cy="-62" rx="31" ry="4.500" fill="{lt}" opacity=".55"/>'
              f'{eng}<circle cx="0" cy="-8" r="7" fill="none" stroke="{dk}" stroke-width="1.800"/>'
              f'<path d="M-3 -8l2.200 2.400 4-4.600" fill="none" stroke="{dk}" stroke-width="1.800" stroke-linecap="round" stroke-linejoin="round"/>'
              f'</g></g>')
    c.anim("@keyframes flo{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}.flo{animation:flo 3.6s ease-in-out infinite}"
           "@keyframes shn{0%{transform:translateX(0)}100%{transform:translateX(140px)}}.sheen{animation:shn 3.2s linear infinite}"
           "@keyframes spl{0%,100%{opacity:.75}50%{opacity:1}}.spl{animation:spl 3s ease-in-out infinite}"
           "@keyframes pgk{0%,8%{transform:scaleX(0)}28%,90%{transform:scaleX(1)}98%,100%{transform:scaleX(0)}}.pg{transform-origin:0 50%;animation:pgk 8s ease-out infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (9) GITHUB ACHIEVEMENTS  (hexagon badges, original drawn glyphs)
# ───────────────────────────────────────────────────────────────────────────────
def glyph(name: str, col: str, c: Card) -> str:
    n = name.lower()
    st = f'fill="none" stroke="{col}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"'
    st2 = st.replace('stroke-width="3.2"', 'stroke-width="2.6"')
    if "shark" in n:
        return (f'<path d="M-18 14C-8 12-2 0 4 -22 8 -8 16 4 20 14Z" fill="{col}"/>'
                f'<path d="M-22 21q5.500-5 11 0t11 0 11 0 11 0" {st2}/>')
    if "quickdraw" in n:
        return f'<path d="M5 -24L-13 3H-2L-6 24 14 -6H3Z" fill="{col}" stroke="{col}" stroke-width="1.500" stroke-linejoin="round"/>'
    if "yolo" in n:
        return (f'<path d="M-18 -4a18 18 0 1 1 6 14" {st}/><path d="M-22 -12l4 8 8-4" {st}/>'
                f'<circle cx="0" cy="-1" r="3.800" fill="{col}"/>')
    if "star" in n:
        return f'<path d="M0 -23L6.500 -7 24 -6 10.500 5.500 15 22 0 12.500-15 22-10.500 5.500-24 -6-6.500 -7Z" fill="{col}" stroke="{col}" stroke-width="1.500" stroke-linejoin="round"/>'
    if "pair" in n:
        return (f'<circle cx="-8" cy="-9" r="7" {st}/><circle cx="9" cy="-9" r="7" {st}/>'
                f'<path d="M-21 20c0-9 5-13 13-13M22 20c0-9-5-13-13-13" {st}/>')
    if "galaxy" in n or "brain" in n:
        return (f'<circle r="12" fill="{col}"/><ellipse rx="25" ry="8" transform="rotate(-24)" {st2}/>'
                f'<circle cx="-16" cy="-16" r="2.200" fill="{col}"/><circle cx="18" cy="15" r="1.800" fill="{col}"/>')
    if "vault" in n or "arctic" in n:
        return (f'<path d="M0 -23V23M-20 -11.500L20 11.500M-20 11.500L20 -11.500" {st}/>'
                f'<path d="M-5 -19L0 -14 5 -19M-5 19L0 14 5 19" {st2}/>')
    if "heart" in n or "sponsor" in n:
        return f'<path d="M0 20C-22 5-22 -16-10 -16-4 -16 0 -11 0 -8 0 -11 4 -16 10 -16 22 -16 22 5 0 20Z" fill="{col}"/>'
    if "sourcerer" in n or "open" in n:
        return (f'<circle cx="-10" cy="-14" r="5" {st}/><circle cx="-10" cy="16" r="5" {st}/><circle cx="12" cy="-4" r="5" {st}/>'
                f'<path d="M-10 -9V11M-10 4C-10 -4 2 -4 7 -4" {st}/>')
    return f'<path d="M0 -24C2 -8 8 -2 24 0 8 2 2 8 0 24-2 8-8 2-24 0-8 -2-2 -8 0 -24Z" fill="{col}"/>'


def hexpath(r, rot=-90):
    return "M" + "L".join(f"{r * math.cos(math.radians(rot + 60 * k)):.1f} {r * math.sin(math.radians(rot + 60 * k)):.1f}" for k in range(6)) + "Z"


def card_achievements(data):
    ach = data["achievements"][:16]
    per = 8
    rows = math.ceil(len(ach) / per)
    H = 96 + rows * 196 + 6
    c = Card("09-achievements", W, H, "GitHub achievements", sample=data.get("ach_sample", False))
    c.heading("GitHub Achievements", f"{len(ach)} badges earned" + (" · sample badges, will update from your profile" if data.get("ach_sample") else ""))
    pal = [TANG, BUTTER, SAGE, BLUSH]
    R = 50
    for i, a in enumerate(ach):
        row, col = divmod(i, per)
        in_row = min(per, len(ach) - row * per)
        slot = 150
        cx = (W - in_row * slot) / 2 + slot * (col + .5)
        cy = 96 + row * 196 + 64
        color = pal[i % 4]
        dark = shade(color, .55)
        inner = (f'<path d="{hexpath(R)}" fill="{shade(color, .72)}" transform="translate(0 4)"/>'
                 f'<path d="{hexpath(R)}" fill="{color}" stroke="{shade(color, 1.25)}" stroke-width="2" stroke-linejoin="round"/>'
                 f'<path d="{hexpath(R - 9)}" fill="none" stroke="{DARK}" stroke-opacity=".28" stroke-width="1.5" stroke-linejoin="round"/>'
                 f'<path d="M-30 -22L-6 -42" stroke="#fff" stroke-opacity=".5" stroke-width="3" stroke-linecap="round"/>'
                 f'{glyph(a["name"], DARK, c)}')
        chip = ""
        if a["tier"] >= 2:
            c._reg(f"x{a['tier']}", "FM", 400)
            chip = (f'<g transform="translate(30 30)"><rect x="-17" y="-11" width="34" height="22" rx="11" fill="{DARK}" stroke="{color}" stroke-width="2"/>'
                    + c.txt_el(0, 4.2, f"x{a['tier']}", 12.5, "FM", 400, color, "middle") + "</g>")
        c.add(f'<g transform="translate({f(cx)} {f(cy)})"><g class="hx" style="animation-delay:{f(i * .13)}s">{inner}{chip}</g></g>')
        for k, ln in enumerate(wrap(a["name"], 14, 138, "BG", 700)[:2]):
            c.t(cx, cy + R + 28 + k * 18, ln, 14, "BG", 700, TEXT, "middle")
    c.anim("@keyframes hx{0%{transform:scale(0) rotate(-240deg);opacity:0}8%{transform:scale(1.12) rotate(8deg);opacity:1}11%,50%{transform:scale(1) rotate(0deg);opacity:1}"
           "54%{transform:scale(.02,1) rotate(0deg);opacity:1}58%,90%{transform:scale(1) rotate(0deg);opacity:1}96%,100%{transform:scale(0) rotate(120deg);opacity:0}}"
           ".hx{transform-origin:50% 50%;animation:hx 14s cubic-bezier(.3,.8,.3,1) infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (10) COMPETITIVE PROGRAMMING
# ───────────────────────────────────────────────────────────────────────────────
def card_cp():
    plats = CONFIG["platforms"]
    H = 340
    c = Card("10-competitive-programming", W, H, "Competitive programming", sample=True)
    c.heading("Competitive Programming", "problems solved across four platforms")
    cw, gap, cy0, ch = 290, 20, 98, 214
    c.d('<linearGradient id="shineG" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    x00 = (W - (4 * cw + 3 * gap)) / 2
    for i, p in enumerate(plats):
        x = x00 + i * (cw + gap)
        col = p["color"]
        c.d(f'<clipPath id="cpc{i}"><rect x="{f(x)}" y="{cy0}" width="{cw}" height="{ch}" rx="18"/></clipPath>')
        frac = min(1, p["solved"] / p["goal"])
        g = [f'<rect x="{f(x)}" y="{cy0}" width="{cw}" height="{ch}" rx="18" fill="{col}"/>',
             f'<g clip-path="url(#cpc{i})"><g opacity=".13">{c.logo(p["slug"], x + cw - 70, cy0 + 74, 118, DARK)}</g>',
             f'<rect class="shine" x="{f(x - 120)}" y="{cy0 - 10}" width="90" height="{ch + 20}" fill="url(#shineG)" opacity="0" transform="skewX(-18)" style="animation-delay:{f(i * .6)}s"/></g>']
        c.add(f'<g class="flt" style="animation-delay:{f(i * .45)}s">{"".join(g)}')
        c.t(x + 24, cy0 + 44, p["name"], 23, "BG", 800, DARK)
        c.t(x + 24, cy0 + 110, str(p["solved"]), 60, "BG", 800, DARK)
        wnum = tw(str(p["solved"]), 60, "BG", 800)
        c.t(x + 24 + wnum + 10, cy0 + 110, "solved", 14, "FM", 400, DARK, op=.75)
        c.t(x + 24, cy0 + 140, "@" + p["handle"], 12.5, "FM", 400, DARK, op=.7)
        c.add(f'<rect x="{f(x + 24)}" y="{cy0 + 164}" width="{cw - 48}" height="9" rx="4.500" fill="{DARK}" opacity=".16"/>'
              f'<rect class="cpb" x="{f(x + 24)}" y="{cy0 + 164}" width="{f((cw - 48) * frac)}" height="9" rx="4.500" fill="{DARK}" style="animation-delay:{f(.3 + i * .12)}s"/>')
        c.t(x + 24, cy0 + 196, f"{p['solved']} / {p['goal']}", 12, "FM", 400, DARK, op=.8)
        c.t(x + cw - 24, cy0 + 196, f"{round(frac * 100)}%", 12, "FM", 400, DARK, "end", op=.8)
        c.add("</g>")
    c.anim("@keyframes flt{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}.flt{animation:flt 4.8s ease-in-out infinite}"
           "@keyframes shn2{0%,55%{opacity:0;transform:skewX(-18deg) translateX(0)}60%{opacity:1}85%{opacity:1;transform:skewX(-18deg) translateX(520px)}90%,100%{opacity:0;transform:skewX(-18deg) translateX(520px)}}"
           ".shine{animation:shn2 6s ease-in-out infinite both}"
           "@keyframes cpb{0%,8%{transform:scaleX(0)}30%,90%{transform:scaleX(1)}98%,100%{transform:scaleX(0)}}.cpb{transform-origin:0 50%;animation:cpb 9s ease-out infinite both}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (11) PROJECT CARDS (pinned-repo style)
# ───────────────────────────────────────────────────────────────────────────────
def card_project(i, p):
    H = 212
    c = Card(f"11-project-{i + 1}", HALF, H, f"Project: {p['repo']}", bg=False, sample=False)
    col = p["color"]
    c.d(f'<clipPath id="pcl"><rect width="{HALF}" height="{H}" rx="18"/></clipPath>'
        '<linearGradient id="shineG" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".5"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add(f'<rect width="{HALF}" height="{H}" rx="18" fill="{col}"/>'
          f'<g clip-path="url(#pcl)"><g opacity=".12" transform="translate({HALF - 120} -30) rotate(14 60 60)">'
          f'<path d="M20 10h80a10 10 0 0 1 10 10v90H30a10 10 0 0 0-10 10z" fill="{DARK}"/></g>'
          f'<rect class="shine" x="-120" y="-10" width="90" height="{H + 20}" fill="url(#shineG)" opacity="0" transform="skewX(-18)" style="animation-delay:{i * .8}s"/></g>')
    c.add(ic_repo(28, 24, DARK).replace('stroke-width="1.7"', 'stroke-width="2"'))
    nw = c.t(56, 40, p["repo"], 23, "BG", 800, DARK)
    cw_ = tw("Public", 11, "FM", 400) + 22
    c.add(f'<rect x="{f(56 + nw + 12)}" y="22" width="{f(cw_)}" height="22" rx="11" fill="none" stroke="{DARK}" stroke-opacity=".6" stroke-width="1.4"/>')
    c.t(56 + nw + 12 + cw_ / 2, 37, "Public", 11, "FM", 400, DARK, "middle")
    lines = wrap(p["desc"], 15.5, HALF - 60, "BG", 500)[:2]
    if len(lines) == 2 and tw(lines[1], 15.5, "BG", 500) > HALF - 60:
        lines[1] = lines[1][:-1] + "…"
    for k, ln in enumerate(lines):
        c.t(28, 82 + k * 23, ln, 15.5, "BG", 500, DARK, op=.88)
    # language pill + tech chips
    lw = tw(p["lang"], 12.5, "BG", 700) + 40
    c.add(f'<rect x="28" y="{H - 62}" width="{f(lw)}" height="34" rx="17" fill="{DARK}" opacity=".9"/><circle cx="46" cy="{H - 45}" r="5" fill="{col}"/>')
    c.t(58, H - 41, p["lang"], 12.5, "BG", 700, "#F3EEE6")
    for k, slug in enumerate(p["tech"]):
        cx = HALF - 28 - 17 - k * 44
        c.add(f'<g class="chip" style="animation-delay:{f(.2 + k * .15)}s"><circle cx="{cx}" cy="{H - 45}" r="19" fill="#FFFFFF" fill-opacity=".62"/>'
              f'{c.logo(slug, cx, H - 45, 20, brand_color(slug))}</g>')
    c.anim("@keyframes shn2{0%,50%{opacity:0;transform:skewX(-18deg) translateX(0)}56%{opacity:1}80%{opacity:1;transform:skewX(-18deg) translateX(820px)}86%,100%{opacity:0;transform:skewX(-18deg) translateX(820px)}}"
           ".shine{animation:shn2 7s ease-in-out infinite both}"
           "@keyframes chip{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}.chip{animation:chip 3.2s ease-in-out infinite}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
#  (12) LINK BUTTONS + FOOTER
# ───────────────────────────────────────────────────────────────────────────────
def card_button(key, label, slug, color, logo_col=None):
    BW, BH = 196, 66
    c = Card(f"12-btn-{key}", BW, BH, label, bg=False)
    c.d(f'<filter id="gl" x="-30%" y="-300%" width="160%" height="700%"><feGaussianBlur stdDeviation="4"/></filter>'
        f'<linearGradient id="ul" x1="0" x2="1"><stop offset="0" stop-color="{color}" stop-opacity="0"/><stop offset=".5" stop-color="{color}"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="bc"><rect x=".5" y=".5" width="{BW - 1}" height="{BH - 1}" rx="16"/></clipPath>')
    c.add(f'<rect x=".5" y=".5" width="{BW - 1}" height="{BH - 1}" rx="16" fill="{PANEL}" stroke="{BORDER}"/>')
    lw = tw(label, 16, "BG", 700)
    total = 26 + 12 + lw
    x0 = (BW - total) / 2
    if slug == "linkedin":
        c.add(f'<rect x="{f(x0)}" y="{BH / 2 - 14}" width="26" height="26" rx="6" fill="#0A66C2"/>')
        c.t(x0 + 13, BH / 2 + 6, "in", 17, "BG", 800, "#FFFFFF", "middle")
    else:
        c.add(c.logo(slug, x0 + 13, BH / 2 - 1, 26, logo_col or ("#" + ICONS[slug]["hex"] if lum("#" + ICONS[slug]["hex"]) > .12 else TEXT)))
    c.t(x0 + 38, BH / 2 + 5.5, label, 16, "BG", 700, TEXT)
    c.add(f'<g clip-path="url(#bc)"><rect class="glow" x="22" y="{BH - 6}" width="{BW - 44}" height="3" rx="1.5" fill="{color}" filter="url(#gl)" opacity=".9"/>'
          f'<rect class="ulb" x="22" y="{BH - 6}" width="{BW - 44}" height="3" rx="1.5" fill="url(#ul)"/></g>')
    c.anim("@keyframes gl{0%,100%{opacity:.35}50%{opacity:1}}.glow{animation:gl 2.6s ease-in-out infinite}"
           "@keyframes ulb{0%,100%{transform:scaleX(.5)}50%{transform:scaleX(1)}}.ulb{transform-origin:50% 50%;animation:ulb 2.6s ease-in-out infinite}")
    c.save()


def card_footer():
    txt = CONFIG["footer"]
    H = 96
    c = Card("12-footer", W, H, "Footer")
    FS = 21
    wpx = tw(txt, FS, "FM", 400)
    x0 = (W - wpx) / 2
    n = len(txt)
    L = 12.0
    c.d(f'<clipPath id="ft"><rect class="fcr" x="{f(x0)}" y="20" width="{f(wpx + 6)}" height="50"/></clipPath>')
    c.add(f'<g clip-path="url(#ft)">{c.txt_el(x0, 55, txt, FS, "FM", 400, TEXT)}</g>')
    if STATIC:
        c.add(f'<rect x="{f(x0 + wpx + 3)}" y="34" width="13" height="26" fill="{TANG}"/>')
    else:
        c.add(f'<g class="fcur"><rect x="{f(x0)}" y="34" width="13" height="26" fill="{TANG}" class="blink"/></g>')
    c.t(W / 2, 86, f"~/{USER} · built with python, svg and a daily github action", 11, "FM", 400, MUTED, "middle")
    c.anim(f"@keyframes ftr{{0%{{transform:scaleX(0)}}38%,80%{{transform:scaleX(1)}}92%,100%{{transform:scaleX(0)}}}}"
           f".fcr{{transform-origin:0 50%;animation:ftr {L}s steps({n}) infinite}}"
           f"@keyframes ftc{{0%{{transform:translateX(0)}}38%,80%{{transform:translateX({f(wpx)}px)}}92%,100%{{transform:translateX(0)}}}}"
           f".fcur{{animation:ftc {L}s steps({n}) infinite}}"
           "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:.2}}.blink{animation:blink 1s steps(1) infinite}")
    c.save()


# ───────────────────────────────────────────────────────────────────────────────
def main():
    print(f"rendering cards -> {OUT}  ({'STATIC final frame' if STATIC else 'animated'})")
    data = derive(get_data())
    av_uri, av_img = get_avatar_b64()
    card_header(data, av_uri, av_img)
    card_about(data, av_uri)
    card_tech(data)
    card_stats(data)
    card_langs(data)
    card_streak(data)
    card_tetris(data)
    card_activity(data)
    card_trophies(data)
    card_achievements(data)
    card_cp()
    for i, p in enumerate(CONFIG["projects"]):
        card_project(i, p)
    L = CONFIG["links"]
    for key, label, slug, color in (
            ("github", "GitHub", "github", TEXT), ("linkedin", "LinkedIn", "linkedin", "#4C9BE8"), ("email", "Email", "gmail", TANG),
            ("leetcode", "LeetCode", "leetcode", BUTTER), ("codechef", "CodeChef", "codechef", BLUSH),
            ("geeksforgeeks", "GeeksforGeeks", "geeksforgeeks", SAGE), ("hackerrank", "HackerRank", "hackerrank", SAGE)):
        card_button(key, label, slug, color, logo_col={"github": TEXT, "codechef": BLUSH, "geeksforgeeks": SAGE}.get(key))
    card_footer()
    for note in FONT_NOTES:
        print("  note:", note)
    print("done")


if __name__ == "__main__":
    main()
