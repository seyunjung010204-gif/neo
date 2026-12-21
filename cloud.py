"""온라인 엔진: 인터넷 감지 + 실시간 정보(시각·위치·날씨) + 구독 중인 세 AI(Claude·ChatGPT·Gemini) 호출.

세 AI는 각 회사의 공식 명령줄 도구를 구독 계정으로 로그인해 쓴다 (API 요금 없음, 구독 사용량에서 차감).
  Claude  → claude  (Claude Code, claude.ai 로그인)
  ChatGPT → codex   (ChatGPT 앱에 들어 있는 Codex CLI, ChatGPT 로그인)
  Gemini  → agy     (Google Antigravity CLI, Google 계정 로그인)
"""
import json, os, re, shutil, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
import contextvars
from pathlib import Path

HOME = Path.home()
import osutil as _ou
SETTINGS = _ou.DATA / "settings.json"


def _find(name, *extra):
    for p in [shutil.which(name), *extra]:
        if p and os.path.exists(p):
            return p
    return None


import providers, osutil

BIN = {w: providers.bin_of(w) for w in ("claude", "codex", "gemini")}
BIN["liner"] = "api"


def _models(who):
    return [(m, n) for m, n, _ in providers.models_for(who)]


class _Models(dict):      # 예전 코드(MODELS[who])와 호환: 요금제에 맞는 목록을 그때그때 돌려준다
    def __getitem__(self, who):
        return _models(who)

    def __iter__(self):
        return iter(providers.ORDER)

    def __contains__(self, who):
        return who in providers.AI


MODELS = _Models()
EFFORTS = ["low", "medium", "high", "xhigh", "max", "ultra"]
EFFORT_LABEL = {"auto": "자동", "low": "낮음", "medium": "중간", "high": "높음",
                "xhigh": "매우 높음", "max": "최대", "ultra": "울트라"}
def effort_levels(who, model=None):
    model = model or model_of(who)
    for m, _, lv in providers.models_for(who):
        if m == model:
            return [x for x in lv if x in EFFORTS or x == "none"] or ["medium"]
    return ["low", "medium", "high"]


def effort_choices():
    """화면용: {who: {model: [(값, 이름), ...]}}"""
    lab = dict(EFFORT_LABEL, none="끔")
    return {w: {m: [("auto", lab["auto"])] + [(e, lab.get(e, e)) for e in lv] for m, _, lv in providers.models_for(w)}
            for w in providers.ORDER}


# 요청 하나에만 쓰는 모델·사고 수준 (사이드 채팅·서브 에이전트 창에서 따로 고른 값). 전체 설정은 건드리지 않는다.
OV = contextvars.ContextVar("neo_override", default=None)


def model_of(who):
    m = ((OV.get() or {}).get("models") or {}).get(who) or (settings().get("models") or {}).get(who) or ""
    ms = _models(who)
    if who == "gemini":   # 예전 설정(gemini-4-hydrogen-high)도 계열로 읽는다
        m = next((f for f, _ in ms if m.startswith(f)), m)
    return m if m in [x[0] for x in ms] else (ms[0][0] if ms else "")


def effort_of(who, edit):
    """설정한 사고 정도. '자동'이면 질문은 중간, 파일 작업은 높음. 모델이 지원하지 않으면 가장 가까운 단계로."""
    e = ((OV.get() or {}).get("effort") or {}).get(who) or (settings().get("effort") or {}).get(who)
    lv = [x for x in effort_levels(who) if x in EFFORTS] or ["medium"]
    if e not in lv:
        want = e if e in EFFORTS else ("high" if edit else "medium")
        e = min(lv, key=lambda x: abs(EFFORTS.index(x) - EFFORTS.index(want)))
    return e


def gemini_model(edit):
    return f"{model_of('gemini')}-{effort_of('gemini', edit)}"


NAMES = {"claude": "Claude", "codex": "ChatGPT", "gemini": "Gemini", "liner": "Liner"}
STRENGTH = {
    "claude": "깊은 추론, 글쓰기, 코드 수정·문서 파일(PPT/PDF/Word) 작업",
    "codex": "최신 웹 검색, 코드 실행, 이미지 생성",
    "gemini": "Google 검색 기반 최신 정보, 긴 자료 요약, 다양한 관점",
    "liner": "출처가 달린 검색형 답변, 자료 조사",
}


def settings():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


# ------------------------------------------------------------------ 인터넷 연결 감지
_net = {"t": 0.0, "ok": False}


def online(max_age=20):
    """인터넷에 실제로 나갈 수 있는지 (20초 캐시). 와이파이만 잡히고 인터넷이 안 되는 경우도 걸러낸다."""
    if (SETTINGS.parent / ".force_offline").exists():   # 설정의 '오프라인으로만 쓰기' (테스트에도 사용)
        return False
    if time.time() - _net["t"] < max_age:
        return _net["ok"]
    ok = False
    for url in ("https://www.google.com/generate_204", "https://captive.apple.com/hotspot-detect.html", "https://1.1.1.1/"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=2.5 if max_age else 5) as r:
                ok = r.status in (200, 204)
                if ok:
                    break
        except Exception:
            continue
    _net.update(t=time.time(), ok=ok)
    return ok


# ------------------------------------------------------------------ 실시간 정보
_cache = {}


