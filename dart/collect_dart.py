#!/usr/bin/env python3
"""DART 분기 실적 수집 (표준 라이브러리만). 키는 환경변수 DART_API_KEY 로만 받고 출력하지 않는다.
dart/companies.json 의 종목코드마다 dart/<코드>.json 을 만든다. 못 받은 값은 비워 둔다."""
import io, json, os, re, sys, time, zipfile, datetime as dt, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://opendart.fss.or.kr/api/"
KST = dt.timezone(dt.timedelta(hours=9))
REPORTS = {1: "11013", 2: "11012", 3: "11014", 4: "11011"}
IS_KEYS = {   # 필드: (재무제표 구분, 계정 ID 후보, 계정명 후보)
    "rev": ({"IS", "CIS"}, ["ifrs-full_Revenue", "ifrs_Revenue"], ["매출액", "매출", "영업수익", "수익(매출액)"]),
    "cogs": ({"IS", "CIS"}, ["ifrs-full_CostOfSales", "ifrs_CostOfSales"], ["매출원가"]),
    "gp": ({"IS", "CIS"}, ["ifrs-full_GrossProfit", "ifrs_GrossProfit"], ["매출총이익"]),
    "sga": ({"IS", "CIS"}, ["dart_TotalSellingGeneralAdministrativeExpenses"], ["판매비와관리비", "판매비와 관리비"]),
    "op": ({"IS", "CIS"}, ["dart_OperatingIncomeLoss"], ["영업이익", "영업이익(손실)"]),
    "pbt": ({"IS", "CIS"}, ["ifrs-full_ProfitLossBeforeTax", "ifrs_ProfitLossBeforeTax"], ["법인세비용차감전순이익", "법인세비용차감전순이익(손실)"]),
    "np": ({"IS", "CIS"}, ["ifrs-full_ProfitLoss", "ifrs_ProfitLoss"], ["당기순이익", "당기순이익(손실)", "분기순이익", "반기순이익"]),
}
BS_KEYS = {"inv": ({"BS"}, ["ifrs-full_Inventories", "ifrs_Inventories"], ["재고자산"])}
CF_KEYS = {"ocf": ({"CF"}, ["ifrs-full_CashFlowsFromUsedInOperatingActivities", "ifrs_CashFlowsFromUsedInOperatingActivities"], ["영업활동현금흐름", "영업활동으로 인한 현금흐름"])}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                return r.read()
        except Exception as e:  # 주소에 키가 있으므로 주소와 예외 본문은 찍지 않는다
            if i == tries - 1:
                raise RuntimeError("접속 실패 (" + type(e).__name__ + ")") from None
            time.sleep(2 * (i + 1))


def call(name, key, **params):
    return get(API + name + "?" + urllib.parse.urlencode(dict(crtfc_key=key, **params)))


def corp_codes(key, codes):
    z = zipfile.ZipFile(io.BytesIO(call("corpCode.xml", key)))
    root = ET.fromstring(z.read(z.namelist()[0]))
    out = {}
    for x in root.iter("list"):
        s = (x.findtext("stock_code") or "").strip()
        if s in codes:
            out[s] = ((x.findtext("corp_code") or "").strip(), (x.findtext("corp_name") or "").strip())
    return out


def amount(v):
    v = (v or "").replace(",", "").strip()
    return int(v) if re.fullmatch(r"-?\d+", v) else None


def pick(rows, spec, field="thstrm_amount"):
    sj, ids, names = spec
    rs = [r for r in rows if r.get("sj_div") in sj]
    for i in ids:
        for r in rs:
            if r.get("account_id") == i and amount(r.get(field)) is not None:
                return amount(r.get(field))
    want = [n.replace(" ", "") for n in names]
    for n in want:
        for r in rs:
            if (r.get("account_nm") or "").replace(" ", "") == n and amount(r.get(field)) is not None:
                return amount(r.get(field))
    return None


