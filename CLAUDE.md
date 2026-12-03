# NEO 작업 인계

2026년 12월 3일. Mac·Windows 설치 흐름과 Nexus의 메인 AI별 역할을 수정한 검토안이다.

## 기존 Windows PR

- [초안 PR #1](https://github.com/seyunjung010204-gif/neo/pull/1)은 다운로드, 체크섬, 설치 명령 종료 코드와 설치된 CLI의 버전 응답을 검사한다. 검토안의 기준 커밋은 PR의 `18a6174b226d2aca331a5f411c86afe884c8d0bc`다.
- 기존 PR은 Windows PowerShell 5.1 및 PowerShell 7에서 27개 모의 시나리오를 각각 통과했다. [CI 결과](https://github.com/seyunjung010204-gif/neo/actions/runs/47109873574)

## Mac·Windows 후속 검토안

- `neo_ai_setup.py`가 백그라운드 작업을 관리한다. Mac의 Claude와 Antigravity는 공급업체 공식 설치 스크립트를 내려받아 사용하고, Windows는 검증된 `win_install.ps1`을 사용한다. Codex는 Mac의 Homebrew 또는 npm, Windows의 Node.js npm 경로를 사용한다. 설치 명령과 `--version` 검증 후 Claude·Codex의 공식 브라우저 로그인을 실행한다.
- Antigravity CLI의 첫 Google 로그인은 상호작용이 필요하다. 설치된 공식 데스크톱 앱을 이용하거나 IDE 확장 프로그램의 공식 로그인 안내로 연결한다. 공식 로그인이 확인될 때만 NEO에서 연결됨을 표시한다. [Antigravity 인증 문서](https://antigravity.google/docs/install?tab=cli)
- 프로젝트와 채팅의 기존 메인·백업 설정을 재사용한다. 선택된 팀원이 의견·설계를 맡고 메인 AI가 실행·최종 정리를 맡는다. Gemini가 팀원이면 Google AI Studio의 `GEMINI_API_KEY`로 텍스트 요청만 보낸다. 팀원 API에 작업 폴더, 첨부 파일, 코드 도구를 연결하지 않는다. Gemini를 메인으로 선택하면 기존 Antigravity CLI 연결을 사용한다.
- Claude·Codex의 상태는 CLI 공식 상태 명령으로 읽는다. Codex CLI가 구독 등급을 알려주지 않으면 ChatGPT 계정으로 표시한다. API 키, 토큰, 인증 파일을 인계 메모나 로그에 남기지 않는다.
- 연결 시험은 사용자가 NEO에서 버튼을 눌렀을 때만 한 문장을 전송한다. Claude는 도구를 끄고, Codex는 빈 임시 폴더에서 읽기 전용으로 실행한다. Gemini 키는 앱 실행 환경에서 읽으며 Apple Silicon과 Intel을 포함한 실제 Mac에서는 별도로 확인한다.
- 공급업체 CLI에서 제품별 이미지 생성, YouTube 분석 또는 앱 연동을 범용으로 제공한다고 가정하지 않는다. 실제 연결된 도구에 근거해서만 기능을 표시한다.

## 검증과 배포 순서

1. 로컬 Windows에서 `python -m unittest discover -s tests -p test_ai_setup.py -v`로 새 모의 테스트 21개가 통과했다. 기존 모의 테스트는 Windows PowerShell 5.1과 PowerShell 7에서 각각 27개가 통과했다. Mac 분기는 Windows에서 모의 검증했으며 실제 Mac 인증은 확인하지 않았다.
2. GitHub에서는 Windows, Mac Apple Silicon, Mac Intel 모의 CI를 실행한다. 실제 공급업체 설치와 계정 로그인은 별도 요청 없이 실행하지 않는다.
3. `VERSION`과 `whatsnew.json`에는 검토용으로 `1.0.49`를 반영했다. 배포 승인 시점에 버전 충돌을 확인하고, PR 검토 후 태그 빌드의 Windows·Mac 결과물과 `neo-update.zip` 및 SHA-256 파일을 확인한다. 초안 PR 자체로는 설치된 앱에 업데이트가 배포되지 않는다. [릴리스 워크플로](https://github.com/seyunjung010204-gif/neo/blob/main/.github/workflows/build.yml)

## 2026-12-03 배포 및 후속 변경

- 위 설치·로그인 흐름 및 Nexus 역할 변경은 PR #1을 거쳐 NEO v1.0.49에 포함되었다. 이 버전은 Windows 다운로드·체크섬·설치 종료 코드·설치된 CLI 확인, Mac·Windows 백그라운드 설치와 검증 후 공식 로그인 연결, 선택한 메인 AI와 팀원의 역할 분리 및 Gemini 팀원 연결을 포함한다. [v1.0.49 릴리스](https://github.com/seyunjung010204-gif/neo/releases/tag/v1.0.49)
- 후속 `codex/nexus-coding-exam` 브랜치는 학습 → Nexus의 AI 코딩 시험 모드를 추가한다. 메인 AI의 풀이가 테스트를 전부 통과하면 종료한다. 실패할 때 Eco에서 팀원 한 명에게 검토를 요청하고, 그 뒤에도 통과하지 못하면 Full로 확대한다. 가짜 응답을 사용한 모의 테스트로 흐름을 확인했다. 실제 모델 응답 품질과 단독 사용 대비 속도는 측정하지 않았다.
- 설정 → 기능에 Docker의 용도, 설치·실행 상태, 공식 Docker Desktop 설치 안내, 채점 이미지 준비 동작을 추가했다. 사용자가 준비한 로컬 이미지로 채점하며 채점 중 이미지를 내려받거나 컨테이너 네트워크를 켜지 않는다.
- 로컬 모의 검증 명령은 `python -m unittest discover -s tests -v`다. AI 설치·연결 회귀 21개와 시험 라우팅·Docker 채점 모의 테스트 24개를 합해 45개가 통과했다. GitHub의 AI Setup 워크플로가 Windows, Mac Apple Silicon, Mac Intel에서 두 묶음을 각각 실행한다. 실제 공급업체 CLI 설치·로그인, Docker 설치 및 AI 호출은 이 작업의 검증 범위 밖이다. 새 모드는 아래 v1.0.50 배포에 포함되었다.

## v1.0.50 배포 결과

- Nexus AI 코딩 시험 모드와 선택형 Docker 채점 설정을 [PR #2](https://github.com/seyunjung010204-gif/neo/pull/2)에서 `main`에 병합했다. 릴리스 태그는 병합 커밋 `c3e1f6b4f2a9f47480a029b31ad94d5f497a5d65`를 가리킨다. [v1.0.50 최신 정식 릴리스](https://github.com/seyunjung010204-gif/neo/releases/tag/v1.0.50)
- Windows x64, Mac Apple Silicon arm64, Mac Intel x64에서 각각 AI 설치·연결 기존 모의 테스트 21개와 코딩 시험·Docker 모의 테스트 24개가 통과했다. [모의 CI](https://github.com/seyunjung010204-gif/neo/actions/runs/47123885516)
- 태그 빌드는 세 플랫폼과 공용 자동 업데이트 파일을 모두 만들었다. 릴리스에서 `NEO-Setup.exe`(70.3 MB), `NEO-mac-AppleSilicon.zip`(88.1 MB), `NEO-mac-Intel.zip`(84.5 MB), `neo-update.zip`(480 KB), `neo-update.zip.sha256`(65바이트) 업로드를 확인했다. [태그 빌드](https://github.com/seyunjung010204-gif/neo/actions/runs/47124318168)
- GitHub가 표시한 자동 업데이트 ZIP의 SHA-256은 `71486cf23eb5cdad5e977b6903087cb4bf1cef45cfa75d39811b9803abfdfa54`다. 이 값 뒤에 줄바꿈을 붙여 해시한 결과가 GitHub에 표시된 65바이트 체크섬 파일의 SHA-256과 일치했다.
- 실제 Docker 설치, AI 호출 또는 로그인은 실행하지 않았다. 새 모델의 품질과 속도는 모의 테스트로 평가하지 않았다.