def _get_json(url, timeout=4):
    req = urllib.request.Request(url, headers={"User-Agent": "Studio/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


DEVICE_LOC = SETTINGS.parent / ".device_location.json"


def device_location(max_age=12 * 3600):
    try:
        d = json.loads(DEVICE_LOC.read_text(encoding="utf-8", errors="replace"))
        if time.time() - d.get("t", 0) < max_age and d.get("lat") is not None:
            name = " ".join(x for x in (d.get("city"), d.get("district")) if x) or "현재 위치"
            return {"city": name, "region": d.get("region", ""), "country": d.get("country", ""),
                    "lat": d["lat"], "lon": d["lon"], "src": "기기 위치"}
    except Exception:
        pass
    return None


def location():
    """위치. 설정에 도시를 적었으면 그걸, 없으면 맥의 위치 서비스, 그것도 없으면 IP 기준(부정확할 수 있음)."""
    c = _cache.get("loc")
    if c and time.time() - c[0] < 1800:
        return c[1]
    loc = None
    city = settings().get("city")
    try:
        if city:
            g = _get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=ko&name=" + urllib.parse.quote(city))
            r = (g.get("results") or [None])[0]
            if r:
                loc = {"city": r["name"], "region": r.get("admin1", ""), "country": r.get("country", ""),
                       "lat": r["latitude"], "lon": r["longitude"], "src": "설정"}
        if not loc:   # 맥의 위치 서비스(와이파이 기반, 동네 수준) — NEO 앱이 알려준 값
            d = device_location()
            if d:
                loc = d
        if not loc:
            j = _get_json("https://ipapi.co/json/")
            if j.get("latitude"):
                loc = {"city": j.get("city", ""), "region": j.get("region", ""), "country": j.get("country_name", ""),
                       "lat": j["latitude"], "lon": j["longitude"], "src": "IP 기준"}
    except Exception:
        loc = None
    if loc:
        _cache["loc"] = (time.time(), loc)
    return loc


WMO = {0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개", 51: "약한 이슬비", 53: "이슬비",
       55: "강한 이슬비", 61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비", 71: "약한 눈", 73: "눈",
       75: "강한 눈", 77: "싸락눈", 80: "소나기", 81: "소나기", 82: "강한 소나기", 85: "눈 소나기", 86: "눈 소나기",
       95: "뇌우", 96: "우박 동반 뇌우", 99: "우박 동반 뇌우"}


def weather(loc, wait=False):
    """질문을 기다리게 하지 않는다: 저장된 날씨를 바로 쓰고, 오래됐으면 뒤에서 새로 받아 둔다."""
    c = _cache.get("wx")
    if c and time.time() - c[0] < 600:
        return c[1]
    if not wait:
        if not _cache.get("wx_busy"):
            _cache["wx_busy"] = True
            threading.Thread(target=lambda: (weather(loc, wait=True), _cache.pop("wx_busy", None)), daemon=True).start()
        return c[1] if c else None
    try:
        j = _get_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto"
                      "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m"
                      "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code&forecast_days=3"
                      % (loc["lat"], loc["lon"]))
        cur, d = j["current"], j["daily"]
        days = []
        for i, lab in enumerate(["오늘", "내일", "모레"]):
            days.append(f"{lab} {WMO.get(d['weather_code'][i], '')} {d['temperature_2m_min'][i]:.0f}~{d['temperature_2m_max'][i]:.0f}℃"
                        f" 강수확률 {d['precipitation_probability_max'][i] or 0}%")
        s = (f"지금 {WMO.get(cur['weather_code'], '')} {cur['temperature_2m']:.1f}℃(체감 {cur['apparent_temperature']:.0f}℃), "
             f"습도 {cur['relative_humidity_2m']}%, 바람 {cur['wind_speed_10m']:.0f}km/h · " + " / ".join(days) + " (Open-Meteo)")
    except Exception:
        s = None
    _cache["wx"] = (time.time(), s)
    return s


def _wx_kind(code):
    if code in (0, 1):
        return "clear"
    if code in (2, 3):
        return "cloud"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    if code >= 51:
        return "rain"
    return "cloud"


def weather_card(wait=False):
    """홈 화면용 오늘 날씨 (기온·하늘·비/눈·바람 + 예보로 본 주의 신호). 기다리지 않는다."""
    c = _cache.get("wxc")
    if c and time.time() - c[0] < 900:
        return c[1]
    if not wait:
        if not _cache.get("wxc_busy"):
            _cache["wxc_busy"] = True
            threading.Thread(target=lambda: (weather_card(True), _cache.pop("wxc_busy", None)), daemon=True).start()
        return c[1] if c else None
    out = None
    try:
        loc = location()
        if loc:
            j = _get_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto&wind_speed_unit=ms"
                          "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day"
                          "&daily=weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,precipitation_sum,"
                          "snowfall_sum,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max&forecast_days=1"
                          % (loc["lat"], loc["lon"]))
            cur, d = j["current"], {k: (v[0] if isinstance(v, list) else v) for k, v in j["daily"].items()}
            code = d.get("weather_code") if d.get("weather_code") is not None else cur["weather_code"]
            rain, snow = d.get("precipitation_sum") or 0, d.get("snowfall_sum") or 0
            wind, gust = d.get("wind_speed_10m_max") or 0, d.get("wind_gusts_10m_max") or 0
            feel_max, tmin = d.get("apparent_temperature_max") or -99, d.get("temperature_2m_min") or 99
            alerts = []          # 기상청 특보 기준을 예보값에 대어 본 '주의 신호' (공식 특보 아님)
            if gust >= 25 or wind >= 21:
                alerts.append({"k": "typhoon", "t": "태풍급 강풍", "lv": 2})
            elif wind >= 14 or gust >= 20:
                alerts.append({"k": "wind", "t": "강풍", "lv": 1})
            elif wind >= 9 or gust >= 14:
                alerts.append({"k": "wind", "t": "바람 강함", "lv": 0})
            if snow >= 20:
                alerts.append({"k": "snow", "t": "폭설", "lv": 2})
            elif snow >= 5:
                alerts.append({"k": "snow", "t": "많은 눈", "lv": 1})
            elif snow > 0:
                alerts.append({"k": "snow", "t": "눈", "lv": 0})
            if rain - snow * 0.7 >= 80:
                alerts.append({"k": "rain", "t": "호우", "lv": 2})
            elif rain - snow * 0.7 >= 30:
                alerts.append({"k": "rain", "t": "많은 비", "lv": 1})
            if feel_max >= 35:
                alerts.append({"k": "heat", "t": "폭염", "lv": 2})
            elif feel_max >= 33:
                alerts.append({"k": "heat", "t": "더위 주의", "lv": 1})
            if tmin <= -15:
                alerts.append({"k": "cold", "t": "한파", "lv": 2})
            elif tmin <= -12:
                alerts.append({"k": "cold", "t": "추위 주의", "lv": 1})
            out = {"place": loc.get("city") or loc.get("region") or "", "src": loc.get("src", ""),
                   "temp": round(cur["temperature_2m"]), "feel": round(cur["apparent_temperature"]),
                   "label": WMO.get(code, ""), "kind": _wx_kind(code), "day": bool(cur.get("is_day", 1)),
                   "min": round(d.get("temperature_2m_min") or 0), "max": round(d.get("temperature_2m_max") or 0),
                   "pop": d.get("precipitation_probability_max") or 0, "rain": round(rain, 1), "snow": round(snow, 1),
                   "wind": round(wind, 1), "gust": round(gust, 1), "alerts": alerts, "t": int(time.time())}
    except Exception:
        out = None
    _cache["wxc"] = (time.time(), out)
    return out


# ------------------------------------------------------------------ 네이버 지도
_GEO = {}


_SH = {"t": 0, "v": {}}


def shared_status(fresh=False):
    """관리자가 공유한 키 상태 (값은 받지 않는다) → {naver_map, naver_search, tmap, admin} / 로그인 안 했으면 {}"""
    # 받은 상태는 10분, 못 받았으면(로그인 전·연결 실패) 20초만 기억한다 — 로그인하자마자 바로 쓰이게
    if not fresh and time.time() - _SH["t"] < (600 if _SH["v"] else 20):
        return _SH["v"]
    v = {}
    try:
        import account
        t = account.token()
        if t:
            v = account._req("POST", "/functions/v1/neo-keys", {"action": "status"}, token=t, timeout=8) or {}
    except Exception:
        v = _SH["v"] if time.time() - _SH["t"] < 3600 else {}
    _SH.update(t=time.time(), v=v)
    return v


def _shared(action, params, timeout=12):
    """관리자 키로 대신 호출 (NEO 회원 로그인 필요). → (상태 코드, JSON) / 실패면 (0, None)"""
    try:
        import account
        t = account.token()
        if not t:
            return 0, None
        url, key = account.conf()
        req = urllib.request.Request(url + "/functions/v1/neo-keys", method="POST",
                                     data=json.dumps({"action": action, "params": params}).encode(),
                                     headers={"apikey": key, "Authorization": f"Bearer {t}", "Content-Type": "application/json"})
        try:
            return 200, json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except Exception:
                return e.code, {}
    except Exception:
        return 0, None


def shared_push():
    """관리자 컴퓨터: 설정에 넣은 네이버·TMAP 키를 회원 서버(관리자만 쓰기 가능)에 올려 친구들도 쓰게 한다."""
    st = settings()
    ks = {n: st.get(n) or {} for n in ("naver_map", "naver_search", "tmap")}
    try:
        import account
        t = account.token()
        if not t:
            return False
        account._req("POST", "/functions/v1/neo-keys", {"action": "set", "keys": {
            "naver_map": {"id": (ks["naver_map"].get("id") or "").strip(), "secret": (ks["naver_map"].get("secret") or "").strip()},
            "naver_search": {"id": (ks["naver_search"].get("id") or "").strip(), "secret": (ks["naver_search"].get("secret") or "").strip()},
            "tmap": {"key": (ks["tmap"].get("key") or "").strip(), "daily": tmap_conf()[1]}}}, token=t, timeout=10)
        shared_status(fresh=True)
        return True
    except Exception:
        return False


def shared_autopush():
    """관리자가 로그인해 있고 이 컴퓨터에 키가 있는데 서버에 없으면 한 번 올린다."""
    v = shared_status()
    if not v.get("admin"):
        return
    st = settings()
    mine = {"naver_map": bool((st.get("naver_map") or {}).get("secret")), "naver_search": bool((st.get("naver_search") or {}).get("secret")),
            "tmap": bool((st.get("tmap") or {}).get("key"))}
    if any(mine[n] and not v.get(n) for n in mine):
        shared_push()


def naver_ok():
    return bool(_naver_hdr() or shared_status().get("naver_map") or shared_status().get("naver_search"))


def naver_keys():
    n = settings().get("naver_map") or {}
    return (n.get("id") or "").strip(), (n.get("secret") or "").strip()


def naver_geocode_loose(address):
    """주소가 애매해도(괄호·'부근'·'인근' 등) 정리해서 찾고, 안 되면 뒤에서부터 줄여 가며 동네 수준이라도 찾는다.
    → (lat, lon, 정확도: 'exact' | 'approx') 또는 None"""
    a = re.sub(r"\(.*?\)|\[.*?\]", " ", str(address or ""))
    a = re.sub(r"(부근|인근|근처|일대|주변|앞|맞은편|건너편)\b", " ", a)
    a = re.sub(r"\s+", " ", a).strip(" ,·")
    if not a:
        return None
    toks = a.split()
    for n in range(len(toks), 1, -1):
        c = naver_geocode(" ".join(toks[:n]))
        if c:
            return (c[0], c[1], "exact" if n == len(toks) else "approx")
    return None


