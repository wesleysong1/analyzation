# -*- coding: utf-8 -*-
"""추가 지표(최근 경기력, 일정, 이동거리, 상대전적 등) 계산. NBA·NFL 공용. 점수 효과는 COEF에 있음"""
from math import radians, sin, cos, asin, sqrt
from datetime import timedelta

NBA_LOC = {"ATL":(33.76,-84.40),"BOS":(42.37,-71.06),"BKN":(40.68,-73.98),"CHA":(35.23,-80.84),"CHI":(41.88,-87.67),"CLE":(41.50,-81.69),
"DAL":(32.79,-96.81),"DEN":(39.75,-105.01),"DET":(42.34,-83.06),"GSW":(37.77,-122.39),"HOU":(29.75,-95.36),"IND":(39.76,-86.16),"LAC":(33.94,-118.34),
"LAL":(34.04,-118.27),"MEM":(35.14,-90.05),"MIA":(25.78,-80.19),"MIL":(43.05,-87.92),"MIN":(44.98,-93.28),"NOP":(29.95,-90.08),"NYK":(40.75,-73.99),
"OKC":(35.46,-97.52),"ORL":(28.54,-81.38),"PHI":(39.90,-75.17),"PHX":(33.45,-112.07),"POR":(45.53,-122.67),"SAC":(38.58,-121.50),"SAS":(29.43,-98.44),
"TOR":(43.64,-79.38),"UTA":(40.77,-111.90),"WAS":(38.90,-77.02),"NJN":(40.73,-74.17),"NOH":(29.95,-90.08)}
NFL_LOC = {"ARI":(33.53,-112.26),"ATL":(33.76,-84.40),"BAL":(39.28,-76.62),"BUF":(42.77,-78.79),"CAR":(35.23,-80.85),"CHI":(41.86,-87.62),"CIN":(39.10,-84.52),
"CLE":(41.51,-81.70),"DAL":(32.75,-97.09),"DEN":(39.74,-105.02),"DET":(42.34,-83.05),"GB":(44.50,-88.06),"HOU":(29.68,-95.41),"IND":(39.76,-86.16),
"JAX":(30.32,-81.64),"KC":(39.05,-94.48),"LA":(33.95,-118.34),"LAC":(33.95,-118.34),"LV":(36.09,-115.18),"MIA":(25.96,-80.24),"MIN":(44.97,-93.26),
"NE":(42.09,-71.26),"NO":(29.95,-90.08),"NYG":(40.81,-74.07),"NYJ":(40.81,-74.07),"PHI":(39.90,-75.17),"PIT":(40.45,-80.02),"SEA":(47.60,-122.33),
"SF":(37.40,-121.97),"TB":(27.98,-82.50),"TEN":(36.17,-86.77),"WAS":(38.91,-76.86)}
KEYS = {"NBA": ["form5", "form10", "streak", "split", "h2h", "g3", "g4", "rest", "travel", "alt"],
        "NFL": ["form3", "form5", "streak", "split", "h2h", "short", "bye", "travel", "div"]}

# 홈 팀 값 - 원정 팀 값에 곱하는 점수. 과거 경기에서 잰 효과가 작고 불안정해 절반만 반영함 (NBA 2010~22년, NFL 2012~21년)
COEF = {"NBA": dict(form5=.010, form10=.0065, streak=-.025, split=.077, h2h=-.0095, g3=-.129, g4=-.072, rest=-.064, travel=-.012, alt=.56),
        "NFL": dict(form3=-.030, form5=0., streak=.042, split=-.087, h2h=.0035, short=-.15, bye=.042, travel=.005, div=-.16)}

def km(a, b):
    if not a or not b: return 0.
    la, lo, lb, lp = map(radians, (*a, *b)); h = sin((lb-la)/2)**2 + cos(la)*cos(lb)*sin((lp-lo)/2)**2
    return 12742*asin(sqrt(h))
def mean(x): return sum(x)/len(x) if x else 0.

