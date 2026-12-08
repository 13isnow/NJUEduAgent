import unittest

from njueagent.speech.data import Event
from njueagent.speech.interactive_chat_cfg import AudioIOCfg, DetectorCfg
from njueagent.speech.voice_in import TurnDetector


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.audio = AudioIOCfg(sample_rate=8000, frame_ms=10)
        self.cfg = DetectorCfg(start_ms=15, interrupt_ms=30, silence_ms=20, preroll_ms=10,
                               min_voice_ms=30, max_turn_ms=80, tail_ms=10)
        self.det = TurnDetector(self.cfg, self.audio)

    def push(self, index, voiced=True, busy=False):
        return self.det.push(bytes([index]) * self.audio.frame_bytes, voiced, busy=busy)

    def test_onset_preroll_internal_pause_and_tail(self):
        seq = [False, False, True, True, False, True, False, False]
        events = [e for i, v in enumerate(seq) if (e := self.push(i, v))]
        self.assertEqual([e.kind for e in events], [Event.START, Event.END])
        self.assertEqual(events[-1].pcm, b"".join(bytes([i]) * self.audio.frame_bytes for i in range(1, 7)))

    def test_busy_requires_consecutive_speech(self):
        for v in (True, True, False, True, True):
            self.assertIsNone(self.push(1, v, busy=True))
        self.assertEqual(self.push(1, busy=True).kind, Event.START)

    def test_gap_discards_partial_turn_and_history(self):
        self.push(1)
        self.assertEqual(self.push(1).kind, Event.START)
        self.assertEqual(self.det.push(None, False, busy=False).kind, Event.INPUT_GAP)
        self.assertIsNone(self.push(2))
        self.assertEqual(self.push(2).kind, Event.START)
        self.push(2)
        self.push(0, False)
        self.assertEqual(self.push(0, False).pcm, bytes([2]) * (3 * self.audio.frame_bytes) + bytes(self.audio.frame_bytes))

    def test_short_and_long(self):
        events = [e.kind for v in (True, True, False, False) if (e := self.push(1, v))]
        self.assertEqual(events, [Event.START, Event.TOO_SHORT])
        events = [e.kind for _ in range(12) if (e := self.push(1))]
        self.assertEqual(events, [Event.START, Event.TOO_LONG])
        self.push(0, False)
        self.push(0, False)
        self.assertIsNone(self.push(1))
        self.assertEqual(self.push(1).kind, Event.START)
