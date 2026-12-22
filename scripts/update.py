# -*- coding: utf-8 -*-
"""NBA 데이터 수집 → 예측 → site/data.js 생성. 계수는 2010~2022년 경기로 추정했습니다."""
import os, sys, re, io, json, time, unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np, requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CDN = os.environ.get("NBA_CDN", "https://cdn.nba.com/static/json")
INJ = os.environ.get("NBA_INJ", "https://ak-static.cms.nba.com/referee/injury")
ET = ZoneInfo("America/New_York")
NOW = datetime.fromisoformat(os.environ["NBA_NOW"]) if os.environ.get("NBA_NOW") else datetime.now(timezone.utc)
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36",
        "Referer": "https://www.nba.com/", "Accept": "*/*"}

# ---- 모델 계수 ----
R0, PRIOR, LEAGUE = .22, 600., .34       # 대체선수 수준, 표본 보정(분), 리그 평균(분당 기여)
HALF, RIDGE = 90, 8                      # 최근 경기 가중 반감기(일), 전력 축소 강도
C_RATE, C_LINE, C_B2BH, C_B2BA, C_HOME = .96, .43, -1.5, 1.9, 1.8
SD_MARGIN, SD_TOTAL = 13.3, 18.8
ST_MIN, BN_MIN = (15.13, .527), (-1.35, .921)   # 오늘 예상 출전 시간 = a + b×평균 (선발 / 벤치)
MIN_GAMES = 60
AVAIL = {"Out": 0, "Doubtful": .15, "Questionable": .5, "Probable": .9, "Available": 1}

TEAMS = {"ATL":"Atlanta Hawks","BOS":"Boston Celtics","BKN":"Brooklyn Nets","CHA":"Charlotte Hornets","CHI":"Chicago Bulls",
"CLE":"Cleveland Cavaliers","DAL":"Dallas Mavericks","DEN":"Denver Nuggets","DET":"Detroit Pistons","GSW":"Golden State Warriors",
"HOU":"Houston Rockets","IND":"Indiana Pacers","LAC":"LA Clippers","LAL":"Los Angeles Lakers","MEM":"Memphis Grizzlies",
"MIA":"Miami Heat","MIL":"Milwaukee Bucks","MIN":"Minnesota Timberwolves","NOP":"New Orleans Pelicans","NYK":"New York Knicks",
"OKC":"Oklahoma City Thunder","ORL":"Orlando Magic","PHI":"Philadelphia 76ers","PHX":"Phoenix Suns","POR":"Portland Trail Blazers",
"SAC":"Sacramento Kings","SAS":"San Antonio Spurs","TOR":"Toronto Raptors","UTA":"Utah Jazz","WAS":"Washington Wizards"}
NAME2TRI = {v.replace(" ", ""): k for k, v in TEAMS.items()}
NAME2TRI["LosAngelesClippers"] = "LAC"

S = requests.Session(); S.headers.update(HEAD)
def get(url, tries=3):
    err = None
    for i in range(tries):
        try:
            r = S.get(url, timeout=30)
            if r.status_code == 200: return r
            err = f"HTTP {r.status_code}"
            if r.status_code == 404: break
        except requests.RequestException as e: err = type(e).__name__
        if i < tries - 1: time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url} → {err}")

def load(p, d):
    try:
        with open(os.path.join(ROOT, p), encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return d
def save(p, o):
    p = os.path.join(ROOT, p)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(k) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":")) for k, v in o.items()) + "\n}\n")
    os.replace(p + ".tmp", p)

def key(n):
    n = unicodedata.normalize("NFKD", n)
    return re.sub(r"[^a-z]", "", "".join(c for c in n if not unicodedata.combining(c)).lower())
def minutes(s):
    m = re.match(r"PT(?:(\d+)M)?(?:([\d.]+)S)?", s or "")
    return int(m[1] or 0) + float(m[2] or 0) / 60 if m else 0.
def dt(s): return datetime.fromisoformat(s.replace("Z", "+00:00"))

