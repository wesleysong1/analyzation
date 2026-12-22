# NBA 승률 예측 사이트

일정·박스스코어·공식 부상자 명단을 자동으로 모아 승률을 계산합니다. 서버 비용과 API 키가 필요 없습니다.

## 설치 (GitHub Pages)

1. 개인 GitHub 계정에서 새 저장소를 만듭니다. 이름은 `nba-predict`, 공개(Public)로 합니다. 기본 브랜치는 `main`이어야 합니다.
2. **Settings → Pages → Build and deployment → Source**를 **GitHub Actions**로 바꿉니다. 파일을 올리기 전에 하세요.
3. 압축을 풀고 폴더 **안의 내용물 전체**를 저장소의 **Add file → Upload files**로 끌어 넣고 커밋합니다. `.github` 폴더가 꼭 올라가야 합니다.
4. **Actions** 탭의 "NBA 예측 갱신"이 초록색이 될 때까지 기다립니다. 첫 실행은 시즌 전체 기록을 받으므로 몇 분 걸립니다.
5. `https://아이디.github.io/nba-predict/`로 접속합니다.

`.github` 폴더가 올라가지 않았다면 **Add file → Create new file**에서 이름을 `.github/workflows/update.yml`로 쓰고 파일 내용을 붙여 넣으세요.

## 사용

- 한국시간 새벽 2시부터 오후 1시 반까지 약 30분마다 갱신됩니다. GitHub 사정으로 늦어질 수 있으니 화면 위의 갱신 시각을 확인하세요.
- 바로 갱신하려면 **Actions → NBA 예측 갱신 → Run workflow**를 누릅니다.
- 배당은 `미네소타 -9.5 승1.8 패1.72`처럼 붙여 넣습니다. 팀 이름이 없는 줄은 바로 윗줄의 팀으로 읽습니다. 배당은 그 브라우저에만 저장됩니다.

### RotoWire 라인업

사이트의 "RotoWire 라인업 반영"에서 링크를 열고 Ctrl+A, Ctrl+C 한 뒤 칸에 Ctrl+V 하세요. 자동 수집은 하지 않으며, 내용은 그 브라우저에만 저장됩니다. 라인업이 바뀌면 다시 붙여 넣으세요.

## 이전 버전에서 바꾸기

`scripts/update.py`, `site/index.html`, `README.md`만 덮어써서 올리세요. 첫 갱신 때 시즌 기록을 다시 받습니다.

## 차단될 때 (Actions에 HTTP 403)

NBA 서버가 GitHub의 접속을 막은 경우입니다. Windows PC에 Python을 설치하고(설치 화면에서 Add python.exe to PATH 선택) `run_local.bat`을 두 번 누르면 PC에서 데이터를 받아 같은 화면을 엽니다.

## 파일

| 파일 | 역할 |
|---|---|
| `scripts/update.py` | 수집, 계산. 계수는 파일 위쪽에 있음 |
| `site/index.html` | 화면 |
| `data/` | 받은 기록과 예측 저장 (자동 생성) |
| `.github/workflows/update.yml` | 자동 실행 시간표 |
| `run_local.bat` | PC에서 직접 실행 |
