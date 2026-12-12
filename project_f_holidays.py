"""대시보드에 표시할 한국 공휴일 정보를 조회한다."""

import json
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from urllib.request import Request, urlopen

KST = timezone(timedelta(hours=9))
HOLIDAY_URL = "https://nagerholidays.com/api/v4/Holidays/KR/{year}"


def holiday_summary(today=None):
    """한국 날짜 기준으로 오늘 또는 올해의 다음 전국 공휴일을 반환한다."""
    today = today or datetime.now(KST).date()
    request = Request(
        HOLIDAY_URL.format(year=today.year),
        headers={
            "Accept": "application/json",
            "User-Agent": "Project-F/1.0 (https://github.com/Ryoqon-dev/IOT_2-1)",
        },
    )
    prefix = f"공휴일 · {today:%m/%d} 기준"
    try:
        with urlopen(request, timeout=4) as response:
            holidays = json.load(response)
        if not isinstance(holidays, list) or not holidays:
            raise ValueError("공휴일 목록이 비어 있거나 응답 형식이 올바르지 않습니다.")

        upcoming = []
        for holiday in holidays:
            if holiday["nationalHoliday"] and "Public" in holiday["holidayTypes"]:
                holiday_date = date.fromisoformat(holiday["date"])
                if holiday_date >= today:
                    upcoming.append((holiday_date, holiday["name"]))
    except (OSError, HTTPException, KeyError, TypeError, ValueError) as exc:
        print(f"[경고] Nager.Date 공휴일 조회 실패: {exc}")
        return f"{prefix} · 조회 불가"

    if not upcoming:
        return f"{prefix} · 올해 남은 공휴일 없음"
    next_date, name = min(upcoming, key=lambda item: item[0])
    if next_date == today:
        return f"{prefix} · 오늘 {name}"
    return f"{prefix} · 다음 {next_date:%m/%d} {name}"
