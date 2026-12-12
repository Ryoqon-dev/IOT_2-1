import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import project_f_features as monitor
from project_f_state import EquipmentState


class EquipmentStateTests(unittest.TestCase):
    def test_startup_requires_ten_seconds_for_either_state(self):
        for probability, expected in ((0.05, 0), (0.90, 1)):
            with self.subTest(probability=probability):
                tracker = EquipmentState()
                for now in (0, 4, 8, 9.9):
                    tracker.observe(probability, now)
                    self.assertIsNone(tracker.confirmed)
                tracker.observe(probability, 10)
                self.assertEqual(tracker.confirmed, expected)

    def test_brief_confidence_change_cancels_pending_transition(self):
        tracker = EquipmentState(confirmed=1)
        for now in (0, 4, 8):
            tracker.observe(0.02, now)
        tracker.observe(0.98, 9)
        self.assertEqual(tracker.observe(0.02, 10), ("Empty", 0.0, 10.0))
        self.assertEqual(tracker.confirmed, 1)

    def test_gap_or_prediction_failure_requires_reconfirmation(self):
        tracker = EquipmentState(confirmed=1)
        tracker.observe(0.94, 1)
        self.assertEqual(tracker.observe(0.94, 6), ("Occupied", 0.0, 10.0))
        self.assertIsNone(tracker.confirmed)
        tracker.observe(0.94, 10)
        tracker.reset()
        self.assertEqual(tracker.observe(0.94, 14), ("Occupied", 0.0, 10.0))


class SerialMonitoringTests(unittest.TestCase):
    def test_state_messages_turn_off_unknown_and_unconfigured_leds(self):
        bridge = monitor.BluetoothSerialBridge("COM4", 9600, 0)
        with patch.object(bridge, "send_command") as send, patch.object(monitor, "LED_EQUIPMENT_COUNT", 3):
            bridge.send_states([1, None, 0, 1])
            send.assert_called_with("M:1-0-", remember_state=True)
            bridge.send_states([0])
            send.assert_called_with("M:0---", remember_state=True)
            bridge.send_states([])
            send.assert_called_with("M:----", remember_state=True)

    def test_reconnect_replays_live_state_only(self):
        for age in (0.5, 8):
            with self.subTest(age=age):
                bridge = monitor.BluetoothSerialBridge("COM4", 9600, 0)
                bridge.last_state_command = "M:1000"
                bridge.last_state_at = 10
                connected = Mock()
                clock = SimpleNamespace(monotonic=Mock(return_value=10 + age))
                with patch.object(monitor.serial, "Serial", return_value=connected), \
                     patch.object(bridge.stop_event, "wait", return_value=False), \
                     patch.object(monitor, "time", clock), \
                     patch.object(bridge, "_write_command") as write:
                    self.assertTrue(bridge.open_serial())
                    if age < 1:
                        write.assert_called_once_with(connected, "M:1000")
                    else:
                        write.assert_not_called()
                bridge.stop()

    def test_monitor_refreshes_status_and_clears_failed_roi(self):
        dashboard = Mock()
        bridge = Mock()
        stop = Mock(is_set=lambda: False)
        frame = np.zeros((10, 10, 3), dtype=np.uint8)
        probabilities = np.array([0.01, 0.99])
        loop_times = iter([0, 0, 4, 4, 8, 8, 10, 10, 10.5, 10.5, 11.1, 11.1, 11.3])
        api = {
            "read_camera_frame": Mock(return_value=frame),
            "classify_roi": Mock(side_effect=[probabilities] * 6 + [ValueError("invalid ROI")]),
            "time": SimpleNamespace(monotonic=loop_times.__next__),
        }
        with patch.multiple(monitor, **api), \
             patch.object(monitor, "print", create=True), \
             patch.object(monitor.cv2, "imshow"), \
             patch.object(monitor.cv2, "waitKey", return_value=-1), \
             patch.object(monitor.cv2, "getWindowProperty", side_effect=[1] * 6 + [0]):
            monitor.monitor_frames(None, [(0, 0, 10, 10)], (None, ["0 Empty", "1 Occupied"], 1), dashboard, bridge, stop)

        self.assertEqual([call.args[0] for call in bridge.send_states.call_args_list],
                         [[None], [None], [None], [1], [1], [None]])
        dashboard.update_equipment.assert_called_with(0, None, None)
