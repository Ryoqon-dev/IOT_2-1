"""운동 기구의 연속 감지 결과를 확정 상태로 변환한다."""

from dataclasses import dataclass

from project_f_common import (
    EMPTY_CONFIRM_SECONDS,
    OCCUPIED_CONFIRM_SECONDS,
    OCCUPIED_THRESHOLD,
)

OBSERVATION_TIMEOUT_SECONDS = 5.0


@dataclass
class EquipmentState:
    confirmed: int | None = None
    pending: int | None = None
    pending_since: float = 0.0
    last_observed_at: float | None = None

    def reset(self):
        self.confirmed = None
        self.pending = None
        self.last_observed_at = None

    def observe(self, occupied_probability, now):
        """새 관측을 처리하고 아직 확정되지 않은 상태의 진행 시간을 반환한다."""
        if self.last_observed_at is not None and now - self.last_observed_at >= OBSERVATION_TIMEOUT_SECONDS:
            self.reset()
        self.last_observed_at = now

        detected = int(occupied_probability >= OCCUPIED_THRESHOLD)
        if detected == self.confirmed:
            self.pending = None
            return None, 0.0, 0.0

        if detected != self.pending:
            self.pending = detected
            self.pending_since = now

        elapsed = now - self.pending_since
        required = OCCUPIED_CONFIRM_SECONDS if detected else EMPTY_CONFIRM_SECONDS
        if elapsed >= required:
            self.confirmed = detected
            self.pending = None
            return None, 0.0, 0.0

        return ("Occupied" if detected else "Empty"), elapsed, required
