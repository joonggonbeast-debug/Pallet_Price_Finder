# 품목 현지가격 탐색 — 5 에이전트 하네스 (학습용)

중국·인도·베트남 등에서 판매 중인 **팔레트/박스/비닐백 등**을, 입력한 **단가±톨러런스 / 사이즈±톨러런스**
조건으로 찾아 **단가·출처 사이트**를 보여주는 파이썬 멀티 에이전트 실습 프로젝트.
품목 탭과 국가별 검색 사이트는 화면에서 추가/삭제할 수 있습니다.

> ⚠️ **보안 안내**: API 키(Gemini/OpenAI)는 실행 중 화면에서 입력받아 **메모리에서만** 사용되며
> 파일에 저장되지 않습니다. 키를 소스에 하드코딩하지 마세요. 개인 설정 파일 `config.json`,
> 키/시크릿 파일은 `.gitignore` 로 커밋에서 제외됩니다.

## 파이프라인 (지휘자 → 5 에이전트 순차)

```
①SpecAgent → ②QueryPlanner → ③Searcher → ④Validator → ⑤Reporter
입력검증     검색어설계        검색·수집     톨러런스검증    보고서
```

| 파일 | 역할 |
|---|---|
| `main.py` | **지휘자(orchestrator)** — 순서 통제 + 핸드오프 시각화, 입력 받기 |
| `agents.py` | **5개 에이전트** — 각자 자기 일만 |
| `backends.py` | **검색 백엔드** (갈아끼우기 가능: `mock` / `gemini`) |
| `models.py` | **핸드오프 스키마** — 에이전트가 주고받는 데이터 형식 |

> 하네스 학습 포인트: 에이전트는 '일'만 하고, 흐름/순서는 지휘자가 통제한다.
> '검색하는 방법(도구)'은 백엔드에 위임해서, 에이전트는 결과만 받는다.

## 실행 — 웹앱 (HTML 화면, 권장)

```bash
cd pallet_finder
python server.py               # 브라우저 자동 오픈 (http://127.0.0.1:8000)
```
- **화면 0 입력** → ▶ 실행 → **화면 1~5** 에 각 에이전트가 한 일이 표시됨
- 상단 번호(0~5) 칩과 ◀ ▶ 아이콘, 하단 "이전/다음" 버튼으로 화면 이동
- ⑤ Reporter 화면의 출처는 **클릭 가능한 링크**

> ⚠ `web/index.html` 을 파일로 직접 열면 `/api/run` 호출이 안 됩니다.
> 반드시 `python server.py` 로 띄운 **http://127.0.0.1:8000** 주소로 여세요.

### VS Code 에서 실시간으로 개선하기
1. `server.py` 를 열고 ▶(Run Python File) 실행 → 터미널의 `http://127.0.0.1:8000` 을 Ctrl+클릭
2. **화면(HTML/CSS/JS) 수정** → `web/index.html` 저장 후 브라우저 **새로고침(F5)** 이면 바로 반영 (서버 재시작 불필요)
3. **에이전트 로직 수정** → `agents.py` / `backends.py` 저장 후 **서버만 재시작** (Ctrl+C → 다시 ▶)

## 실행 — CLI

### 1) 목업으로 흐름 보기 (키 불필요)
```bash
cd pallet_finder
python main.py                 # 대화형 입력
```
또는 비대화형:
```bash
python main.py --backend mock --material plastic --country China \
  --price 12 --currency USD --price-tol 15 --long-mm 1200 --short-mm 1000 --size-tol 5
```

### 2) 실제 웹검색 (제미나이) 으로 전환
제미나이는 Google 검색 그라운딩으로 실제 매물·출처 URL을 찾아옵니다.

PowerShell:
```powershell
$env:GEMINI_API_KEY = "여기에_제미나이_키"
# (선택) 모델 변경: $env:GEMINI_MODEL = "gemini-2.5-flash"
python main.py --backend gemini --material wood --country China `
  --price 8 --currency USD --price-tol 20 --long-mm 1100 --short-mm 1100 --size-tol 5
```

bash:
```bash
export GEMINI_API_KEY="여기에_제미나이_키"
python main.py --backend gemini ...
```

키 발급: https://aistudio.google.com/apikey

## 입력 항목
1. 재료: `wood` / `plastic`
2. 국가: `China` / `India` / `Vietnam` ...
3. 목표 단가 + 통화 + 단가 톨러런스(%)
4. 사이즈: 장변(mm) × 단변(mm) + 사이즈 톨러런스(%)

## 톨러런스 동작
- 단가: `목표 × (1 ± 단가톨%)` 범위
- 사이즈: 장변/단변 각각 `× (1 ± 사이즈톨%)` 범위
- ④ Validator 가 범위 밖·재료 불일치·URL 없음·중복을 **탈락 사유와 함께** 걸러냄

## 다음 단계 (확장 아이디어)
- **Lv2 병렬**: ③ Searcher 를 국가별/사이트별로 동시 실행(fan-out) 후 합치기
- **Lv3 루프**: 통과 매물이 0건이면 톨러런스를 자동으로 넓혀 재검색
- **다국가 비교**: 여러 국가를 한 번에 돌려 최저가 비교표 만들기