def team(sport, t, g, past, dates):
    """past: 이 팀의 끝난 경기 [(날짜, 상대, 홈?, 득실차, 기대 대비 득실차, 경기장 팀)], dates: 이 팀의 모든 경기 [(날짜, 경기장 팀)] (이전 것만 사용)"""
    d, home, opp = g["d"], g["h"] == t, g["a"] if g["h"] == t else g["h"]
    L = NBA_LOC if sport == "NBA" else NFL_LOC; prev = [x for x in dates if x[0] < d]
    raw, res = [x[3] for x in past], [x[4] for x in past]
    sk = 0
    for m in reversed(raw):
        if m == 0 or (sk and (m > 0) != (sk > 0)): break
        sk += 1 if m > 0 else -1
    same = [x[4] for x in past if x[2] == home]
    o = dict(streak=max(-6, min(6, sk)), split=(mean(same)-mean(res))*len(same)/(len(same)+10) if same else 0.,
             h2h=mean([x[4] for x in past if x[1] == opp]), raw_streak=sk)
    gap = (d-prev[-1][0]).days if prev else 99
    trip = km(L.get(prev[-1][1]), L.get(g["h"])) if prev and gap <= 21 and not g["neutral"] else 0.
    o["travel"] = min(trip, 4500)/1000; o["km"] = round(trip); o["gap"] = gap
    for n in (3, 5, 10):
        o[f"form{n}"] = mean(res[-n:]); o[f"raw{n}"] = mean(raw[-n:]); o[f"rec{n}"] = [sum(m > 0 for m in raw[-n:]), sum(m < 0 for m in raw[-n:])]
    if sport == "NBA":
        c = lambda n: sum(1 for x in prev if (d-x[0]).days < n)
        o.update(g3=int(c(4) >= 2), g4=int(c(6) >= 3), rest=min(max(gap, 1), 4)-1, alt=int(home and t in ("DEN", "UTA") and not g["neutral"]), n7=c(7)+1)
    else: o.update(short=int(gap <= 5), bye=int(13 <= gap <= 21), div=int(home and g.get("div", False) and not g["neutral"]))
    return o
def diff(sport, H, A): return {k: H[k]-A[k] for k in KEYS[sport]}

def build(sport, g, hist, cal):
    """hist: [(경기, 기대 대비 득실차)] 올 시즌 끝난 경기, cal: {팀: [(날짜, 경기장 팀)]} → 화면용 지표와 점수 효과"""
    past = {g["h"]: [], g["a"]: []}
    for x, e in hist:
        m = x["hs"]-x["as_"]
        if x["h"] in past: past[x["h"]].append((x["d"], x["a"], True, m, e, x["h"]))
        if x["a"] in past: past[x["a"]].append((x["d"], x["h"], False, -m, -e, x["h"]))
    H, A = (team(sport, t, g, past[t], cal.get(t, [])) for t in (g["h"], g["a"])); D = diff(sport, H, A)
    c = {k: round(D[k]*COEF[sport][k], 2) for k in KEYS[sport]}
    r = lambda o: {k: (round(v, 2) if isinstance(v, float) else v) for k, v in o.items()}
    return dict(H=r(H), A=r(A), c=c), sum(D[k]*COEF[sport][k] for k in KEYS[sport])

def record(preds, games, now, days=7):
    """끝난 경기의 예측을 짧게 줄여 영구 보관하고, 화면용 지난 경기 목록을 만듦 (시즌이 바뀌어도 지우지 않음)"""
    by = {g["id"]: g for g in games}
    for i in list(preds):
        p, g = preds[i], by.get(i)
        if g and g["st"] == 3: preds[i] = dict(t=g["t"].isoformat(), h=g["h"], a=g["a"], margin=p["margin"], total=p["total"], us=p.get("us"), res=[g["hs"], g["as_"]])
        elif not g and "res" not in p: del preds[i]                      # 취소·연기로 일정에서 사라진 경기
    log = [dict(id=i, t=p["t"], h=p["h"], a=p["a"], m=p["margin"], T=p["total"], r=p["res"]) for i, p in preds.items() if "res" in p]
    log += [dict(id=g["id"], t=g["t"].isoformat(), h=g["h"], a=g["a"], m=None, T=None, r=[g["hs"], g["as_"]]) for g in games
            if g["st"] == 3 and g["id"] not in preds and now - timedelta(days=days) < g["t"]]
    return sorted(log, key=lambda x: (x["t"], x["id"]), reverse=True)
