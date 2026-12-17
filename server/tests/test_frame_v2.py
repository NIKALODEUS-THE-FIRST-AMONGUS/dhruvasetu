"""Contract version 2: the same 50 bytes with the oxygen of the last winch cycle in byte 41."""
import unittest

from dhruvasetu import frame

KEY = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
# Packed by the buoy's own core (firmware/core, DS_REPORT_V2 1): the self-check report of the first
# migration with oxygen 8.3 mg/L. The same program without DS_REPORT_V2 gives the version-1 reference.
REFERENCE_V2 = bytes.fromhex("20010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000053d5c5f32cdd12c9d3")
REFERENCE_V1 = bytes.fromhex("10010405f0d8076bc83d0fd7b031d22d88ff98356009625c544d9226c2fc9cfd500f2607090018000000937f521d02ea16bc")


class VersionTwo(unittest.TestCase):
    def test_reference_decodes(self):
        report = frame.decode(REFERENCE_V2, KEY)
        self.assertTrue(report["tag_ok"])
        self.assertEqual(report["version"], 2)
        self.assertEqual(report["o2_mg_l"], 8.3)
        self.assertEqual(report["backlog"], 0)
        self.assertEqual(report["seq"], 1284)
        self.assertEqual(report["water_temp_c"], -1.2)

    def test_version_one_unchanged(self):
        report = frame.decode(REFERENCE_V1, KEY)
        self.assertTrue(report["tag_ok"])
        self.assertEqual(report["version"], 1)
        self.assertNotIn("o2_mg_l", report)
        self.assertEqual(frame.encode({k: v for k, v in report.items() if k not in ("tag_ok", "version", "type")}, KEY), REFERENCE_V1)

    def test_encode_round_trip(self):
        report = frame.decode(REFERENCE_V2, KEY)
        sample = {k: v for k, v in report.items() if k not in ("tag_ok", "version", "type")}
        self.assertEqual(frame.encode(sample, KEY, version=2), REFERENCE_V2)
        sample["o2_mg_l"] = None
        self.assertIsNone(frame.decode(frame.encode(sample, KEY, version=2), KEY)["o2_mg_l"])
        sample["backlog"] = 300
        self.assertEqual(frame.decode(frame.encode(sample, KEY, version=2), KEY)["backlog"], 255)


if __name__ == "__main__":
    unittest.main()
