# -*- coding: utf-8 -*-
"""NFL 데이터(nflverse, CC BY 4.0) 수집 → 예측 → site/data_nfl.js 생성. 계수는 2012~2021년 경기로 추정했습니다."""
import os, sys, re, io, csv, json, unicodedata
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import numpy as np, requests
import extra

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
REL = "https://github.com/nflverse/nflverse-data/releases/download"
LOCAL = os.environ.get("NFL_DIR")                      # 시험용: 미리 받은 파일 폴더
ET = ZoneInfo("America/New_York")
NOW = datetime.fromisoformat(os.environ["NFL_NOW"]) if os.environ.get("NFL_NOW") else datetime.now(timezone.utc)
ALIAS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}

# ---- 모델 계수 ----
HALF, RIDGE, WINDOW = 150, 5, 800
C_HOME, C_RATE, C_QB = 1.8, .931, .955
C_ABS = {"OL": -.586, "SK": -1.452, "FR": -.523, "DB": -.520}   # 평소 출전 비율 100% 선수 1명이 빠질 때의 점수
SD_MARGIN, SD_TOTAL = 13.2, 13.7
QB_H, QB_PR, QB_P0, QB_PLAYS = 800, 200, -.05, 36
T0, T1, T_DOME = 13.23, .70, 2.3
AVAIL = {"Out": 0, "Doubtful": 0, "Questionable": .64}
GRP = {**dict.fromkeys(("T","G","C","OL","C/G"), "OL"), **dict.fromkeys(("WR","TE","RB","FB","HB"), "SK"),
       **dict.fromkeys(("DE","DT","NT","DL","LB","OLB","ILB"), "FR"), **dict.fromkeys(("CB","FS","SS","S","DB"), "DB")}
GONE = {"RES", "CUT", "RET", "TRD", "TRC", "EXE", "SUS", "PUP", "NFI", "NWT", "UFA", "RFA"}

def rows(url, must=True):
    p = os.path.join(LOCAL, os.path.basename(url)) if LOCAL else None
    if p:
        if os.path.exists(p): txt = open(p, encoding="utf-8").read()
        elif must: raise RuntimeError("없음: " + p)
        else: return []
    else:
        err = None
        for _ in range(3):
            try:
                r = requests.get(url, timeout=90)
                if r.status_code == 200: break
                err = f"HTTP {r.status_code}"
                if r.status_code == 404: break
            except requests.RequestException as e: err = type(e).__name__
            r = None
        if r is None or r.status_code != 200:
            if not must: return []
            raise RuntimeError(f"{url} → {err}")
        txt = r.content.decode("utf-8")
    return list(csv.DictReader(io.StringIO(txt)))
def num(x, d=0.):
    try: v = float(x); return d if v != v else v
    except (TypeError, ValueError): return d