def naver_geocode(query):
    """주소 → (lat, lon). 네이버 클라우드 Maps Geocoding (Client ID·Secret 필요)."""
    kid, sec = naver_keys()
    if not query:
        return None
    if query in _GEO:
        return _GEO[query]
    res = None
    if not (kid and sec):
        if not shared_status().get("naver_map"):
            return None
        code, j = _shared("geocode", {"query": query}, 8)
        a = ((j or {}).get("addresses") or [None])[0] if code == 200 else None
        res = (float(a["y"]), float(a["x"])) if a else None
        if code == 200:
            _GEO[query] = res
        return res
    for host in ("https://maps.apigw.ntruss.com", "https://naveropenapi.apigw.ntruss.com"):
        try:
            req = urllib.request.Request(host + "/map-geocode/v2/geocode?query=" + urllib.parse.quote(query),
                                         headers={"x-ncp-apigw-api-key-id": kid, "x-ncp-apigw-api-key": sec,
                                                  "Accept": "application/json"})
            j = json.loads(urllib.request.urlopen(req, timeout=6).read())
            a = (j.get("addresses") or [None])[0]
            if a:
                res = (float(a["y"]), float(a["x"]))
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                res = None
                continue
            break
        except Exception:
            break
    _GEO[query] = res
    return res


def _naver_hdr(kind="maps"):
    if kind == "search":
        n = settings().get("naver_search") or {}
        kid, sec = (n.get("id") or "").strip(), (n.get("secret") or "").strip()
        if kid and sec:
            return {"x-ncp-apigw-api-key-id": kid, "x-ncp-apigw-api-key": sec}
    kid, sec = naver_keys()
    return {"x-ncp-apigw-api-key-id": kid, "x-ncp-apigw-api-key": sec} if kid and sec else None


_LOCAL = {}


def naver_local(query, n=5, sort="random"):
    """네이버 지역 검색 (NAVER API HUB). → [{name, category, address, roadAddress, lat, lon, link}] / 키 없거나 실패면 []"""
    h = _naver_hdr("search")
    q = (query or "").strip()
    if not q or not (h or shared_status().get("naver_search")):
        return []
    key = (q, n, sort)
    if key in _LOCAL and time.time() - _LOCAL[key][0] < 1800:
        return _LOCAL[key][1]
    out = []
    try:
        if h:
            u = "https://naverapihub.apigw.ntruss.com/search/v1/local?" + urllib.parse.urlencode({"query": q, "display": min(n, 5), "sort": sort})
            j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=8).read())
        else:
            code, j = _shared("local", {"query": q, "display": min(n, 5), "sort": sort}, 10)
            if code != 200:
                return []
        for it in j.get("items", []):
            try:
                x, y = float(it.get("mapx")), float(it.get("mapy"))
                if abs(x) > 1000:
                    x, y = x / 1e7, y / 1e7
            except (TypeError, ValueError):
                x = y = None
            out.append({"name": re.sub(r"<[^>]+>", "", it.get("title", "")), "category": it.get("category", ""),
                        "address": it.get("address", ""), "roadAddress": it.get("roadAddress", ""),
                        "lat": y, "lon": x, "link": it.get("link", "")})
    except Exception:
        out = []
    _LOCAL[key] = (time.time(), out)
    return out


def naver_route(start, goal, option="traoptimal"):
    """자동차 길찾기 (Directions 5). start/goal = (lat, lon). → {distance_m, minutes, toll, taxi, fuel, path[[lat,lon]...]} / None"""
    h = _naver_hdr()
    if not h and not shared_status().get("naver_map"):
        return None
    try:
        if not h:
            code, j = _shared("driving", {"sx": start[1], "sy": start[0], "gx": goal[1], "gy": goal[0], "option": option})
            if code == 429:
                return {"error": "오늘 공용 길찾기 사용량을 다 썼어요"}
            if code != 200 or not j:
                return {"error": "길찾기 서버에 연결하지 못했어요"}
            return _route_out(j, option)
        u = ("https://maps.apigw.ntruss.com/map-direction/v1/driving?start=%f,%f&goal=%f,%f&option=%s"
             % (start[1], start[0], goal[1], goal[0], option))
        j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=10).read())
        return _route_out(j, option)
    except Exception as e:
        return {"error": str(e)[:200]}


