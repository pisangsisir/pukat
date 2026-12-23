"""Skema SQLite, migrasi, dan pembukaan koneksi."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
DB_BAWAAN = AKAR / "data" / "pukat.db"
WIB = timezone(timedelta(hours=7))
VERSI = 1
# Ambang terkunci: nilai, tanggal, dan alasan tercatat di pukat/ambang.json (ikut versi)
AMBANG_LENGKAP = json.loads((AKAR / "pukat" / "ambang.json").read_text(encoding="utf-8"))
AMBANG = {k: v["nilai"] for k, v in AMBANG_LENGKAP.items()}

SKEMA = """
CREATE TABLE IF NOT EXISTS kandidat (
  id INTEGER PRIMARY KEY,
  tautan TEXT NOT NULL,
  kanonik TEXT NOT NULL,
  lajur INTEGER NOT NULL CHECK (lajur BETWEEN 1 AND 7),
  skor REAL CHECK (skor IS NULL OR skor BETWEEN 0 AND 1),
  kategori TEXT CHECK (kategori IS NULL OR kategori IN ('judol','penipuan','pinjol','bukan')),
  alasan TEXT,
  bukti_json TEXT,
  ditemukan_pada TEXT NOT NULL,
  hidup_terakhir TEXT,
  UNIQUE(kanonik)
);
CREATE TABLE IF NOT EXISTS entri (
  id INTEGER PRIMARY KEY,
  kandidat_id INTEGER NOT NULL REFERENCES kandidat(id),
  dikirim_pada TEXT NOT NULL,
  dikirim_oleh TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('menunggu','valid','duplikat','ditolak')),
  alasan_panitia TEXT,
  diperbarui_pada TEXT
);
CREATE TABLE IF NOT EXISTS bandar (id INTEGER PRIMARY KEY, nama TEXT, catatan TEXT);
CREATE TABLE IF NOT EXISTS sidik (
  kandidat_id INTEGER REFERENCES kandidat(id),
  jenis TEXT CHECK (jenis IN ('favicon','gtm','san','asn','js','dom')),
  nilai TEXT,
  bandar_id INTEGER REFERENCES bandar(id)
);
CREATE INDEX IF NOT EXISTS idx_sidik ON sidik(jenis, nilai);
CREATE TABLE IF NOT EXISTS kursor (sumber TEXT PRIMARY KEY, posisi TEXT, diperbarui_pada TEXT);
"""


def sekarang() -> str:
    """Waktu kini, ISO 8601 WIB."""
    return datetime.now(WIB).isoformat(timespec="seconds")


def buka(jalur=DB_BAWAAN) -> sqlite3.Connection:
    if str(jalur) != ":memory:":
        Path(jalur).parent.mkdir(parents=True, exist_ok=True)
    kon = sqlite3.connect(jalur)
    kon.row_factory = sqlite3.Row
    kon.execute("PRAGMA foreign_keys=ON")
    kon.execute("PRAGMA journal_mode=WAL")
    if kon.execute("PRAGMA user_version").fetchone()[0] < VERSI:
        kon.executescript(SKEMA)
        kon.execute(f"PRAGMA user_version={VERSI}")
    return kon