def build(reports):
    """reports: {(연도, 분기): [행]} → 석 달 치 분기 목록. 4분기 = 사업보고서 − 3분기 누적."""
    out = []
    for (y, q) in sorted(reports):
        rows, r = reports[(y, q)], {"y": y, "q": q}
        for k, spec in IS_KEYS.items():
            v = pick(rows, spec)
            if q == 4 and v is not None:
                cum = pick(reports.get((y, 3), []), spec, "thstrm_add_amount")
                v = None if cum is None else v - cum
            r[k] = v
        for k, spec in BS_KEYS.items():
            r[k] = pick(rows, spec)
        for k, spec in CF_KEYS.items():   # 현금흐름표는 누적이라 직전 분기 누적을 뺀다
            v = pick(rows, spec)
            if q > 1 and v is not None:
                prev = pick(reports.get((y, q - 1), []), spec)
                v = None if prev is None else v - prev
            r[k] = v
        if r["gp"] is None and r["rev"] is not None and r["cogs"] is not None:
            r["gp"] = r["rev"] - r["cogs"]
        out.append({k: v for k, v in r.items() if v is not None})
    return out


def prices(code):
    raw = get("https://fchart.stock.naver.com/sise.nhn?symbol=%s&timeframe=week&count=210&requestType=0" % code).decode("euc-kr", "replace")
    return [[int(p[0]), int(p[4])] for p in (m.split("|") for m in re.findall(r'data="([^"]+)"', raw)) if len(p) > 4 and p[4].isdigit()]


def collect(key, code, corp, name, now):
    reports, fs, latest = {}, None, ""
    for y in range(now.year - 3, now.year + 1):
        for q, rc in REPORTS.items():
            for div in ([fs] if fs else ["CFS", "OFS"]):
                j = json.loads(call("fnlttSinglAcntAll.json", key, corp_code=corp, bsns_year=y, reprt_code=rc, fs_div=div))
                time.sleep(0.15)
                st = j.get("status")
                if st == "000" and j.get("list"):
                    fs = fs or div
                    reports[(y, q)] = j["list"]
                    latest = max(latest, j["list"][0].get("rcept_no", ""))
                    break
                if st not in ("000", "013"):
                    raise RuntimeError("DART 응답 코드 %s" % st)
    d = {"code": code, "name": name, "fs": "별도" if fs == "OFS" else "연결", "q": build(reports),
         "asof": now.strftime("%m/%d %H:%M")}
    if latest:
        d["rcept_no"] = latest
        d["filed"] = "%d월 %d일" % (int(latest[4:6]), int(latest[6:8]))
        d["url"] = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + latest
    try:
        d["px"] = prices(code)
    except Exception:
        print(code, "주가를 받지 못함")
    return d


def main():
    codes = json.load(open(os.path.join(HERE, "companies.json"), encoding="utf-8"))
    codes = [c for c in codes if re.fullmatch(r"[0-9A-Z]{6}", c)]
    if not codes:
        print("등록된 기업이 없습니다"); return 0
    key = os.environ.get("DART_API_KEY", "").strip()
    if not key:
        print("DART_API_KEY 가 없습니다. 저장소 Secrets 에 등록해 주세요"); return 1
    now, found, fail = dt.datetime.now(KST), corp_codes(key, set(codes)), 0
    for c in codes:
        if c not in found:
            print(c, "DART에서 회사를 찾지 못함"); fail += 1; continue
        try:
            d = collect(key, c, found[c][0], found[c][1], now)
            if not d["q"]:
                print(c, "재무 자료 없음 (기존 파일 유지)"); fail += 1; continue
            with open(os.path.join(HERE, c + ".json"), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            miss = sum(1 for r in d["q"] for k in ("rev", "op", "np") if k not in r)
            print(c, "분기", len(d["q"]), "개, 비어 있는 핵심 값", miss)
        except Exception as e:
            print(c, "실패:", e if isinstance(e, RuntimeError) else type(e).__name__); fail += 1
    return 1 if fail == len(codes) else 0


if __name__ == "__main__":
    sys.exit(main())
