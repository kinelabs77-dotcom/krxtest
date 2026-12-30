# 시황 지표·장중 현재가 수집기

GitHub Actions 가 평일에 자동으로 받아 `data/` 에 저장합니다. 조회 전용이며 주문 기능은 없습니다.

## 파일
- `collect_global.py` → `data/global.json` : 해외 지수·환율·원자재·테마, VKOSPI, 투자자별 순매수 (`.github/workflows/global.yml`)
- `collect_intraday.py` → `data/intraday.json` : `data/codes.json` 종목의 장중 현재가와 코스피·코스닥 지수 (`.github/workflows/intraday.yml`)
- `.github/workflows/intraday_probe.yml` : 시세 출처 응답 시험(수동 실행)

## 종목 추가
새로 상장한 종목의 현재가가 필요하면 `data/codes.json` 에 6자리 코드를 추가합니다.
