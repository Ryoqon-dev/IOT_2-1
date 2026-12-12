"""국민체력100의 실내 자전거 및 대체 운동 영상 링크를 제공한다."""

import json
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import urlopen

VIDEO_API_URL = "https://apis.data.go.kr/B551014/SRVC_TODZ_VDO_PKG/TODZ_VDO_TRNG_VIDEO_I"


@dataclass(frozen=True)
class ExerciseVideo:
    title: str
    url: str


# 키가 없거나 API 응답을 받지 못했을 때 국민체력100의 공개 영상을 연다.
BIKE_VIDEO = ExerciseVideo("실내 자전거타기", "https://www.youtube.com/watch?v=7q4Qz15toLo")
WALK_VIDEO = ExerciseVideo("걷기", "https://www.youtube.com/watch?v=PtvDeH7B--k")


def fetch_exercise_video(service_key, exercise_name, tool_name=None):
    """운동명이 일치하는 첫 번째 영상 링크를 조회한다."""
    params = {
        "serviceKey": unquote(service_key),
        "pageNo": 1,
        "numOfRows": 10,
        "resultType": "JSON",
        "trng_nm": exercise_name,
    }
    if tool_name:
        params["tool_nm"] = tool_name

    with urlopen(f"{VIDEO_API_URL}?{urlencode(params)}", timeout=4) as response:
        data = json.load(response)

    payload = data.get("response", data)
    if str(payload["header"]["resultCode"]) not in {"0", "00", "0000"}:
        return None

    items = payload["body"].get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]

    search_name = "".join(exercise_name.split())
    for item in items:
        if "".join((item.get("trng_nm") or "").split()) != search_name:
            continue
        url = (item.get("file_url") or "").strip()
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username:
            return ExerciseVideo(exercise_name, url)
    return None


def refresh_exercise_guides(service_key):
    """조회된 링크를 사용하고, 조회에 실패한 운동은 공식 공개 영상으로 안내한다."""
    videos = {}
    matches = 0
    for occupied, reference, tool_name in ((False, BIKE_VIDEO, "실내자전거"), (True, WALK_VIDEO, None)):
        try:
            video = fetch_exercise_video(service_key, reference.title, tool_name)
        except (OSError, HTTPException, KeyError, TypeError, AttributeError, ValueError):
            # 요청 URL에 인증키가 포함되므로 예외 내용은 출력하지 않는다.
            video = None
        if video is not None:
            matches += 1
        videos[occupied] = video or reference

    print(f"[정보] 국민체력100 OpenAPI 영상 {matches}개 · 기본 공개 영상 {len(videos) - matches}개")
    return videos