# ---- 1. 일정 ----
def schedule():
    j = get(f"{CDN}/staticData/scheduleLeagueV2.json").json()
    out = []
    for D in j["leagueSchedule"]["gameDates"]:
        for g in D["games"]:
            h, a = g["homeTeam"].get("teamTricode"), g["awayTeam"].get("teamTricode")
            if g["gameId"][:3] not in ("002", "004", "005", "006") or h not in TEAMS or a not in TEAMS: continue
            if str(g.get("postponedStatus") or "A").upper() == "Y": continue
            t = dt(g["gameDateTimeUTC"])
            if t.tzinfo is None: t = t.replace(tzinfo=timezone.utc)
            out.append(dict(id=g["gameId"], t=t, d=t.astimezone(ET).date(), h=h, a=a, st=int(g["gameStatus"]),
                            neutral=bool(g.get("isNeutral")), hs=g["homeTeam"].get("score") or 0, as_=g["awayTeam"].get("score") or 0,
                            tbd="TBD" in str(g.get("gameStatusText", ""))))
    out.sort(key=lambda g: (g["t"], g["id"]))
    return out

# ---- 2. 박스스코어 (끝난 경기만, 한 번 받으면 저장) ----
def box(gid):
    g = get(f"{CDN}/liveData/boxscore/boxscore_{gid}.json").json()["game"]
    if int(g["gameStatus"]) != 3: return None
    r = {}
    for side, k in (("homeTeam", "H"), ("awayTeam", "A")):
        ps = []
        for p in g[side]["players"]:
            s = p.get("statistics") or {}; m = minutes(s.get("minutes"))
            v = lambda x: s.get(x) or 0
            gs = (v("points") + .4*v("fieldGoalsMade") - .7*v("fieldGoalsAttempted") - .4*(v("freeThrowsAttempted")-v("freeThrowsMade"))
                  + .7*v("reboundsOffensive") + .3*v("reboundsDefensive") + v("steals") + .7*v("assists") + .7*v("blocks")
                  - .4*v("foulsPersonal") - v("turnovers"))
            f = 2 if m > 0 else 1 if "COACH" in str(p.get("notPlayingReason", "")).upper() else 0   # 2 출전 1 벤치 0 결장
            ps.append([p["personId"], p["name"], round(m, 2), round(gs, 1), f, int(str(p.get("starter", "0")) == "1")])
        r[k] = ps
    r["hs"], r["as"] = g["homeTeam"]["score"], g["awayTeam"]["score"]
    return r

# ---- 3. 공식 부상자 명단 PDF ----
ROW = re.compile(r"^([^,;/\d]+,[^,;/\d]+?)(Out|Doubtful|Questionable|Probable|Available)(?=$|[A-Z\-–])(.*)$")
def parse_lines(lines):
    """반환 {(날짜, 팀): {'ok': 제출여부, 'p': {선수키: [이름, 상태, 사유]}}} — 띄어쓰기에 의존하지 않도록 공백을 지우고 읽음"""
    out = {}; date = team = None; last = None; pend = ""
    for ln in lines:
        raw = ln.strip(); s = re.sub(r"\s+", "", raw)
        if not s or s.startswith(("InjuryReport:", "Page", "GameDate")): continue
        m = re.match(r"(\d\d)/(\d\d)/(\d{4})", s)
        if m: date = f"{m[3]}-{m[1]}-{m[2]}"; s = s[10:]
        s = re.sub(r"^\d\d:\d\d\(ET\)", "", s)
        s = re.sub(r"^[A-Z]{3}@[A-Z]{3}", "", s)
        for n, t in NAME2TRI.items():
            if s.startswith(n):
                team = t; s = s[len(n):]; out.setdefault((date, team), dict(ok=True, p={})); last = None; break
        if not s: continue
        if s.upper().startswith("NOTYETSUBMITTED"):
            if team: out[(date, team)]["ok"] = False
            continue
        m = ROW.match(s)
        if m and team:
            l, f = m[1].split(",")
            rm = re.search(re.escape(m[2]) + r"\s+(.*)$", raw)
            nm = re.search(r"([^,]+),\s*(.+?)\s*" + m[2], raw)
            last = [f"{f} {l}", m[2], (rm[1] if rm else m[3]).strip(" -") or pend]; pend = ""
            out[(date, team)]["p"][key(f + l)] = last
        elif s.startswith(("Injury/", "GLeague", "PersonalReasons", "Rest", "League", "NotWithTeam")) and (last is None or last[2]): pend = raw
        elif last is not None: last[2] = (last[2] + " " + raw).strip()
    return out
