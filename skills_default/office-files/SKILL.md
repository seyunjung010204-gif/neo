---
name: office-files
description: PPT(발표자료), PDF, Word(docx), Excel(xlsx), 차트 이미지를 만든다. 사용자가 "ppt 만들어줘", "발표자료", "슬라이드", "pdf로 만들어줘", "보고서 파일", "워드 문서", "엑셀로 정리", "그래프 그려줘"라고 하면 사용한다.
---

# 문서 파일 만들기

디자인·글자 크기·정렬은 `lcoffice` 가 책임진다. 너는 **내용의 질**에 집중한다. python-pptx/reportlab 코드를 직접 쓰지 않는다.

## 작업 순서 (반드시)
1. **자료 확인** — 첨부·폴더 파일이 있으면 먼저 읽는다. 숫자는 run_python(pandas)으로 계산한 값만 쓴다. 자료에 없는 숫자는 지어내지 않고 "(예시)"라고 표시하거나 빼고 말한다.
2. **스토리 설계** — 코드 전에 답변에 개요를 짧게 쓴다: 청중, 핵심 결론 1문장, 슬라이드/장 목록(제목 = 메시지 문장).
3. **한 번에 생성** — 아래 형식으로 run_python 한 번에 만든다. 출력의 ⚠️ 경고는 모두 고쳐서 다시 실행한다.
4. **보고** — 파일 이름, 구성 요약(장 수), 확인이 필요한 가정 1~2개.

## 좋은 발표자료의 규칙
- 흐름: 표지 → 목차(agenda) → [섹션 → 내용 2~4장] 반복 → 결론(statement 또는 stats) → end. 보통 8~14장.
- **제목은 결론 문장**으로: "모델 성능" ✗ → "LightGBM이 오차를 38% 줄였다" ✓ (40자 이내).
- 한 장에 메시지 하나. 항목은 3~5개, 한 항목 30자 안팎. "키워드: 설명" 형식이면 키워드가 굵게 나온다.
- 숫자는 글이 아니라 chart / stats / table 로 보여준다. 강조할 막대는 chart.highlight, 표는 highlight_row.
- 레이아웃을 섞는다: bullets 를 3장 연속 쓰지 않는다. 나열 → cards, 순서·절차 → process, 비교 → two_column/table, 핵심 수치 → stats, 강조 → statement.
- 중요한 내용 슬라이드에는 takeaway(하단 결론 바)로 "그래서 무엇인가"를 한 줄로 쓴다.
- 발표용이면 notes 에 말할 내용을 2~3문장으로 쓴다.

## PPT
```python
from lcoffice import make_pptx
make_pptx({
  "title": "도심 주차 수요 예측", "subtitle": "스마트모빌리티 해커톤 결과 발표", "author": "이름", "date": "2026.11.24",
  "theme": "studio",            # studio(기본·애플풍) navy blue green warm claude dark
  "footer": "스마트모빌리티 해커톤",
  "slides": [
    {"type": "agenda", "title": "목차", "items": ["문제", "방법", "결과", "제안"]},
    {"type": "section", "title": "1. 문제", "subtitle": "왜 이 문제인가"},
    {"type": "bullets", "title": "출퇴근 주차 부족이 혼잡의 31%를 만든다",
     "bullets": ["배회 차량: 평균 7.4분 도로 점유", ["8~9시 3개 구역 집중"], "정보 부족: 빈자리 안내 구역 18%"],
     "takeaway": "예측 → 사전 안내가 핵심", "notes": "발표자 노트"},
    {"type": "cards", "title": "세 가지 데이터를 결합했다", "cards": [["주차장", "218곳 15분 단위"], ["교통량", "검지기 46곳"], ["날씨", "강수·기온"]]},
    {"type": "process", "title": "4단계로 학습했다", "steps": [["수집", "3개 소스"], ["전처리", "결측 보간"], ["모델링", "LightGBM"], ["검증", "5-fold"]]},
    {"type": "chart", "title": "LightGBM이 오차를 38% 줄였다",
     "chart": {"type": "bar", "categories": ["평균", "트리", "LGBM"], "series": {"MAE": [42.1, 31.5, 26.1]}, "highlight": "LGBM", "unit": ""},
     "takeaway": "기준 대비 38% 개선"},          # type: bar line barh stacked pie, 오른쪽에 설명을 두려면 "bullets": [...]
    {"type": "stats", "title": "기대 효과", "stats": [["38%", "오차 감소", "기준 대비"], ["4.9분", "배회 시간", "7.4분에서"]]},
    {"type": "table", "title": "모델별 성능", "table": [["모델", "MAE"], ["트리", "31.5"], ["LGBM", "26.1"]], "highlight_row": 2},
    {"type": "two_column", "title": "현재와 제안", "left_title": "현재", "left": ["고정 요금"], "right_title": "제안", "right": ["탄력 요금"]},
    {"type": "text_image", "title": "8시에 수요가 정점", "bullets": ["8시 2,100대"], "image": "chart.png", "caption": "평일 평균"},
    {"type": "image", "title": "...", "image": "그림.png", "caption": "설명"},
    {"type": "statement", "text": "증설보다 먼저, 있는 주차면을 찾게 하자", "sub": "설치비 없이 바로 적용"},
    {"type": "quote", "quote": "인용문", "by": "출처"},
    {"type": "end", "title": "감사합니다", "subtitle": "Q&A"}
  ]}, "발표.pptx")
```
그림이 필요하면 먼저 make_chart 로 PNG를 만들고 text_image/image 에 넣는다.

## PDF / Word 보고서
마크다운으로 쓰고 넘긴다. 보고서 구조: 요약(결론 먼저, 3~5줄) → 배경 → 방법 → 결과(표·그림) → 결론·제언.
```python
from lcoffice import make_pdf, make_docx
md = """## 요약
핵심 결론을 먼저 쓴다. **강조**는 굵게.

> **핵심:** 한 줄 요점 (파란 강조 상자)

> [!WARNING] 주의할 점 (주황 상자)

## 1. 배경
### 1.1 세부
- 목록
  - 하위 목록

| 항목 | 값 |
|---|---|
| A | 1 |

![그림 설명](chart.png)
"""
make_pdf(md, "보고서.pdf", title="보고서 제목", subtitle="부제", author="이름", date="2026.11.24", toc=True)  # cover=True 면 표지 쪽
make_docx(md, "보고서.docx", title="보고서 제목")
```
- 문단은 3~5문장. 표 앞뒤에 무엇을 보여주는 표인지 한 문장 쓴다.
- `#` 는 쓰지 말고 `##` 부터 쓴다 (제목은 title 인자로). 쪽을 나누려면 `<!-- pagebreak -->`.

## Excel / 차트
```python
from lcoffice import make_xlsx, make_chart
make_xlsx({"요약": [["이름", "점수"], ["A", 90]]}, "표.xlsx")
make_chart({"type": "line", "categories": ["1주", "2주"], "series": {"정확도": [0.8, 0.9]}}, "chart.png", title="정확도")
```

## 점검
`from lcoffice import check_pptx, check_pdf` → `print(check_pptx("발표.pptx"))` 로 글자 넘침·과밀·레이아웃 반복을 확인한다 (Studio는 자동으로 해 준다).

## 실패하면
- `ModuleNotFoundError: lcoffice` → `import sys; sys.path.insert(0, "{NEO_TOOLKIT}")`
- 오류 메시지를 읽고 스펙을 위 예시와 비교해 고친 뒤 다시 실행한다.
