"""Offline only: ordering contract for a future SD-to-SD round trip.

Events represent independently confirmed postconditions, not commands.
Unbinding FatFs alone is not evidence of an idle controller or OEM consent.
No register access, card I/O or firmware linkage.
"""

import unittest


class Handoff:
    steps = (
        'file_closed', 'volume_unmounted', 'disk_detached',
        'host_queue_drained', 'host_dma_idle', 'host_irq_quiescent',
        'exclusive_grant', 'guest_reinitialized', 'guest_read_only',
        'guest_closed', 'guest_dma_idle', 'guest_irq_quiescent',
        'host_restored', 'card_identity_and_capacity_match', 'host_resumed',
    )

    def __init__(self):
        self.next = 0
        self.stopped = False

    def confirm(self, event, success=True):
        if (self.stopped or not success or self.next == len(self.steps)
                or event != self.steps[self.next]):
            self.stopped = True
            return False
        self.next += 1
        return True


class TestReuse(unittest.TestCase):
    def test_round_trip(self):
        state = Handoff()
        for event in state.steps:
            self.assertTrue(state.confirm(event))
        self.assertFalse(state.confirm('guest_read_only'))

    def test_failed_or_out_of_order_evidence_latches_stop(self):
        for index, expected in enumerate(Handoff.steps):
            for event in (*Handoff.steps, 'write', 'timeout', 'card_changed'):
                with self.subTest(expected=expected, event=event):
                    state = Handoff()
                    for prior in state.steps[:index]:
                        self.assertTrue(state.confirm(prior))
                    self.assertFalse(state.confirm(event, success=event != expected))
                    self.assertFalse(state.confirm(expected))
                    self.assertEqual(index, state.next)


if __name__ == '__main__':
    unittest.main()