def _route_out(j, option):
    try:
        if j.get("code") != 0:
            return {"error": j.get("message", "경로를 찾지 못했습니다")}
        r = j["route"][option][0]
        sm, path = r["summary"], r.get("path") or []
        step = max(1, len(path) // 400)
        return {"distance_m": sm.get("distance"), "minutes": round((sm.get("duration") or 0) / 60000),
                "toll": sm.get("tollFare"), "taxi": sm.get("taxiFare"), "fuel": sm.get("fuelPrice"),
                "path": [[p[1], p[0]] for p in path[::step]] + ([[path[-1][1], path[-1][0]]] if path else [])}
    except Exception as e:
        return {"error": str(e)[:200]}


def naver_dir_link(a, b, mode="transit"):
    """네이버 지도 웹 길찾기 링크 (a/b = {name, lat, lon}). mode: car·transit·bike·walk"""
    pt = {"car": 0, "transit": 1, "bike": 2, "walk": 3}.get(mode, 1)
    return ("https://map.naver.com/index.nhn?" + urllib.parse.urlencode({
        "slng": a["lon"], "slat": a["lat"], "stext": a.get("name", "출발"),
        "elng": b["lon"], "elat": b["lat"], "etext": b.get("name", "도착"), "menu": "route", "pathType": pt}))


# ------------------------------------------------------------------ TMAP 대중교통 (SK Open API · 하루 사용량이 적어서 아껴 쓴다)
TMAP_USE = SETTINGS.parent / ".tmap_usage.json"
_TRANSIT = {}
TRANSIT_WORDS = re.compile(r"대중교통|버스|지하철|전철|기차|광역|환승|타고\s*가|뭐\s*타")


def tmap_conf():
    t = settings().get("tmap") or {}
    try:
        daily = max(1, int(t.get("daily") or 10))
    except (TypeError, ValueError):
        daily = 10
    return (t.get("key") or "").strip(), daily


def tmap_used():
    try:
        u = json.loads(TMAP_USE.read_text(encoding="utf-8", errors="replace"))
        return u["n"] if u.get("d") == time.strftime("%Y-%m-%d") else 0
    except Exception:
        return 0


def _tmap_count():
    n = tmap_used() + 1
    TMAP_USE.write_text(json.dumps({"d": time.strftime("%Y-%m-%d"), "n": n}), encoding="utf-8")
    return n


def _linestring(s):
    pts = []
    for pair in (s or "").split():
        try:
            x, y = pair.split(",")
            pts.append([float(y), float(x)])
        except ValueError:
            pass
    return pts


def tmap_transit(start, goal):
    """대중교통 길찾기. start/goal = (lat, lon). 30분 캐시 · 하루 한도를 넘기면 부르지 않는다.
    → {"plans": [{minutes, walk_min, transfers, fare, distance_m, legs:[{mode, route, from, to, minutes, stops, color, path}]}]}
      또는 {"error": ..., "limit": bool}"""
    key, daily = tmap_conf()
    shared = not key
    if shared and not shared_status().get("tmap"):
        return {"error": "TMAP 키가 없습니다", "nokey": True}
    ck = (round(start[0], 4), round(start[1], 4), round(goal[0], 4), round(goal[1], 4))
    if ck in _TRANSIT and time.time() - _TRANSIT[ck][0] < 1800:
        return dict(_TRANSIT[ck][1], cached=True)
    if shared:
        code, j = _shared("transit", {"sx": start[1], "sy": start[0], "gx": goal[1], "gy": goal[0]}, 15)
        if code == 429:
            return {"error": "오늘 공용 TMAP 대중교통 사용량을 다 썼어요", "limit": True}
        if code != 200 or j is None:
            return {"error": f"TMAP 연결 실패 ({code})"}
        return _transit_out(j, ck)
    if tmap_used() >= daily:
        return {"error": f"오늘 TMAP 대중교통 사용량({daily}회)을 다 썼습니다", "limit": True}
    body = {"startX": str(start[1]), "startY": str(start[0]), "endX": str(goal[1]), "endY": str(goal[0]),
            "count": 3, "lang": 0, "format": "json"}
    _tmap_count()
    try:
        req = urllib.request.Request("https://apis.openapi.sk.com/transit/routes", data=json.dumps(body).encode(), method="POST",
                                     headers={"appKey": key, "Content-Type": "application/json", "Accept": "application/json"})
        j = json.loads(urllib.request.urlopen(req, timeout=12).read())
    except urllib.error.HTTPError as e:
        msg = e.read()[:200].decode(errors="replace")
        return {"error": f"TMAP 오류 {e.code}: {msg}", "limit": e.code == 429}
    except Exception as e:
        return {"error": f"TMAP 연결 실패: {e}"}
    return _transit_out(j, ck)


def _transit_out(j, ck):
    if j.get("result"):   # 결과 없음 (출발·도착이 너무 가까움 등)
        return {"error": (j["result"].get("message") or "대중교통 경로가 없습니다")}
    plans = []
    for it in ((j.get("metaData") or {}).get("plan") or {}).get("itineraries", [])[:3]:
        legs = []
        for lg in it.get("legs", []):
            mode = lg.get("mode", "")
            path = _linestring((lg.get("passShape") or {}).get("linestring"))
            if not path:
                for st in lg.get("steps") or []:
                    path += _linestring(st.get("linestring"))
            if not path:
                path = [[lg["start"]["lat"], lg["start"]["lon"]], [lg["end"]["lat"], lg["end"]["lon"]]]
            psl = lg.get("passStopList") or {}
            stops = len(psl.get("stationList") or psl.get("stations") or []) - 1
            legs.append({"mode": mode, "route": lg.get("route", ""), "color": ("#" + lg["routeColor"]) if lg.get("routeColor") else "",
                         "from": (lg.get("start") or {}).get("name", ""), "to": (lg.get("end") or {}).get("name", ""),
                         "minutes": round((lg.get("sectionTime") or 0) / 60), "stops": max(stops, 0),
                         "path": path[::max(1, len(path) // 200)] + path[-1:]})
        plans.append({"minutes": round((it.get("totalTime") or 0) / 60), "walk_min": round((it.get("totalWalkTime") or 0) / 60),
                      "transfers": it.get("transferCount", 0), "distance_m": it.get("totalDistance"),
                      "fare": (((it.get("fare") or {}).get("regular") or {}).get("totalFare")), "legs": legs})
    out = {"plans": plans} if plans else {"error": "대중교통 경로가 없습니다"}
    if plans:
        _TRANSIT[ck] = (time.time(), out)
    return out


MODE_KO = {"WALK": "도보", "BUS": "버스", "SUBWAY": "지하철", "EXPRESSBUS": "고속버스", "TRAIN": "기차", "AIRPLANE": "항공",
           "FERRY": "배", "INTERCITYBUS": "시외버스"}


def transit_text(r):
    lines = []
    for i, p in enumerate(r.get("plans", [])[:3], 1):
        steps = []
        for lg in p["legs"]:
            m = MODE_KO.get(lg["mode"], lg["mode"])
            if lg["mode"] == "WALK":
                if lg["minutes"]:
                    steps.append(f"도보 {lg['minutes']}분")
            else:
                steps.append(f"{m} {lg['route']} ({lg['from']} → {lg['to']}, {lg['stops']}정거장, {lg['minutes']}분)")
        lines.append(f"{i}안: 총 {p['minutes']}분 · 환승 {p['transfers']}회 · 요금 {p['fare'] or '?'}원 · 도보 {p['walk_min']}분 — "
                     + " → ".join(steps))
    return "\n".join(lines)


PLACE_WORDS = re.compile(r"맛집|식당|카페|술집|빵집|병원|약국|은행|주차|숙소|호텔|모텔|펜션|마트|편의점|미용실|헬스|가볼\s*만한|놀\s*곳|데이트|근처|주변|어디|주소|위치|가게|매장|지점|역\b")
ROUTE_WORDS = re.compile(r"길\s*찾|가는\s*(길|법|방법)|어떻게\s*가|경로|얼마나\s*걸|몇\s*분|가려면|까지\s*(가|얼마)")
_FILL = re.compile(r"(추천|알려|찾아|보여|검색|소개)\s*(해|좀)?\s*(줘|주세요|줄래|봐)?|좀|해줘|해\s*주세요|있어\??|있나\??|어디야|어디\s*있|어때|\?|!|\.|내\s*근처|우리\s*동네|여기|근처에?|주변에?|가까운|좋은|괜찮은|맛있는|\d+\s*(곳|개|군데)")


def naver_context(text, loc):
    """한국에서 장소·길찾기 질문이면 네이버 검색·길찾기 결과를 미리 찾아 AI에게 건넨다 (정확도 ↑)."""
    t = text or ""
    if not naver_ok() or not (PLACE_WORDS.search(t) or ROUTE_WORDS.search(t)):
        return ""
    if loc and loc.get("country") and loc["country"] not in ("대한민국", "South Korea", "Korea", "KR"):
        return ""
    lines = []
    area = " ".join(x for x in ((loc or {}).get("city", "").split()[:2]) if x)
    # 길찾기 문장에서 '버스로·지하철로·차로·걸어서' 같은 수단 말은 장소 이름에서 뺀다
    tp = re.sub(r"\s*(대중교통|광역\s*버스|시내\s*버스|버스|지하철|전철|경전철|기차|KTX|SRT|택시|자동차|차|도보|자전거)\s*(으로|로|타고)?(?=\s|$|[?!.])", " ", t)
    tp = re.sub(r"\s*걸어서", " ", tp)
    tp = re.sub(r"\s+", " ", tp).strip()
    m = re.search(r"(.+?)에서\s+(.+?)(까지|으로|로)(?=\s|$|[?!.])", tp)
    dest_q = None
    if ROUTE_WORDS.search(t):
        mm = re.search(r"([\w가-힣·\s]+?)까지", tp) or re.search(r"([\w가-힣·\s]+?)(으로|로)\s*(가는|어떻게|가려면|얼마나|길)", tp)
        dest_q = (m.group(2) if m else (mm.group(1) if mm else "")).strip()
    # 1) 장소 검색
    q = _FILL.sub(" ", t)
    q = re.sub(r"\s+", " ", q).strip()
    if PLACE_WORDS.search(t) and not dest_q and q:
        near = bool(re.search(r"근처|주변|여기|우리\s*동네|가까운", t))
        qq = (area + " " + q).strip() if near and area and area not in q else q
        res = naver_local(qq, 5) or (naver_local(q, 5) if qq != q else [])
        if res:
            lines.append(f"[네이버 지역 검색 '{qq}' 결과 — 장소 이름·주소·좌표는 이것을 우선 사용한다]")
            for r in res:
                lines.append(f"- {r['name']} | {r['category']} | {r['roadAddress'] or r['address']} | lat {r['lat']}, lon {r['lon']}")
    # 2) 길찾기
    if dest_q:
        def find(name):
            hit = naver_local(name, 1) or naver_local((area + " " + name).strip(), 1)
            if hit and hit[0]["lat"]:
                return {"name": hit[0]["name"], "lat": hit[0]["lat"], "lon": hit[0]["lon"], "address": hit[0]["roadAddress"] or hit[0]["address"]}
            g = naver_geocode_loose(name)
            return {"name": name, "lat": g[0], "lon": g[1], "address": name} if g else None
        goal = find(dest_q)
        start = find(m.group(1).strip()) if m else ({"name": "현재 위치", "lat": loc["lat"], "lon": loc["lon"]} if loc else None)
        if goal and start:
            r = naver_route((start["lat"], start["lon"]), (goal["lat"], goal["lon"]))
            lines.append(f"[네이버 길찾기 — 출발 {start['name']} ({start['lat']:.6f}, {start['lon']:.6f}) → 도착 {goal['name']} ({goal['lat']:.6f}, {goal['lon']:.6f}) {goal.get('address','')}]")
            if r and not r.get("error"):
                lines.append(f"자동차: {r['distance_m']/1000:.1f}km, 약 {r['minutes']}분, 통행료 {r['toll']}원, 택시비 약 {r['taxi']}원 (실시간 교통 반영)")
            elif r:
                lines.append("자동차 경로: " + r["error"])
            transit = None
            if TRANSIT_WORDS.search(t):
                transit = tmap_transit((start["lat"], start["lon"]), (goal["lat"], goal["lon"]))
            mode = ""
            if transit and transit.get("plans"):
                lines.append("[TMAP 대중교통 길찾기 — 실제 노선 데이터, 이것을 그대로 안내한다]\n" + transit_text(transit))
                mode = ', "mode": "transit"'
            else:
                if transit and transit.get("error") and not transit.get("nokey"):
                    lines.append("대중교통 검색: " + transit["error"])
                lines.append("대중교통·도보 시간은 이 정보에 없으니 웹 검색으로 확인하거나 '네이버 지도에서 대중교통 길찾기'를 안내한다.")
            lines.append('답변 끝 지도 블록에 "route" 를 넣는다: ```map\n{"places": [도착지 등], "route": {"from": {"name": "...", "lat": .., "lon": ..}, "to": {"name": "...", "lat": .., "lon": ..}' + mode + '}}\n```')
    return "\n".join(lines)


def realtime_context(is_online=True):
    now = datetime.now()
    wd = "월화수목금토일"[now.weekday()]
    lines = [f"현재 시각: {now:%Y-%m-%d}({wd}) {now:%H:%M} ({time.strftime('%Z')})"]
    if is_online:
        loc = location()
        if loc:
            lines.append(f"사용자 위치(대략, {loc['src']}): {loc['city']} {loc['region']} {loc['country']} (위도 {loc['lat']:.2f}, 경도 {loc['lon']:.2f})")
            wx = weather(loc)
            if wx:
                lines.append(f"현재 날씨: {wx}")
        lines.append("인터넷 연결됨 — 최신 정보·뉴스·가격·일정은 반드시 웹 검색으로 확인하고 출처를 밝힌다.")
    else:
        loc = device_location(max_age=7 * 24 * 3600)
        if loc:
            lines.append(f"사용자 위치(마지막으로 확인한 {loc['src']}): {loc['city']} {loc['region']} {loc['country']}")
        lines.append("오프라인 — 인터넷 검색 불가. 최신 정보는 모를 수 있다고 밝힌다.")
    lines.append(MAP_RULE)
    return "\n".join(lines)


MAP_RULE = ("지도 링크 규칙: 장소·가게·길찾기·주변 추천처럼 지도가 도움이 되면 장소마다 지도 링크를 단다. "
            "대한민국 안의 장소는 네이버 지도 [이름 · 네이버 지도](https://map.naver.com/p/search/검색어), "
            "외국 장소는 구글 지도 [이름 · Google 지도](https://www.google.com/maps/search/?api=1&query=검색어). "
            "검색어는 '도시 + 장소 이름'으로 쓰고 띄어쓰기는 %20으로 바꾼다. 구글 지도를 한국 장소에 쓰지 않는다.\n"
            "장소를 하나 이상 추천·안내했다면 답변 맨 끝에 아래 형식의 지도 블록을 꼭 붙인다 (화면에 지도와 핀으로 그려진다):\n"
            "```map\n"
            '[{"name": "장소 이름", "address": "도로명 주소(확인한 것)", "country": "KR", "lat": 37.12, "lon": 127.12, "note": "한 줄 설명"}]\n'
            "```\n"
            "country 는 ISO 두 글자(한국 KR, 일본 JP 등). lat/lon 은 아는 만큼 소수 4자리, 모르면 빼도 된다. "
            "address 에는 검색으로 확인한 도로명·지번 주소만 쓰고 괄호·'부근'·'미확인' 같은 말은 넣지 않는다 (불확실하면 note 에 쓴다). "
            "정확한 주소를 모르면 '시 구 동' 까지만 쓴다. 길찾기 질문이면 지도 블록을 {\"places\": [...], \"route\": {\"from\": {...}, \"to\": {...}}} 형태로 쓴다.")


# ------------------------------------------------------------------ 세 AI 실행
def _env():
    e = dict(os.environ)
    for k in list(e):
        if k.startswith(("ANTHROPIC_", "CLAUDE_CODE_SUBAGENT")) or k in ("CLAUDE_CONFIG_DIR", "OLLAMA_HOST"):
            e.pop(k)
    if osutil.WIN and not e.get("CLAUDE_CODE_GIT_BASH_PATH"):     # 윈도우 Claude Code 는 Git Bash 가 필요하다
        for gb in (r"C:\Program Files\Git\bin\bash.exe", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Git", "bin", "bash.exe")):
            if os.path.exists(gb):
                e["CLAUDE_CODE_GIT_BASH_PATH"] = gb
                break
    # 공식 Gemini CLI 는 '신뢰하지 않은 폴더'에서 화면 없이(-p) 실행하면 바로 멈춘다(rc=55).
    # NEO 작업 폴더는 사용자가 고른 곳이라 신뢰 처리한다. (옛 버전은 이 변수를 무시하므로 안전)
    e["GEMINI_CLI_TRUST_WORKSPACE"] = "true"
    return osutil.env_path(e)


COOL_FILE = SETTINGS.parent / "cooldown.json"


def _cool_load():
    try:
        now = time.time()
        return {k: float(t) for k, t in json.loads(COOL_FILE.read_text(encoding="utf-8")).items() if float(t) > now}
    except Exception:
        return {}


COOL = _cool_load()   # 사용량 한도에 걸린 AI → 다시 시도할 시각 (NEO를 껐다 켜도 기억한다)


def cool_set(who, until=None):
    """한도에 걸린 AI를 until까지 쉬게 한다. until이 없으면 바로 다시 쓸 수 있게 한다."""
    if until:
        COOL[who] = until
    else:
        COOL.pop(who, None)
    try:
        COOL_FILE.write_text(json.dumps(COOL), encoding="utf-8")
    except OSError:
        pass


def reset_secs(msg):
    """오류 문구의 'Resets in 150h18m29s' → 초. 없으면 0. (최대 8일)"""
    m = re.search(r"resets? in\s+((?:\d+\s*[dhms]\s*)+)", msg or "", re.I)
    if not m:
        return 0
    u = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return min(8 * 86400, sum(int(n) * u[k.lower()] for n, k in re.findall(r"(\d+)\s*([dhms])", m.group(1), re.I)))


def cooling(who):
    return time.time() < COOL.get(who, 0)


def classify_failure(who, msg):
    """실패 이유를 사람이 읽을 말로. 사용량 한도면 복구 시각까지(모르면 15분) 쉬게 한다."""
    m = msg or ""
    if re.search(r"429|rate.?limit|usage.?limit|quota|limit reached|too many requests|사용량|한도", m, re.I):
        cool_set(who, time.time() + (reset_secs(m) or 900))
        return "사용량 한도"
    if re.search(r"log ?in|auth|sign.?in|credential|unauthori|401|403", m, re.I):
        return "로그인 문제"
    if "시간이 초과" in m or "timed out" in m.lower():
        return "시간 초과"
    if "인터넷" in m:
        return "인터넷 끊김"
    return "응답 실패"


def can_edit(who):
    """파일을 직접 만들고 고칠 수 있는 AI (명령줄 도구). Liner는 대화·조사·검토만."""
    return who in ("claude", "codex", "gemini")


def available():
    """사용자가 고른 AI 중 설치·로그인되어 지금 쓸 수 있는 것."""
    ch = set(providers.chosen())
    out = {}
    for k in providers.ORDER:
        out[k] = k in ch and providers.status(k, quick=True)["ready"] and not cooling(k)
    return out


DENY_BASH = "Bash(rm:*),Bash(sudo:*),Bash(git push:*),Bash(git reset:*),Bash(kill:*),Bash(pkill:*),Bash(shutdown:*),Bash(diskutil:*)"


def browser_on():
    """설정 '에이전트 브라우저'가 켜져 있으면 Claude·GPT 둘 다 NEO 브라우저 도구를 쓴다."""
    return bool(settings().get("agent_browser") or ((OV.get() or {}).get("tools") or {}).get("browser"))


def browser_server():
    return {"command": sys.executable, "args": [str(Path(__file__).resolve().parent / "neo_browser.py"), str(osutil.DATA)]}


NEED_BROWSER = re.compile(r"브라우저|사이트|웹\s?페이지|홈페이지|로그인|클릭|열어|접속|들어가|페이지|검색해|https?://|www\.|\.com|\.kr", re.I)
NEED_COMPUTER = re.compile(r"화면|앱|프로그램|클릭|마우스|키보드|창|열어|실행|컴퓨터|맥|윈도우|finder|파인더|설정", re.I)


def mcp_servers(work, prompt=""):
    """이번 실행에서 AI에게 줄 NEO 도구들: 브라우저·컴퓨터 사용(설정에서 켠 경우), DB(이 폴더가 DB에 연결된 경우).
    설정 → 고급 → '새 채팅의 커넥터'가 '필요할 때만'이면, 요청에 필요해 보일 때만 붙인다."""
    out = {}
    st = settings()
    need = st.get("conn_mode", "need") != "always"
    tail = (prompt or "")[-4000:]
    if browser_on() and (not need or not prompt or NEED_BROWSER.search(tail)):
        out["neo_browser"] = browser_server()
    lt = (OV.get() or {}).get("tools") or {}
    if st.get("cu_on") and lt.get("computer", True) and (not need or not prompt or NEED_COMPUTER.search(tail)):
        out["neo_computer"] = {"command": sys.executable, "args": [str(Path(__file__).resolve().parent / "neo_computer.py"), str(osutil.DATA)]}
    if work and (Path(work) / ".neo" / "db.json").exists():
        out["neo_db"] = {"command": sys.executable, "args": [str(Path(__file__).resolve().parent / "neo_db.py"), str(osutil.DATA)]}
    return out


def site_rules_claude():
    """설정 → 브라우저·사이트 권한을 Claude의 WebFetch 권한 규칙으로, '파일 생성 중 인터넷 사용'을 설치 명령 차단으로 바꾼다."""
    st = settings()
    rules = {str(k).lower().lstrip("*.").strip(): v for k, v in (st.get("site_rules") or {}).items() if str(k).strip()}
    allow = [d for d, v in rules.items() if v != "block"]
    block = [d for d, v in rules.items() if v == "block"]
    if st.get("site_default", "allow") == "block":
        fetch = "".join(f"WebFetch(domain:{d})," for d in allow)
    else:
        fetch = "WebFetch,"
    deny = "".join(f",WebFetch(domain:{d})" for d in block)
    if st.get("feat_files_net") is False:
        deny += ",Bash(pip:*),Bash(pip3:*),Bash(npm install:*),Bash(npx:*),Bash(curl:*),Bash(wget:*),Bash(brew:*),Bash(git clone:*)"
    return fetch, deny


LINER_TOOLS = ["search_papers", "search_paper_sections", "fetch_paper", "get_paper_citations"]   # 읽기 전용만


def liner_on(who):
    """이 AI(claude/codex)가 라이너 계정으로 로그인돼 있으면 라이너 논문 검색 도구를 준다. 확인은 기다리지 않는다."""
    ll = providers._LL
    if not ll["t"]:
        threading.Thread(target=providers.liner_login_status, daemon=True).start()
        return False
    if time.time() - ll["t"] > 600:
        threading.Thread(target=providers.liner_login_status, kwargs={"fresh": True}, daemon=True).start()
    return bool(ll["v"].get(who))


# ------------------------------------------------------------------ 지휘자 모드 (메인 AI가 필요할 때 팀원에게 묻는다)
CONDUCTOR_ROLE = {
    "claude": ("# NEO 지휘자 모드\n"
               "- 너는 NEO Nexus 팀의 메인 AI(지휘자)다. 작업은 네가 직접 하고 최종 답도 네가 쓴다.\n"
               "- 다른 관점·검토·사실 확인이 실제로 도움이 될 때만 mcp__neo_team__ask_* 도구로 팀원에게 묻는다. 간단한 일은 혼자 끝낸다.\n"
               "- 팀원은 파일을 볼 수 없다. 필요한 코드·내용은 질문에 직접 넣는다. 한 팀원에게 같은 질문을 반복하지 않는다.\n"
               "- 팀원 답이 [오류]·[시간 초과]·[빈 답변]·[설정 필요]이면 그 팀원 없이 계속한다.\n"
               "- 최종 답 끝에 누구에게 무엇을 물었는지 한 줄로 적는다 (묻지 않았으면 '팀원에게 묻지 않음')."),
    "codex": ("NEO 지휘자 모드 (AGENTS.md 지침)\n"
              "- 너는 NEO Nexus 팀의 메인 AI(지휘자)다. 작업은 네가 직접 하고 최종 답도 네가 쓴다.\n"
              "- 다른 관점·검토·사실 확인이 실제로 도움이 될 때만 neo_team 의 ask_* 도구로 팀원에게 묻는다. 간단한 일은 혼자 끝낸다.\n"
              "- 팀원은 파일을 볼 수 없다. 필요한 코드·내용은 질문에 직접 넣는다. 한 팀원에게 같은 질문을 반복하지 않는다.\n"
              "- 팀원 답이 [오류]·[시간 초과]·[빈 답변]·[설정 필요]이면 그 팀원 없이 계속한다.\n"
              "- 최종 답 끝에 누구에게 무엇을 물었는지 한 줄로 적는다 (묻지 않았으면 '팀원에게 묻지 않음')."),
}
TEAM_TOOL_TIMEOUT = 90       # 팀원 한 명 60초 + 여유


def team_server(conductor, staff, key_file=None):
    """neo_team.py 를 띄우는 MCP 서버 설정. 인자에는 키를 넣지 않는다 (Gemini 키는 한 번 읽고 지우는 임시 파일로)."""
    cfg = {"conductor": conductor, "staff": {}}
    for w in staff:
        if w == "gemini":
            cfg["staff"][w] = {}
        elif w in ("claude", "codex") and BIN.get(w):
            cfg["staff"][w] = {"launch": providers.launch(BIN[w]), "model": model_of(w)}
    args = [str(Path(__file__).resolve().parent / "neo_team.py"), "--config", json.dumps(cfg, ensure_ascii=False)]
    if key_file:
        args += ["--key-file", str(key_file)]
    return {"command": sys.executable, "args": args}


def gemini_key_file():
    """Gemini 팀원 키를 지휘자 CLI 환경에 두지 않고 neo_team 에만 넘기는 임시 파일 (권한 600, neo_team 이 읽자마자 지운다)."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    import tempfile
    fd, path = tempfile.mkstemp(prefix="neo-team-", suffix=".key")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key)
    return path


TEAM_ENV_VARS = ["HOME", "PATH", "USER", "LOGNAME", "LANG", "TMPDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                 "SystemRoot", "PROGRAMFILES", "TEMP", "TMP", "CLAUDE_CODE_GIT_BASH_PATH"]


def conductor_args(who, server):
    """지휘자 CLI에 붙일 인자: 팀원 MCP 서버 + 역할 지침. (Claude: --mcp-config 에 합친다, Codex: -c 설정)"""
    if who == "codex":
        n = "neo_team"
        return ["-c", f"mcp_servers.{n}.command=" + json.dumps(server["command"]),
                "-c", f"mcp_servers.{n}.args=" + json.dumps(server["args"], ensure_ascii=False),
                "-c", f"mcp_servers.{n}.env_vars=" + json.dumps(TEAM_ENV_VARS),
                "-c", f"mcp_servers.{n}.startup_timeout_sec=30",
                "-c", f"mcp_servers.{n}.tool_timeout_sec={TEAM_TOOL_TIMEOUT}",
                "-c", f"mcp_servers.{n}.required=true",          # 팀 서버가 안 뜨면 codex exec 가 오류로 끝난다 → NEO가 Nexus로 바꾼다
                "-c", f'mcp_servers.{n}.default_tools_approval_mode="approve"',
                "-c", "developer_instructions=" + json.dumps(CONDUCTOR_ROLE["codex"], ensure_ascii=False)]
    if who == "claude":
        return ["--append-system-prompt", CONDUCTOR_ROLE["claude"]]
    raise ValueError(who)


def conductor_cmd(who, base, team):
    """기본 실행 명령(base)에 팀원 MCP 서버와 지휘자 역할 지침을 붙인다."""
    c = list(base)
    staff = [w for w in (team.get("staff") or []) if w != who]
    server = team_server(who, staff, team.get("key_file"))
    if who == "claude":
        # 이미 붙은 NEO 도구(--mcp-config)와 팀원 서버를 하나의 설정으로 합친다
        ms = {}
        if "--mcp-config" in c:
            i = c.index("--mcp-config")
            ms = json.loads(c[i + 1]).get("mcpServers", {})
            del c[i:i + 2]
        ms["neo_team"] = server
        c[c.index("--allowedTools") + 1] += "".join(f",mcp__neo_team__ask_{w}" for w in staff)
        return c + ["--mcp-config", json.dumps({"mcpServers": ms}, ensure_ascii=False)] + conductor_args("claude", server)
    if who == "codex":           # 마지막 '-'(표준 입력으로 질문) 앞에 넣는다
        return c[:-1] + conductor_args("codex", server) + c[-1:]
    raise ValueError(who)


def _agent_cmd(who, prompt, work, edit, images, outfile):
    c, stdin = _cmd(who, prompt, work, edit, images, outfile)
    team = (OV.get() or {}).get("conductor")
    if team and who in ("claude", "codex") and not (OV.get() or {}).get("coding_exam"):
        c = conductor_cmd(who, c, team)
    return c, stdin


def _cmd(who, prompt, work, edit, images, outfile):
    if (OV.get() or {}).get("coding_exam"):
        binary = providers.launch(BIN[who])
        if who == "claude":
            return [*binary, "-p", prompt, "--output-format", "stream-json", "--verbose", "--model", model_of(who),
                    "--effort", effort_of(who, False), "--tools", "", "--strict-mcp-config",
                    "--mcp-config", '{"mcpServers":{}}', "--no-chrome", "--no-session-persistence"], None
        if who == "codex":
            return [*binary, "exec", "--skip-git-repo-check", "--ignore-user-config", "--ephemeral", "--json",
                    "-C", str(work), "-m", model_of(who), "-c", 'web_search="disabled"', "-c", 'forced_login_method="chatgpt"',
                    "-c", 'model_reasoning_effort="%s"' % effort_of(who, False), "-s", "read-only", "-o", outfile, "-"], prompt
        raise ValueError(who)
    if who == "claude":
        fetch, deny = site_rules_claude()
        tools = "WebSearch," + fetch + "Read,Glob,Grep,Skill" + (",Edit,Write,Bash,NotebookEdit" if edit else "")
        c = [*providers.launch(BIN["claude"]), "-p", prompt, "--output-format", "stream-json", "--verbose", "--include-partial-messages",
             "--model", model_of("claude"), "--effort", effort_of("claude", edit),
             "--allowedTools", tools, "--disallowedTools", DENY_BASH + deny,
             "--permission-mode", "acceptEdits" if edit else "default"]
        ms = mcp_servers(work, prompt)          # NEO 브라우저·DB 도구 (GPT와 같은 도구)
        if liner_on("claude"):
            c[c.index("--allowedTools") + 1] += "".join(f",mcp__liner__{t}" for t in LINER_TOOLS)
        if ms:
            c[c.index("--allowedTools") + 1] += "".join(f",mcp__{n}" for n in ms)
            c += ["--mcp-config", json.dumps({"mcpServers": ms})]
        return c, None
    if who == "codex":
        c = [*providers.launch(BIN["codex"]), "exec", "--skip-git-repo-check", "--json", "-C", str(work), "-c", 'web_search="live"',
             "-m", model_of("codex"), "-c", 'model_reasoning_effort="%s"' % effort_of("codex", edit),
             "-s", "workspace-write" if edit else "read-only", "-o", outfile]
        for n, b in mcp_servers(work, prompt).items():
            c += ["-c", f"mcp_servers.{n}.command=" + json.dumps(b["command"]),
                  "-c", f"mcp_servers.{n}.args=" + json.dumps(b["args"]),
                  "-c", f"mcp_servers.{n}.startup_timeout_sec=30",
                  "-c", f"mcp_servers.{n}.tool_timeout_sec=120",
                  # NEO 도구만 미리 허용 (도구 자체가 결제·전송·계정 변경·DB 삭제를 막는다)
                  "-c", f'mcp_servers.{n}.default_tools_approval_mode="approve"']
        if liner_on("codex"):      # 사용자가 등록·로그인한 라이너 서버: 읽기 전용 검색 도구만
            c += ["-c", "mcp_servers.liner.enabled_tools=" + json.dumps(LINER_TOOLS),
                  "-c", 'mcp_servers.liner.default_tools_approval_mode="approve"']
        for im in images or []:
            c += ["-i", im]
        return c + ["-"], prompt
    if who == "gemini":
        if providers.gemini_is_agy():
            c = [*providers.launch(BIN["gemini"]), "-p", prompt, "--output-format", "stream-json", "--model", gemini_model(edit),
                 "--disable-slash-commands"] + (["--mode", "accept-edits"] if edit else [] if osutil.WIN else ["--sandbox"])
            # 윈도우 샌드박스는 Windows 11 24H2 이상에서만 돼서 빼고, 질문 모드는 명령 실행 허락 없이(기본 모드) 돌린다.
        else:     # 공식 Gemini CLI (윈도우·맥 공통, npm @google/gemini-cli)
            c = [*providers.launch(BIN["gemini"]), "-p", prompt, "--output-format", "stream-json", "-m", model_of("gemini")] + \
                (["--approval-mode", "auto_edit"] if edit else [])
        return c, None
    raise ValueError(who)


_USE_LOCK = threading.Lock()


def usage_add(who, secs, ok, limited=False):
    """AI별 사용 기록 (날짜별 호출 수·시간·실패·한도 걸림). 설정 → 사용량 에서 본다."""
    with _USE_LOCK:
        f = SETTINGS.parent / "usage.json"
        try:
            u = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            u = {}
        day = datetime.now().strftime("%Y-%m-%d")
        r = u.setdefault(day, {}).setdefault(who, {"runs": 0, "secs": 0, "fails": 0, "limited": 0})
        r["runs"] += 1
        r["secs"] = round(r["secs"] + secs, 1)
        r["fails"] += 0 if ok else 1
        r["limited"] += 1 if limited else 0
        for d in sorted(u)[:-30]:        # 30일치만 보관
            u.pop(d)
        try:
            f.write_text(json.dumps(u, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


def run_agent(who, prompt, work, edit=False, images=None, on_event=None, timeout=600, stop=None, _retry=True):
    """AI 하나를 실행하고 최종 답변 텍스트를 돌려준다. 요금제에서 막힌 모델이면 기억해 두고 다음 모델로 한 번 더 시도한다.
    on_event(kind, data): 'text'(스트리밍 조각) · 'step'(검색·명령·파일 수정 등 진행 표시)."""
    t0 = time.time()
    try:
        out = _run_agent_retry(who, prompt, work, edit, images, on_event, timeout, stop, _retry)
        usage_add(who, time.time() - t0, True)
        return out
    except Exception as e:
        usage_add(who, time.time() - t0, False, bool(re.search(r"429|rate.?limit|usage.?limit|quota|limit reached|too many requests|사용량|한도", str(e), re.I)))
        raise


def _run_agent_retry(who, prompt, work, edit=False, images=None, on_event=None, timeout=600, stop=None, _retry=True):
    try:
        return _run_agent(who, prompt, work, edit, images, on_event, timeout, stop)
    except RuntimeError as e:
        if _retry and providers.NOT_ALLOWED.search(str(e)):
            bad = model_of(who)
            providers.block_model(who, bad)
            if model_of(who) and model_of(who) != bad:
                (on_event or (lambda *a: None))("step", (f"{bad} 모델은 이 요금제에 포함되지 않아 (추가 사용 크레딧이 있어야 써요) {model_of(who)}(으)로 바꿔 다시 시도합니다"
                    if re.search(r"usage credits", str(e), re.I) else f"{bad} 모델은 이 요금제에서 쓸 수 없어 {model_of(who)}(으)로 바꿔 다시 시도합니다"))
                return _run_agent_retry(who, prompt, work, edit, images, on_event, timeout, stop, _retry=False)
        raise


def _run_agent(who, prompt, work, edit=False, images=None, on_event=None, timeout=600, stop=None):
    if who == "liner":
        return providers.liner_run(prompt, model_of("liner"), (settings().get("effort") or {}).get("liner", "medium"),
                                   on_event=on_event, timeout=timeout, stop=stop)
    BIN.update({w: providers.bin_of(w) for w in ("claude", "codex", "gemini")})
    if not BIN.get(who):
        raise RuntimeError(f"{NAMES[who]} 명령줄 도구가 설치되어 있지 않습니다")
    on_event = on_event or (lambda *a: None)
    outfile = str(Path(work) / f".studio_{who}_{os.getpid()}_{threading.get_ident()}.txt")
    cmd, stdin = _agent_cmd(who, prompt, work, edit, images, outfile)
    extra = osutil.no_window(console=True) if osutil.WIN else {"start_new_session": True}
    env = _env()
    if who == "codex":
        env.pop("OPENAI_API_KEY", None)
        env.pop("CODEX_API_KEY", None)
    elif who == "gemini":
        env.pop("GEMINI_API_KEY", None)
    if (OV.get() or {}).get("conductor"):       # 지휘자 CLI 는 Gemini 키를 보지 않는다 (neo_team 만 임시 파일로 받는다)
        env.pop("GEMINI_API_KEY", None)
    p = subprocess.Popen(cmd, cwd=str(work), env=env, stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                         encoding="utf-8", errors="replace", **extra)

    def kill():
        try:
            if osutil.WIN:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, **osutil.no_window())
            else:
                os.killpg(p.pid, 9)          # 하위 프로세스(검색·명령 실행)까지 함께 종료
        except OSError:
            pass
    if stdin:
        p.stdin.write(stdin)
        p.stdin.close()
    timer = threading.Timer(timeout, kill)
    timer.start()
    if stop:
        def watch():
            while p.poll() is None:
                if stop.is_set():
                    kill()
                    return
                time.sleep(0.4)
        threading.Thread(target=watch, daemon=True).start()
    final, texts, err, raw = None, [], [], []
    threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()
    try:
        for line in p.stdout:
            if stop and stop.is_set():
                kill()
                break
            line = line.strip()
            raw.append(line[:300])
            del raw[:-4]
            if not line.startswith("{"):
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            final = _parse(who, e, texts, on_event, final)
        p.wait()
    finally:
        timer.cancel()
    if who == "codex" and os.path.exists(outfile):
        try:
            final = Path(outfile).read_text(encoding="utf-8").strip() or final
        finally:
            os.remove(outfile)
    if isinstance(final, str) and final.startswith("\x00ERR:"):
        raise RuntimeError(f"{NAMES[who]}: " + final[5:])
    out = (final or "".join(texts)).strip()
    if not out:
        msg = ("".join(err) or "").strip()[-600:] or " | ".join(raw)[-600:]
        try:
            with open(SETTINGS.parent / "cloud_errors.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%F %T} {who} rc={p.returncode}\nERR: {''.join(err)[-2000:]}\nRAW: {raw}\n\n")
        except OSError:
            pass
        if p.returncode and p.returncode < 0:
            raise RuntimeError(f"{NAMES[who]} 응답 시간이 초과되었습니다")
        raise RuntimeError(f"{NAMES[who]} 응답이 없습니다" + (f": {msg}" if msg else "") + _login_hint(who, msg))
    return out


def _login_hint(who, msg):
    if re.search(r"log ?in|auth|sign|credential|unauthori", msg or "", re.I):
        return {"claude": " — 설정 → AI 연결에서 Claude 로그인", "codex": " — 설정 → AI 연결에서 ChatGPT 로그인",
                "gemini": " — 설정 → AI 연결에서 Gemini 로그인", "liner": " — 설정 → AI 연결에서 Liner API 키 확인"}.get(who, "")
    return ""


def _parse(who, e, texts, on_event, final):
    t = e.get("type")
    if who == "claude":
        if t == "stream_event":
            ev = e.get("event") or {}
            d = ev.get("delta") or {}
            if ev.get("type") == "content_block_delta" and d.get("type") == "text_delta":
                texts.append(d.get("text", ""))
                on_event("text", d.get("text", ""))
        elif t == "assistant":
            for b in (e.get("message") or {}).get("content", []):
                if b.get("type") == "tool_use":
                    on_event("step", _claude_step(b.get("name"), b.get("input") or {}))
        elif t == "result":
            if e.get("is_error") and e.get("result"):      # 요금제·한도 거절 등은 답이 아니라 오류로 넘긴다
                return "\x00ERR:" + str(e["result"])
            return e.get("result") or final
        return final
    if who == "codex":
        it = e.get("item") or {}
        if t == "item.completed":
            k = it.get("type")
            if k == "agent_message":
                texts.append((it.get("text") or "") + "\n\n")
                on_event("text", (it.get("text") or "") + "\n\n")
            elif k == "web_search":
                on_event("step", f"웹 검색 · {str(it.get('query') or '')[:60]}")
            elif k == "command_execution":
                on_event("step", f"실행 · {str(it.get('command') or '')[:70]}")
            elif k == "mcp_tool_call" and it.get("server") == "neo_team":
                on_event("step", team_step(it.get("tool", ""), it.get("arguments") or {}))
            elif k == "mcp_tool_call":
                on_event("step", browser_step(it.get("tool", ""), it.get("arguments") or {}))
            elif k == "file_change":
                on_event("step", "파일 수정 · " + ", ".join(Path(c.get('path', '')).name for c in it.get("changes", []))[:80])
        return final
    # 공식 Gemini CLI: {"type":"message","role":"assistant","content":"..","delta":true} / {"type":"tool_use",...} / {"type":"result"}
    if t == "message" and e.get("role") == "assistant" and e.get("content"):
        texts.append(e["content"])
        on_event("text", e["content"])
        return final
    if t == "tool_use":
        par = e.get("parameters") or {}
        on_event("step", f"{e.get('tool_name', '도구')} · {str(par.get('query') or par.get('command') or par.get('file_path') or '')[:60]}")
        return final
    if t == "result":
        return final
    # gemini (agy): {"event":"step_update","step_update":{...}} / {"event":"result","result":{"response":...}}
    if e.get("event") == "step_update":
        u = e.get("step_update") or {}
        if u.get("step_type") == "agent_response" and u.get("text_delta"):
            texts.append(u["text_delta"])
            on_event("text", u["text_delta"])
        elif u.get("step_type") == "tool" and u.get("state") == "ACTIVE":
            nm = u.get("tool_name") or ""
            par = (u.get("tool_info") or {}).get("parameters") or {}
            arg = par.get("Query") or par.get("query") or par.get("Url") or par.get("CommandLine") or Path(str(par.get("Path") or par.get("AbsolutePath") or "")).name
            lab = {"search_web": "웹 검색", "read_url_content": "웹 페이지 읽기", "view_file": "읽음", "write_to_file": "저장",
                   "replace_file_content": "수정", "multi_replace_file_content": "수정", "run_command": "실행",
                   "generate_image": "이미지 생성", "list_dir": "폴더 확인", "grep_search": "검색"}.get(nm, nm)
            on_event("step", f"{lab} · {str(arg)[:60]}" if arg else lab)
    elif e.get("event") == "result":
        r = (e.get("result") or {}).get("response")
        if isinstance(r, str) and r.strip():
            return r
    return final


def browser_step(tool, a):
    tool = str(tool).split("__")[-1]
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            a = {}
    return {"browser_open": f"브라우저 · 열기 {str(a.get('url', ''))[:60]}", "browser_click": f"브라우저 · 클릭 [{a.get('ref', '')}]",
            "browser_type": f"브라우저 · 입력 {str(a.get('text', ''))[:40]}", "browser_press": f"브라우저 · {a.get('key', '')} 키",
            "browser_scroll": "브라우저 · 스크롤", "browser_back": "브라우저 · 뒤로", "browser_snapshot": "브라우저 · 화면 읽기",
            "browser_screenshot": "브라우저 · 화면 저장", "db_info": "DB · 표 확인",
            "search_papers": f"라이너 · 논문 검색 {str(a.get('query', ''))[:50]}", "search_paper_sections": "라이너 · 논문 본문 검색",
            "fetch_paper": "라이너 · 논문 읽기", "get_paper_citations": "라이너 · 인용 확인",
            "db_sql": f"DB · {str(a.get('query', '')).strip().splitlines()[0][:60] if a.get('query') else 'SQL'}"}.get(tool, f"도구 · {tool}")


def team_step(tool, a):
    """지휘자가 팀원에게 묻는 단계 표시 (벤치마크가 AI 호출 수를 셀 때도 이 문구를 쓴다)."""
    who = str(tool).rsplit("ask_", 1)[-1]
    a = a if isinstance(a, dict) else {}
    return f"팀원에게 질문 · {NAMES.get(who, who)} · {str(a.get('question', ''))[:50]}"


def _claude_step(name, a):
    if str(name).startswith("mcp__neo_team__"):
        return team_step(name, a)
    if str(name).startswith(("mcp__neo_browser__", "mcp__neo_db__", "mcp__neo_computer__")):
        return browser_step(name, a)
    f = Path(a.get("file_path") or a.get("path") or "").name
    return {"WebSearch": f"웹 검색 · {a.get('query', '')[:60]}", "WebFetch": f"웹 페이지 읽기 · {a.get('url', '')[:60]}",
            "Read": f"읽음 · {f}", "Edit": f"수정 · {f}", "Write": f"저장 · {f}", "Bash": f"실행 · {a.get('command', '')[:70]}",
            "Glob": "파일 찾기", "Grep": f"검색 · {a.get('pattern', '')[:40]}", "Skill": f"스킬 · {a.get('skill', '')}"
            }.get(name, name or "도구")