def injuries():
    import pdfplumber, logging
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    t = NOW.astimezone(ET); t = t.replace(minute=t.minute // 15 * 15, second=0, microsecond=0)
    for i in range(96):
        q = t - timedelta(minutes=15 * i)
        try: r = S.get(f"{INJ}/Injury-Report_{q:%Y-%m-%d_%I_%M%p}.pdf", timeout=20)
        except requests.RequestException: continue
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            lines = []
            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                for p in pdf.pages: lines += (p.extract_text(x_tolerance=1.5) or "").split("\n")
            d = parse_lines(lines)
            if d: return d, q.astimezone(timezone.utc)
    return {}, None

# ---- 4. 예측 ----
def lineup(st, ps, five):
    """ps: [(선수, 출전확률)], five: 선발 → 240분 기준 라인업 가치 (site/index.html의 lv()와 같은 식)"""
    w = v = 0.
    for p, a in ps:
        s = st.get(p); e, r = (6, R0) if s is None else (s["m"], (s["gs"] + PRIOR*LEAGUE) / (s["tot"] + PRIOR))
        c = ST_MIN if p in five else BN_MIN; e = max(2, c[0] + c[1]*e)
        w += a*e; v += a*e*r
    if w < 240: v += (240-w)*R0; w = 240
    return v / w * 240

class Model:
    def __init__(self, games, boxes):
        self.st, self.last, self.team, self.roster, self.lp, self.hist = {}, {}, {}, {}, {}, []
        days = {}; self.cal = {}
        for g in games:                                     # 백투백은 아직 안 끝난 오늘 경기까지 포함해 일정으로 판단
            for x in (g["h"], g["a"]): self.cal.setdefault(x, set()).add(g["d"])
            if g["st"] == 3 and g["id"] in boxes: days.setdefault(g["d"], []).append(g)
        for d in sorted(days):
            new = []
            for g in days[d]:
                b = boxes[g["id"]]; f = self.fixed(g)
                L = [lineup(self.st, [(p[0], 1) for p in b[k] if p[4]], {p[0] for p in b[k] if p[5]}) for k in "HA"]
                self.hist.append(dict(g=g, d=d, m=b["hs"]-b["as"], tot=b["hs"]+b["as"], adj=f["home"]+f["b2b"]+C_LINE*(L[0]-L[1])))
                new.append((g, b))
            for g, b in new:
                for t, k in ((g["h"], "H"), (g["a"], "A")):
                    self.last.setdefault(t, []).append(d); self.roster[t] = b[k]
                    for pid, nm, m, gs, fl, _ in b[k]:
                        self.team[pid] = t
                        if m <= 0: continue
                        self.lp[pid] = d
                        s = self.st.get(pid)
                        if s is None: self.st[pid] = dict(m=m, tot=m, gs=gs, n=1)
                        else:
                            s["n"] += 1; s["m"] += max(.15, 1/s["n"])*(m-s["m"]); s["tot"] += m; s["gs"] += gs
    def b2b(self, t, d): return d - timedelta(days=1) in self.cal.get(t, ())
    def fixed(self, g):
        bh, ba = self.b2b(g["h"], g["d"]), self.b2b(g["a"], g["d"])
        return dict(home=0 if g["neutral"] else C_HOME, b2b=C_B2BH*bh + C_B2BA*ba, bh=bh, ba=ba)
    def ratings(self, d):
        H = [x for x in self.hist if x["d"] < d]
        if len(H) < MIN_GAMES: return None
        ix = {t: i for i, t in enumerate(sorted(TEAMS))}; X = np.zeros((len(H), 30))
        for i, x in enumerate(H): X[i, ix[x["g"]["h"]]] = 1; X[i, ix[x["g"]["a"]]] = -1
        w = np.array([.5**((d-x["d"]).days/HALF) for x in H])
        y = np.array([max(-28, min(28, x["m"])) - x["adj"] for x in H]); T = np.array([x["tot"] for x in H], float)
        I = RIDGE*np.eye(30); mu = (w*T).sum()/w.sum(); Z = abs(X)
        r = np.linalg.solve(X.T@(w[:, None]*X)+I, X.T@(w*y)); q = np.linalg.solve(Z.T@(w[:, None]*Z)+I, Z.T@(w*(T-mu)))
        return {t: (r[i], q[i]) for t, i in ix.items()}, mu
    def players(self, t, d, inj):
        rep = inj.get((str(d), t)); est = not (rep and rep["ok"])
        pool = {p[0]: p for p in self.roster.get(t, []) if self.team.get(p[0]) == t}
        for pid, s in self.st.items():                      # 직전 경기 명단에 없던 소속 선수도 부상자 명단에 있으면 포함
            if self.team.get(pid) == t and pid not in pool: pool[pid] = None
        names = self.names; out = []; used = set(); rec = (self.last.get(t) or [d])[-6:][0]
        # 이적 등으로 다른 팀 소속으로 남은 선수: 부상자 명단의 소속을 우선
        if rep:
            for k in rep["p"]:
                pid = self.bykey.get(k)
                if pid and pid not in pool: pool[pid] = None
        for pid, p in pool.items():
            k = key(names.get(pid, "")); r = rep["p"].get(k) if rep and rep["ok"] else None
            other = any(k in v["p"] for (dd, tt), v in inj.items() if tt != t and dd == str(d))
            if other: continue
            if r: a, s, why = AVAIL[r[1]], r[1], r[2]; used.add(k)
            elif p is None:
                if self.lp.get(pid, rec - timedelta(days=1)) < rec: continue      # 최근 6경기 출전이 없으면 방출·장기 제외로 간주
                a, s, why = (0, "추정 결장", "직전 경기 결장") if est else (1, "", "")
            elif est and p[4] == 0: a, s, why = 0, "추정 결장", "직전 경기 결장"
            else: a, s, why = 1, "", ""
            out.append(dict(id=pid, n=names.get(pid, "?"), a=a, s=s, why=why))
        if rep and rep["ok"]:
            for k, r in rep["p"].items():
                if k not in used and k not in self.bykey: out.append(dict(id=None, n=r[0], a=0 if r[1] == "Out" else AVAIL[r[1]], s=r[1], why=r[2]))
        return out, est
    def five(self, t, A):
        """예상 선발: 직전 경기 선발 중 뛸 수 있는 선수 + 빈자리는 평균 출전 시간 순"""
        av = {p: a for p, a in A if a >= .5}; mins = lambda p: self.st[p]["m"] if p in self.st else 0
        f = [p[0] for p in self.roster.get(t, []) if p[5] and p[0] in av]
        return (f + sorted((p for p in av if p not in f), key=mins, reverse=True))[:5]
    def predict(self, g, inj):
        R = self.ratings(g["d"])
        if R is None: return None
        R, mu = R; f = self.fixed(g); side = {}
        for t in (g["h"], g["a"]):
            ps, est = self.players(t, g["d"], inj)
            A = [(p["id"], p["a"]) for p in ps if p["id"]]; F = self.five(t, A); L = lineup(self.st, A, F); al = [(p, 1) for p, _ in A]; full = lineup(self.st, al, self.five(t, al))
            show = []
            for p in ps:
                if not p["s"] or p["s"] == "Available" : continue
                wo = [(q, 0 if q == p["id"] else 1) for q, _ in A]
                imp = C_LINE*(full - lineup(self.st, wo, self.five(t, wo))) if p["id"] in self.st else 0
                show.append(dict(n=p["n"], s=p["s"], why=p["why"], imp=round(imp, 1), min=round(self.st[p["id"]]["m"], 1) if p["id"] in self.st else 0))
            show.sort(key=lambda x: -abs(x["imp"]))
            side[t] = dict(L=L, lost=C_LINE*(full-L), est=est, inj=show, sq=[[p, a] for p, a in A], five=F)
        h, a = g["h"], g["a"]
        rate = C_RATE*(R[h][0]-R[a][0]); line = C_LINE*(side[h]["L"]-side[a]["L"])
        m = rate + line + f["home"] + f["b2b"]; T = mu + R[h][1] + R[a][1]
        return dict(margin=round(m, 2), total=round(T, 1), rate=round(rate, 2), line=round(line, 2), home=f["home"], b2b=round(f["b2b"], 2), bh=f["bh"], ba=f["ba"],
                    lostH=round(side[h]["lost"], 1), lostA=round(side[a]["lost"], 1), estH=side[h]["est"], estA=side[a]["est"], injH=side[h]["inj"], injA=side[a]["inj"],
                    sqH=side[h]["sq"], sqA=side[a]["sq"], stH=side[h]["five"], stA=side[a]["five"])

def context(games, g):
    def rec(t):
        G = [x for x in games if x["st"] == 3 and x["d"] < g["d"] and t in (x["h"], x["a"])]
        w = lambda x: (x["hs"] > x["as_"]) == (x["h"] == t)
        f = lambda Z: f"{sum(map(w, Z))}승 {len(Z)-sum(map(w, Z))}패"
        return dict(all=f(G), l10=f(G[-10:]), home=f([x for x in G if x["h"] == t]), away=f([x for x in G if x["a"] == t]),
                    rest=min(((g["d"]-x["d"]).days-1 for x in games if x["d"] < g["d"] and t in (x["h"], x["a"])), default=None))
    H = [x for x in games if x["st"] == 3 and x["d"] < g["d"] and {x["h"], x["a"]} == {g["h"], g["a"]}]
    return dict(H=rec(g["h"]), A=rec(g["a"]), h2h=[dict(d=str(x["d"]), h=x["h"], a=x["a"], hs=x["hs"], as_=x["as_"]) for x in H])

def main():
    warn = []
    games = schedule(); boxes = load("data/box.json", {}); preds = load("data/preds.json", {})
    ids = {g["id"] for g in games}
    if any(len(p) < 6 for b in boxes.values() for p in b["H"]): boxes = {}   # 이전 버전 기록(선발 정보 없음)은 다시 받음
    if boxes and not (set(boxes) & ids): boxes, preds = {}, {}          # 새 시즌
    todo = [g for g in games if g["st"] == 3 and g["id"] not in boxes]; print(f"일정 {len(games)}경기, 새 박스스코어 {len(todo)}개")
    miss = 0
    for i, g in enumerate(todo):
        try:
            b = box(g["id"])
            if b: boxes[g["id"]] = b
        except (RuntimeError, KeyError, ValueError) as e: miss += 1; print("건너뜀:", e)
        if i % 100 == 99: save("data/box.json", boxes); print(i+1)
        time.sleep(float(os.environ.get("NBA_SLEEP", ".25")))
    if miss: warn.append(f"박스스코어 {miss}개를 받지 못했습니다. 다음 갱신 때 다시 시도합니다.")
    save("data/box.json", boxes)
    try: inj, injt = injuries()
    except Exception as e: inj, injt = {}, None; print("부상자 명단 오류:", repr(e))
    if not inj: warn.append("공식 부상자 명단을 읽지 못해 직전 경기 결장자로 추정했습니다.")
    M = Model(games, boxes); M.names = {p[0]: p[1] for b in boxes.values() for k in "HA" for p in b[k]}
    M.bykey = {key(n): i for i, n in M.names.items()}
    if len(M.hist) < MIN_GAMES: warn.append(f"끝난 경기가 {MIN_GAMES}개 미만이라 아직 예측할 수 없습니다.")
    rows = []
    for g in games:
        soon = NOW - timedelta(hours=14) < g["t"] < NOW + timedelta(hours=48)
        if g["st"] == 1 and NOW < g["t"] < NOW + timedelta(hours=48):
            p = M.predict(g, inj)
            if p: preds[g["id"]] = p                                    # 시작 전까지만 갱신 → 시작 후에는 고정
        if g["id"] in preds and g["st"] == 3:
            preds[g["id"]].update(res=[g["hs"], g["as_"]])
            for k in ("sqH", "sqA", "stH", "stA"): preds[g["id"]].pop(k, None)
        if soon and (g["st"] < 3 or g["id"] in preds):
            rows.append(dict(id=g["id"], d=str(g["d"]), t=g["t"].isoformat(), tbd=g["tbd"], h=g["h"], a=g["a"], st=g["st"], hs=g["hs"], as_=g["as_"],
                             neutral=g["neutral"], p=preds.get(g["id"]), c=context(games, g)))
    save("data/preds.json", preds)
    gm = {g["id"]: g for g in games}
    log = [dict(d=str(gm[i]["d"]), h=gm[i]["h"], a=gm[i]["a"], m=p["margin"], T=p["total"], r=p["res"]) for i, p in preds.items() if "res" in p and i in gm]
    log.sort(key=lambda x: x["d"], reverse=True)
    pl = {i: [n, M.team.get(i, ""), round(M.st[i]["m"], 3) if i in M.st else 6,
              round((M.st[i]["gs"]+PRIOR*LEAGUE)/(M.st[i]["tot"]+PRIOR), 5) if i in M.st else R0] for i, n in M.names.items()}
    out = dict(pl=pl, k=dict(line=C_LINE, r0=R0, s=ST_MIN, b=BN_MIN), updated=NOW.isoformat(), injury=injt.isoformat() if injt else None, warn=warn, sd=[SD_MARGIN, SD_TOTAL], games=rows, log=log, n=len(M.hist))
    with open(os.path.join(ROOT, "site/data.js"), "w", encoding="utf-8") as f: f.write("window.DATA=" + json.dumps(out, ensure_ascii=False).replace("</", "<\\/") + ";")
    print(f"완료: 예측 {sum(1 for r in rows if r['p'])}경기, 부상자 명단 {injt}")

if __name__ == "__main__":
    try: main()
    except RuntimeError as e:
        print("\n[실패] NBA 서버에서 데이터를 받지 못했습니다:", e, "\nHTTP 403이면 이 환경의 접속이 차단된 것입니다. README의 '차단될 때'를 보세요."); sys.exit(1)
