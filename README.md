# NBA·NFL 승률 예측 사이트

일정·경기 기록·부상자 명단을 자동으로 모아 승률을 계산합니다. 서버 비용과 API 키가 필요 없습니다.

## 설치 (GitHub Pages)

1. 개인 GitHub 계정에서 새 저장소를 만듭니다. 이름은 `nba-predict`, 공개(Public)로 합니다. 기본 브랜치는 `main`이어야 합니다.
2. **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 바꿉니다. 파일을 올리기 전에 하세요.
3. 압축을 풀고 폴더 **안의 내용물 전체**를 저장소의 **Add file → Upload files**로 끌어 넣고 커밋합니다.
4. **Actions** 탭의 "승률 예측 갱신"이 초록색이 될 때까지 기다립니다.
5. `https://아이디.github.io/nba-predict/`로 접속합니다.

GitHub 업로드 화면은 `.github` 폴더를 막습니다. **Add file → Create new file**에서 이름을 `.github/workflows/update.yml`로 쓰고 내용을 붙여 넣어 만드세요.

## 사용

- 한국시간 새벽 2시부터 오후 1시 반까지 약 30분마다 갱신됩니다. GitHub 사정으로 늦어질 수 있으니 화면 위의 갱신 시각을 확인하세요.
- 바로 갱신하려면 **Actions → 승률 예측 갱신 → Run workflow**를 누릅니다.
- 배당은 `미네소타 -9.5 승1.8 패1.72`처럼 붙여 넣습니다. 팀 이름이 없는 줄은 바로 윗줄의 팀으로 읽습니다. 배당은 그 브라우저에만 저장됩니다.

### 경기 표시와 기록

- 진행 중, 예정(한국시간 내일까지), 지난 경기로 나뉩니다. 그 뒤 경기는 "이후 경기 보기"를 누르면 나옵니다.
- 예측과 결과는 `data/preds.json`(NBA), `data/nfl_preds.json`(NFL)에 계속 쌓이고 시즌이 바뀌어도 지워지지 않습니다. 이 두 파일은 덮어쓰거나 지우지 마세요.

### RotoWire 라인업

사이트의 "RotoWire 라인업 반영"에서 링크를 열고 Ctrl+A, Ctrl+C 한 뒤 칸에 Ctrl+V 하세요. 자동 수집은 하지 않으며, 내용은 그 브라우저에만 저장됩니다. 라인업이 바뀌면 다시 붙여 넣으세요.

### NFL

- 화면 위의 NFL 탭을 누릅니다. 앞으로 8일 안의 경기가 나옵니다.
- 선발 쿼터백이 바뀌면 카드의 쿼터백 목록에서 고르세요. 승률이 바로 바뀝니다.
- 자료는 nflverse(CC BY 4.0)입니다. 하루에 몇 번만 바뀌므로 경기 직전 결장자는 직접 확인하세요.

## 새 버전으로 바꾸기

압축을 풀고 내용물을 모두 업로드해 덮어쓰세요. `.github/workflows/update.yml`은 이미 있으면 그대로 두면 됩니다.

## NBA 자료

NBA 서버가 접속을 막아, 공개 자료인 SportsDataverse를 씁니다. 경기 기록과 부상자 명단은 보통 하루 한 번(한국시간 밤~새벽) 갱신됩니다. 경기 직전 결장자는 RotoWire 붙여넣기로 반영하세요.

## 자동 실행이 안 될 때

Windows PC에 Python을 설치하고(설치 화면에서 Add python.exe to PATH 선택) `run_local.bat`을 두 번 누르면 PC에서 같은 화면을 엽니다.

## 파일

| 파일 | 역할 |
|---|---|
| `scripts/extra.py` | 최근 경기력·일정·이동거리·상대전적 지표. 점수 효과는 COEF에 있음 |
| `scripts/nfl.py` | NFL 수집, 계산 |
| `scripts/update.py` | NBA 수집, 계산. 계수는 파일 위쪽에 있음 |
| `site/index.html` | 화면 |
| `data/` | 받은 기록과 예측 저장 (자동 생성) |
| `.github/workflows/update.yml` | 자동 실행 시간표 |
| `run_local.bat` | PC에서 직접 실행 |
