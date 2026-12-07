# NEO

내 컴퓨터에서 돌아가는 AI 비서예요. 여러 AI(Claude · ChatGPT · Gemini · Liner)가 **Nexus**에서 함께 일해서
PPT · 보고서 · PDF · 논문 · 코드를 만들고, 인터넷이 끊기면 로컬 AI가 이어받아요.

## 설치

[Releases](../../releases/latest) 에서 내 컴퓨터에 맞는 파일을 받으세요.

| 컴퓨터 | 파일 |
|---|---|
| 윈도우 10/11 | `NEO-Setup.exe` → 실행해서 설치 (관리자 권한 필요 없음) |
| 맥 (M1·M2·M3·M4) | `NEO-mac-AppleSilicon.zip` → 압축 풀고 `NEO.app` 을 응용 프로그램 폴더로 |
| 맥 (인텔) | `NEO-mac-Intel.zip` |

- **윈도우**: "Windows의 PC 보호" 창이 뜨면 `추가 정보` → `실행`.
- **맥**: 처음 한 번은 `NEO.app` 을 **오른쪽 클릭 → 열기** (개인이 만든 앱이라 Apple 공증이 없어요).

## 처음 실행하면

1. 회원가입 (Google · 네이버 · 이메일) — 다른 컴퓨터에서 로그인해도 대화와 설정이 이어져요.
2. AI 이름 정하기 (기본 Neo)
3. 함께 일할 AI 고르기 → 각 AI에 **본인 계정**으로 로그인
   - Claude: Claude Pro 이상 구독 (무료 요금제는 Claude Code를 쓸 수 없어요)
   - ChatGPT: 무료 · Plus · Pro · Team 모두 가능 — 요금제에 맞는 모델만 보여요
   - Gemini: Google 계정 (무료 가능)
   - Liner: platform.liner.com 에서 만든 API 키 (충전식)
4. (선택) 로컬 AI — [Ollama](https://ollama.com) 를 설치하면 연결한 AI가 내 컴퓨터 사양에 맞는 모델을 골라 줘요.

## 개인 정보

- AI 계정 비밀번호는 NEO가 보지도 저장하지도 않아요. 각 회사의 공식 로그인 창을 열어 줄 뿐이에요.
- API 키(Liner·지도 등)는 내 컴퓨터에만 저장되고 서버로 보내지 않아요.
- 로그인하면 대화와 설정(키 제외)이 NEO 계정 서버에 저장돼 다른 컴퓨터에서 이어서 쓸 수 있어요.

## 개발

`python3 server.py` → http://localhost:8787 · 설치 파일은 `v1.2.3` 같은 태그를 올리면 GitHub Actions가 자동으로 만들어요.

## 라이선스

[MIT License](LICENSE)
