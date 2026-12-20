import unittest

if __package__:
    from .detector import analyze
else:
    from detector import analyze


def samples(*values):
    return [dict(ts=i * 3000, boot_id="a", seq=i, temp=t, temp_valid=t is not None)
            for i, t in enumerate(values, 1)]


class DetectorTests(unittest.TestCase):
    def test_isolated_spike_and_recovery(self):
        rows = samples(27, 27.1, 33.5, 27)
        original = [row.copy() for row in rows]
        start, normal, spike, back = analyze(rows)
        self.assertEqual(start["status"], "warming")
        self.assertFalse(normal["forest_alert"])
        self.assertTrue(spike["forest_alert"])
        self.assertFalse(spike["range_alert"])
        self.assertEqual(spike["residual_c"], 6.47)
        self.assertEqual(back["expected_c"], 27.03)
        self.assertEqual(back["status"], "normal")
        self.assertEqual(rows, original)

    def test_reset_boundaries(self):
        for change in ({"boot_id": "b"}, {"ts": 33001}, {"seq": 1}):
            rows = samples(27, 21)
            rows[1].update(change)
            self.assertEqual(analyze(rows)[1]["status"], "warming")

    def test_invalid_readings_and_threshold(self):
        out = analyze(samples(None, 27, float("nan"), 61, 25.8))
        self.assertEqual([r["status"] for r in out], ["invalid", "warming", "invalid", "alert", "normal"])
        self.assertTrue(out[3]["range_alert"])
        self.assertEqual(out[4]["residual_c"], -1.2)

    def test_sustained_shift(self):
        out = analyze(samples(27, 29, 29.1, 28.9, 29))
        self.assertEqual([r["status"] for r in out], ["warming", "alert", "alert", "alert", "normal"])


if __name__ == "__main__":
    unittest.main()
