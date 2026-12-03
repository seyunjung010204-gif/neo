"""Gemini API access for Nexus assistants. The key stays in the local process environment."""

import json
import os
import re
import urllib.error
import urllib.request

BASE = "https://generativelanguage.googleapis.com/v1beta/"
MODEL = re.compile(r"models/gemini-[a-z0-9.-]+")
PROBE_PROMPT = "파일과 도구를 사용하지 말고 한국어로 '연결 확인'이라고만 답해 주세요."


def configured():
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _request(path, key, timeout, body=None):
    request = urllib.request.Request(
        BASE + path,
        headers={"Content-Type": "application/json"} if body is not None else {},
        data=json.dumps(body).encode("utf-8") if body is not None else None,
    )
    request.add_unredirected_header("X-goog-api-key", key)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        statuses = {400: "요청 또는 API 키를 확인해 주세요.", 401: "API 키를 확인해 주세요.",
                    403: "API 키의 권한을 확인해 주세요.", 429: "Gemini API 사용량 한도에 도달했어요."}
        raise RuntimeError(f"Gemini API {error.code} · {statuses.get(error.code, '요청에 응답하지 못했어요.')}") from None
    except (OSError, ValueError):
        raise RuntimeError("Gemini API 응답을 확인하지 못했어요. 인터넷 연결을 확인해 주세요.") from None


def _model(data):
    for model in data.get("models", []):
        name = model.get("name", "")
        if (MODEL.fullmatch(name) and "-flash" in name
                and not any(x in name for x in ("preview", "experimental", "-exp", "image", "audio", "tts", "live"))
                and "generateContent" in model.get("supportedGenerationMethods", [])):
            return name
    raise RuntimeError("Gemini API에서 사용할 수 있는 텍스트 모델을 찾지 못했어요.")


def answer(prompt, stop=None, timeout=60):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini 팀원 연결에 Google AI Studio의 GEMINI_API_KEY가 필요해요.")
    if stop and stop.is_set():
        raise RuntimeError("Gemini 팀원 요청이 중단됐어요.")
    call_timeout = max(1, min(30, timeout // 2))
    model = _model(_request("models?pageSize=100", key, call_timeout))
    if stop and stop.is_set():
        raise RuntimeError("Gemini 팀원 요청이 중단됐어요.")
    data = _request(model + ":generateContent", key, call_timeout, {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
    })
    for candidate in data.get("candidates", []):
        if candidate.get("finishReason") not in (None, "STOP"):
            continue
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if text:
            return text, model.removeprefix("models/")
    raise RuntimeError("Gemini API가 확인 가능한 텍스트 응답을 반환하지 않았어요.")

def meeting_members(order, available, selected, active, override):
    """Eligible account-backed editors for the selected Nexus team."""
    chosen = {who for who in selected if isinstance(who, str)} if isinstance(selected, list) else None
    return [who for who in order if available.get(who)
            and (chosen is None or who in chosen or who in (active, override))]

def assistants(members, lead):
    return [who for who in dict.fromkeys(members) if who != lead]