def key(n):
    n = "".join(c for c in unicodedata.normalize("NFKD", n) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", n))
def tm(t): return ALIAS.get(t, t)
def load(p, d):
    try:
        with open(os.path.join(ROOT, p), encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return d
def save(p, o):
    p = os.path.join(ROOT, p)
    with open(p + ".tmp", "w", encoding="utf-8") as f: json.dump(o, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(p + ".tmp", p)

def games():
    out = []
    for r in rows(GAMES):
        if int(r["season"]) < 2009: continue
        t = datetime.fromisoformat(r["gameday"] + "T" + (r["gametime"] or "13:00")).replace(tzinfo=ET)
        done = r["result"] not in ("", "NA")
        out.append(dict(id=r["game_id"], s=int(r["season"]), w=int(r["week"]), type=r["game_type"], t=t, d=date.fromisoformat(r["gameday"]),
            h=tm(r["home_team"]), a=tm(r["away_team"]), st=3 if done else 1, hs=int(num(r["home_score"])), as_=int(num(r["away_score"])),
            neutral=r["location"] == "Neutral", div=r["div_game"] == "1", dome=r["roof"] in ("dome", "closed"), qh=r["home_qb_id"], qa=r["away_qb_id"],
            qhn=r["home_qb_name"], qan=r["away_qb_name"], line=num(r["spread_line"], None), tl=num(r["total_line"], None)))
    out.sort(key=lambda g: (g["d"], g["id"]))
    return out

class QB:
    """쿼터백 가치: 플레이당 EPA(최근 비중 높음)를 표본 크기에 맞게 보정 → 경기당 점수"""
    def __init__(self, st=None): self.st = st or {}
    def v(self, i): n, e = self.st.get(i, (0, 0))[:2]; return QB_PLAYS*(e + QB_PR*QB_P0)/(n + QB_PR)
    def add(self, i, pl, epa, name):
        n, e = self.st.get(i, (0, 0))[:2]; k = .5**(pl/QB_H); self.st[i] = [n*k + pl, e*k + max(-25, min(25, epa)), name]
def qb_games(y, must=True):
    o = {}
    for r in rows(f"{REL}/stats_player/stats_player_week_{y}.csv", must):
        att = num(r["attempts"])
        if r["position"] != "QB" and att < 10: continue
        pl = att + num(r["sacks_suffered"]) + num(r["carries"])
        if pl > 0: o.setdefault(r["game_id"], []).append((r["player_id"], pl, num(r["passing_epa"]) + num(r["rushing_epa"]), r["player_display_name"]))
    return o
def snaps(y, must=True):
    o = {}
    for r in rows(f"{REL}/snap_counts/snap_counts_{y}.csv", must):
        g = GRP.get(r["position"])
        if g: o.setdefault((r["game_id"], tm(r["team"])), {})[r["pfr_player_id"]] = (g, num(r["offense_pct"]) + num(r["defense_pct"]), r["player"], r["position"])
    return o

class Model:
    def __init__(self, G, base=None, first=2009):
        """base: 미리 계산한 과거 상태(data/nfl_base.json). first: 직접 계산을 시작할 시즌"""
        self.G = G; self.adj = dict(base["adj"]) if base else {}; self.qb = QB({k: v for k, v in base["qb"].items()} if base else None)
        self.hist = {}; self.season = None; cur = max(g["s"] for g in G if g["st"] == 3)
        for y in range(first, cur + 1):
            Q, S = qb_games(y), snaps(y, False) if y >= 2012 else {}
            days = {}
            for g in G:
                if g["s"] == y and g["st"] == 3: days.setdefault(g["d"], []).append(g)
            self.hist = {}; self.season = y
            for d in sorted(days):
                for g in days[d]:
                    A = {t: self.absent(t, S.get((g["id"], t))) for t in (g["h"], g["a"])}
                    self.adj[g["id"]] = round(self.fixed(g) + C_QB*(self.qb.v(g["qh"]) - self.qb.v(g["qa"])) + A[g["h"]] - A[g["a"]], 3)
                for g in days[d]:
                    for q in Q.get(g["id"], []): self.qb.add(*q)
                    for t in (g["h"], g["a"]):
                        if (g["id"], t) in S: self.hist.setdefault(t, []).append(S[(g["id"], t)])
    def fixed(self, g): return 0 if g["neutral"] else C_HOME
    def usual(self, t):
        H = self.hist.get(t, [])[-8:]; o = {}
        if len(H) < 2: return o
        for h in H:
            for p, (gr, v, n, pos) in h.items(): o.setdefault(p, [gr, 0, n, pos])[1] += v/len(H)
        return {p: x for p, x in o.items() if x[1] >= .15}
    def absent(self, t, played):
        return 0 if played is None else sum(C_ABS[x[0]]*x[1] for p, x in self.usual(t).items() if p not in played)
    def ratings(self, d):
        H = [g for g in self.G if g["st"] == 3 and g["d"] < d and (d-g["d"]).days < WINDOW and g["id"] in self.adj]
        T = sorted({g["h"] for g in H}); ix = {t: i for i, t in enumerate(T)}; X = np.zeros((len(H), len(T)))
        for i, g in enumerate(H): X[i, ix[g["h"]]] = 1; X[i, ix[g["a"]]] = -1
        w = np.array([.5**((d-g["d"]).days/HALF) for g in H]); I = RIDGE*np.eye(len(T)); Z = abs(X)
        y = np.array([max(-28, min(28, g["hs"]-g["as_"])) - self.adj[g["id"]] for g in H]); P = np.array([g["hs"]+g["as_"] for g in H], float)
        mu = (w*P).sum()/w.sum()
        r = np.linalg.solve(X.T@(w[:, None]*X)+I, X.T@(w*y)); q = np.linalg.solve(Z.T@(w[:, None]*Z)+I, Z.T@(w*(P-mu)))
        s = max(g["s"] for g in H); res = [(g, float(e)) for g, e in zip(H, y - X@r) if g["s"] == s]
        return {t: (r[i], q[i]) for t, i in ix.items()}, mu, res

class Status:
    def __init__(self, y):
        self.inj = {}; self.weeks = {}
        for r in rows(f"{REL}/injuries/injuries_{y}.csv", False):
            t, w = tm(r["team"]), int(r["week"]); self.weeks.setdefault(t, set()).add(w)
            self.inj.setdefault((t, w), []).append(r)
        R = rows(f"{REL}/weekly_rosters/roster_weekly_{y}.csv", False); self.now = {}
        for r in R:
            i = r["gsis_id"] or r["full_name"]
            if i not in self.now or int(r["week"]) >= self.now[i][0]: self.now[i] = (int(r["week"]), tm(r["team"]), r)
        self.pfr = {r["pfr_id"]: x for x in self.now.values() for r in [x[2]] if r["pfr_id"]}
        self.nm = {}
        for x in self.now.values(): self.nm.setdefault(key(x[2]["full_name"]), []).append(x)
    def team(self, t, w):
        """이번 주 상태: 선수키 → (상태, 사유). 최종 상태가 하나도 없으면 confirmed=False"""
        L = self.inj.get((t, w), []); final = any(r["report_status"] not in ("", "NA") for r in L)
        use = L
        if not final:
            prev = max((x for x in self.weeks.get(t, ()) if x < w), default=None)
            ids = {r["gsis_id"] for r in L}
            use = L + [r for r in self.inj.get((t, prev), []) if r["report_status"] == "Out" and r["gsis_id"] not in ids] if prev else L
        o = {}
        for r in use:
            s = r["report_status"]; s = "" if s == "NA" else s; why = r["report_primary_injury"] or r["practice_primary_injury"]
            if s or not final: o[key(r["full_name"])] = (s or ("연습 불참" if r["practice_status"].startswith("Did Not") else ""), "" if why == "NA" else why, r["gsis_id"])
        return o, final
    def avail(self, t, pid, name, st):
        """(출전 확률, 표시 상태, 사유)"""
        x = self.pfr.get(pid) or next((z for z in self.nm.get(key(name), []) if z[1] == t), None) or (self.nm.get(key(name)) or [None])[0]
        if x and x[1] != t: return 0, "이적", ""
        if x and x[2]["status"] in GONE: return 0, "부상자 명단(IR) 등" if x[2]["status"] == "RES" else "팀 이탈", ""
        s, why, _ = st.get(key(name), ("", "", ""))
        return (AVAIL[s], s, why) if s in AVAIL else (.64, s, why) if s else (1, "", "")

def predict(M, S, g, cache):
    if g["d"] not in cache: cache[g["d"]] = M.ratings(g["d"])
    R, mu, res = cache[g["d"]]; o = {}
    for k, t, q, qn in (("H", g["h"], g["qh"], g["qhn"]), ("A", g["a"], g["qa"], g["qan"])):
        st, final = S.team(t, g["w"]); show = []; ab = 0
        for p, (gr, v, n, pos) in M.usual(t).items():
            a, s, why = S.avail(t, p, n, st)
            if a < 1: ab += (1-a)*C_ABS[gr]*v; show.append(dict(n=n, pos=pos, s=s, why=why, imp=round(-C_ABS[gr]*v, 1), min=round(min(v, 1)*100)))
        show.sort(key=lambda x: -x["imp"])
        Q = {x[2]["gsis_id"]: x[2]["full_name"] for x in S.now.values() if x[1] == t and x[2]["position"] == "QB" and x[2]["status"] not in GONE and x[2]["gsis_id"]}
        note = ""; q = "" if q == "NA" else q
        out = lambda i: final and st.get(key(Q.get(i, "")), ("",))[0] in ("Out", "Doubtful")   # 최종 명단이 나온 뒤에만 교체
        if not q or (Q and q not in Q) or out(q):
            alt = sorted((i for i in Q if not out(i)), key=lambda i: -M.qb.st.get(i, (0,))[0])
            if alt: note = f"{qn or '선발 미정'} → 기록이 가장 많은 {Q[alt[0]]}로 가정"; q = alt[0]
        if q and q not in Q: Q[q] = qn
        if not final and st.get(key(Q.get(q, "")), ("",))[0] in ("Out", "Doubtful"): note = "지난주 결장. 이번 주 출전 여부를 확인하세요."
        o[k] = dict(ab=ab, show=show, final=final, q=q, note=note, opts=sorted(([i, n, round(M.qb.v(i), 2)] for i, n in Q.items()), key=lambda x: (x[0] != q, -x[2])), qs="" if note.startswith("지난주") else st.get(key(Q.get(q, "")), ("",))[0])
    r = C_RATE*(R[g["h"]][0]-R[g["a"]][0]); f = M.fixed(g); qd = C_QB*(M.qb.v(o["H"]["q"])-M.qb.v(o["A"]["q"])); ab = o["H"]["ab"]-o["A"]["ab"]
    T = T0 + T1*(mu + R[g["h"]][1] + R[g["a"]][1]) + T_DOME*g["dome"]
    cal = {}
    for x in M.G:
        if x["s"] == g["s"] and x["d"] < g["d"]:
            for t in (x["h"], x["a"]): cal.setdefault(t, []).append((x["d"], x["h"]))
    x, ext = extra.build("NFL", g, [z for z in res if z[0]["s"] == g["s"]], cal)
    p = dict(x=x, margin=round(r+f+qd+ab+ext, 2), total=round(T, 1), rate=round(r, 2), home=f, qb=round(qd, 2), line=round(ab, 2), us=g["line"], ut=g["tl"])
    for k in "HA": p.update({"inj"+k: o[k]["show"], "est"+k: not o[k]["final"], "q"+k: o[k]["q"], "o"+k: o[k]["opts"], "n"+k: o[k]["note"], "qs"+k: o[k]["qs"]})
    return p

def context(G, g):
    P = [x for x in G if x["st"] == 3 and x["s"] == g["s"] and x["d"] < g["d"]]
    def rec(t):
        X = [x for x in P if t in (x["h"], x["a"])]
        def f(Z):
            m = [(x["hs"]-x["as_"])*(1 if x["h"] == t else -1) for x in Z]; w, l = sum(i > 0 for i in m), sum(i < 0 for i in m)
            return f"{w}승 {l}패" + (f" {len(m)-w-l}무" if len(m)-w-l else "")
        L = [x["d"] for x in G if x["s"] == g["s"] and x["d"] < g["d"] and t in (x["h"], x["a"])]
        return dict(all=f(X), l10=f(X[-5:]), home=f([x for x in X if x["h"] == t]), away=f([x for x in X if x["a"] == t]), rest=(g["d"]-L[-1]).days if L else None)
    return dict(H=rec(g["h"]), A=rec(g["a"]), h2h=[dict(d=str(x["d"]), h=x["h"], a=x["a"], hs=x["hs"], as_=x["as_"]) for x in P if {x["h"], x["a"]} == {g["h"], g["a"]}])

def main():
    G = games(); base = load("data/nfl_base.json", None); preds = load("data/nfl_preds.json", {}); warn = []
    M = Model(G, base, base["season"]+1 if base else 2009); up = [g for g in G if g["st"] == 1 and NOW < g["t"] < NOW + timedelta(days=8)]
    S = Status(up[0]["s"] if up else M.season); cache = {}
    if not S.now: warn.append("선수단 자료를 받지 못해 부상자 명단(IR)을 반영하지 못했습니다.")
    for g in up: preds[g["id"]] = predict(M, S, g, cache)
    byid = {g["id"]: g for g in G}; seas = max(g["s"] for g in G if g["st"] == 3); log = []; out = []
    for i, p in preds.items():
        g = byid.get(i)
        if g and g["st"] == 3:
            p["res"] = [g["hs"], g["as_"]]
            for k in ("oH", "oA", "x"): p.pop(k, None)
            if g["s"] == seas: log.append(dict(d=str(g["d"]), h=g["h"], a=g["a"], m=p["margin"], T=p["total"], r=p["res"], us=p.get("us")))
    for g in G:
        if NOW - timedelta(hours=30) < g["t"] < NOW + timedelta(days=8):
            out.append(dict(id=g["id"], d=str(g["d"]), t=g["t"].astimezone(timezone.utc).isoformat(), tbd=False, h=g["h"], a=g["a"], st=g["st"], hs=g["hs"], as_=g["as_"], neutral=g["neutral"], w=g["w"], p=preds.get(g["id"]), c=context(G, g)))
    save("data/nfl_preds.json", preds); log.sort(key=lambda x: x["d"], reverse=True)
    js = "window.NFL=" + json.dumps(dict(updated=NOW.isoformat(), warn=warn, sd=[SD_MARGIN, SD_TOTAL], cq=C_QB, games=out, log=log), ensure_ascii=False).replace("</", "<\\/") + ";"
    for p in ("data/nfl_last.js", "site/data_nfl.js"):
        with open(os.path.join(ROOT, p), "w", encoding="utf-8") as f: f.write(js)
    print(f"NFL 완료: 예측 {len(up)}경기")
    return M

if __name__ == "__main__":
    try: main()
    except Exception as e:
        last = os.path.join(ROOT, "data/nfl_last.js")
        if os.path.exists(last): open(os.path.join(ROOT, "site/data_nfl.js"), "w", encoding="utf-8").write(open(last, encoding="utf-8").read())
        print("\n[실패] NFL 갱신에 실패해 이전 자료를 유지합니다:", repr(e)); sys.exit(1)
