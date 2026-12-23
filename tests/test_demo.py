"""Uji basis data demo: sintetis seluruhnya dan cukup untuk mengisi kedua dasbor."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pukat import basis, demo, jaringan, papan


class UjiDemo(unittest.TestCase):
    def test_demo_sintetis_dan_mengisi_dasbor(self):
        with tempfile.TemporaryDirectory() as d:
            jalur = Path(d) / "demo.db"
            self.assertEqual(demo.bangun(jalur), 605)                  # benih tetap -> jumlah tetap
            kon = basis.buka(jalur)
            self.addCleanup(kon.close)
            inang = [k.split("/")[0] for (k,) in kon.execute("SELECT kanonik FROM kandidat")]
            self.assertTrue(all(i.endswith(".test") for i in inang))       # tak satu pun domain nyata
            with mock.patch.dict(os.environ):
                os.environ.pop("PUKAT_LOKET_BUKA", None)
                h = papan.data_hidup(kon)
            self.assertIsNone(h["loket"])                                   # tanpa jendela lomba bawaan
            self.assertGreater(len(h["antrean_teratas"]), 20)
            tipe = {s["tipe"] for g in jaringan.graf(kon)["graf"].values() for s in g["simpul"]}
            self.assertTrue({"akun", "repo", "domain"} <= tipe)


if __name__ == "__main__":
    unittest.main()
