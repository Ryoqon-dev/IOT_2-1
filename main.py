"""Project_F 스마트 헬스장 모니터링 프로그램의 실행 진입점."""

def run(argv=None):
    """기능 구현 모듈의 main 함수를 호출하는 함수."""
    from project_f_features import main

    return main(argv)


if __name__ == "__main__":
    import os
    import sys

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            if not stream.isatty() and not os.environ.get("PYTHONIOENCODING"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
            else:
                stream.reconfigure(errors="backslashreplace")

    try:
        from project_f_common import ensure_project_venv

        ensure_project_venv(__file__)
        raise SystemExit(run())
    except ValueError as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        raise SystemExit(1) from None
