"""Ambang terkunci: setiap ambang punya nilai, tanggal, dan alasan; kode memakai nilai dari berkas."""
import re
import unittest

from pukat import basis, loket, nilai
from pukat.lajur import arus


class UjiAmbang(unittest.TestCase):
    def test_lengkap_dan_bertanggal(self):
        for nama, isi in basis.AMBANG_LENGKAP.items():
            self.assertEqual(set(isi), {"nilai", "sejak", "alasan"}, nama)
            self.assertRegex(isi["sejak"], r"^\d{4}-\d\d-\d\d$", nama)
            self.assertGreater(len(isi["alasan"]), 20, nama)

    def test_kode_memakai_berkas(self):
        a = basis.AMBANG
        self.assertEqual((loket.AMBANG_KIRIM, loket.AMBANG_TINJAU), (a["kirim"], a["tinjau"]))
        self.assertEqual(nilai.MIN_PENANDA_ID, a["penanda_id"])
        self.assertEqual(arus.AMBANG_SIMPAN, a["simpan_ct"])
        self.assertLess(a["tinjau"], a["kirim"])


if __name__ == "__main__":
    unittest.main()
