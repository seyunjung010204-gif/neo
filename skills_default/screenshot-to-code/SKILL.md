---
name: screenshot-to-code
description: 사용자가 캡처(스크린샷) 이미지를 주고 "이거 코드 짜줘", "이 셀 채워줘", "이 문제 풀어줘", "이 에러 뭐야"라고 할 때 사용한다. 수업 노트북 실습 문제, 에러 화면, UI 화면을 코드로 바꾼다.
---

# 캡처 → 코드 (screenshot-to-code)

## 순서

1. **이미지를 정확히 읽는다**: 문제 문장, 빈칸(🔵, `____`, `# TODO`), 변수 이름, assert 조건, 에러 메시지를 빠짐없이 옮겨 적는다.
   (이미지를 볼 수 없는 모델이면 "이미지 인식 모델(qwen3-vl)로 바꿔 주세요"라고 말한다.)
2. **조건 정리**: assert·출력 예시가 요구하는 것(열 개수, 변수 타입, 값 범위)을 목록으로 적는다.
3. **코드 작성** — 사용자 규칙:
   - 셀 **전체**를 바로 붙여넣을 수 있게 준다. 원래 템플릿 줄(import, assert, display)은 지우지 않는다.
   - **모든 단계에 한국어 주석**.
   - Colab 전용 코드(`google.colab`, `files.upload()`)는 로컬 VS Code용으로 바꾼다 (`data/` 폴더 경로).
   - 장치는 `cuda` → `mps` → `cpu` 순서로 고른다.
4. 사용자가 "코드만"이라고 하면 설명 없이 코드 블록만 준다.
5. 에러 캡처면: 원인 한 줄 → 고친 전체 코드 순서로 답한다.

## 자주 나오는 수업 패턴 (AI와 스마트모빌리티)

- 데이터 분할: `train_test_split(..., stratify=y, random_state=42)`, 60/20/20은 test_size=0.4 후 0.5.
- 의사결정나무: `DecisionTreeClassifier(max_depth=..., min_samples_leaf=..., ccp_alpha=...)`.
- YOLOv8 추적: `model.track(..., persist=True, tracker="bytetrack.yaml")`.
- 생성 모델(AE·VAE·GAN·Diffusion) 빈칸이나 가짜 이미지 판별 `predict(x)`는 `generative-practice11` 스킬에 실행 확인된 코드가 있다.
- 캡처를 받으면 오래 걸리는 검증 없이, 캡처한 그 셀에 맞는 코드를 바로 준다. 붙여 넣을 위치(어느 셀 아래)와 다음에 실행할 셀을 한 줄로 알려준다.
- Windows Intel Arc 환경이면 장치는 `xpu` (`torch.xpu.is_available()`).
- 이전 실습 기록이 필요하면 `work-history` 스킬을 본다.
