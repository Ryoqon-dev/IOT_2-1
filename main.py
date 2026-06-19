"""Project_F 스마트 헬스장 모니터링 프로그램의 실행 진입점."""

from project_f_features import main as run_project_f


def run():
    """기능 구현 모듈의 main 함수를 호출하는 함수."""
    return run_project_f()


if __name__ == "__main__":
    raise SystemExit(run())
