#!/usr/bin/env node
// Membuat basis demo, menyuntikkan teks jahat ke data "hasil panen", lalu membuka kedua papan.
// Gagal bila teks itu dieksekusi, ada galat konsol, atau ada permintaan keluar. Dari akar repo:
//   node .claude/skills/verify/cek_papan.js [folder-tangkapan-layar]
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

const AKAR = path.resolve(__dirname, '../../..');
const PY = process.env.PYTHON || 'python3';
const KELUAR = path.resolve(process.argv[2] || fs.mkdtempSync(path.join(os.tmpdir(), 'pukat-ui-')));
// Tanpa karakter "/" supaya ikut terbawa ke nama akun (yang dipotong di "/" pertama).
const JAHAT = `<img src=x onerror="window.__disusupi=1">"'`;
const SUNTIK = `
import sqlite3, sys
k = sqlite3.connect(sys.argv[1]); j = sys.argv[2]
k.execute("UPDATE kandidat SET kanonik = kanonik || ?, alasan = ?", (j, j))
k.execute("UPDATE kandidat SET bukti_json = json_set(COALESCE(bukti_json,'{}'), '$.alasan_singkat', ?)", (j,))
k.execute("UPDATE kandidat SET bukti_json = json_set(bukti_json, '$.induk', json_extract(bukti_json,'$.induk') || ?) WHERE json_extract(bukti_json,'$.induk') IS NOT NULL", (j,))
k.execute("UPDATE kandidat SET bukti_json = json_set(bukti_json, '$.repo', ? || json_extract(bukti_json,'$.repo')) WHERE json_extract(bukti_json,'$.repo') IS NOT NULL", (j,))
k.execute("UPDATE sidik SET nilai = nilai || ?", (j,))
k.execute("UPDATE bandar SET nama = COALESCE(nama,'') || ?", (j,))
k.execute("UPDATE kursor SET sumber = sumber || ?", (j,))
k.commit()
`;

const tidur = (ms) => new Promise((r) => setTimeout(r, ms));
const portBebas = () => new Promise((ok) => {
  const s = net.createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => ok(port)); });
});

(async () => {
  fs.mkdirSync(KELUAR, { recursive: true });
  const kerja = fs.mkdtempSync(path.join(os.tmpdir(), 'pukat-kerja-'));
  const basis = path.join(kerja, 'demo.db');
  execFileSync(PY, ['-m', 'pukat.demo', '--basis', basis], { cwd: AKAR, stdio: 'ignore' });
  execFileSync(PY, ['-I', '-c', SUNTIK, basis, JAHAT]);
  const port = await portBebas();
  const alamat = `http://127.0.0.1:${port}`;
  const server = spawn(PY, ['-m', 'pukat.papan', '--layani', '--basis', basis, '--porta', String(port)],
    { cwd: AKAR, stdio: ['ignore', 'pipe', 'pipe'] });
  let logServer = '';
  server.stdout.on('data', (d) => { logServer += d; });
  server.stderr.on('data', (d) => { logServer += d; });

  let peramban;
  const galat = [];
  try {
    let siap = false;
    for (let i = 0; i < 60 && !siap && server.exitCode === null; i++) {
      await tidur(250);
      siap = await fetch(`${alamat}/api`).then((r) => r.ok).catch(() => false);
    }
    if (!siap) throw new Error('papan tidak siap dalam 15 detik');

    peramban = await chromium.launch();
    for (const [rute, nama] of [['/', 'ikhtisar'], ['/jaringan', 'jaringan']]) {
      const hal = await peramban.newPage({ viewport: { width: 1440, height: 900 } });
      hal.on('pageerror', (e) => galat.push(`${rute} pageerror: ${e.message}`));
      hal.on('console', (m) => { if (m.type() === 'error') galat.push(`${rute} console: ${m.text()} ${m.location().url}`); });
      hal.on('request', (r) => { if (!r.url().startsWith(alamat) && !r.url().startsWith('data:')) galat.push(`${rute} keluar jaringan: ${r.url()}`); });
      const t0 = Date.now();
      await hal.goto(`${alamat}${rute}`);
      await tidur(2500);
      const msMuat = Date.now() - t0 - 2500;
      if (rute === '/jaringan') {
        // Buka tiap berkas kasus dan klik kartu simpulnya, supaya panel rincian ikut teruji.
        for (let i = 0; i < Math.min(await hal.locator('.kas').count(), 3); i++) {
          await hal.locator('.kas').nth(i).click();
          await tidur(600);
          for (let n = 0; n < Math.min(await hal.locator('g.simpul.kartu').count(), 4); n++) {
            await hal.locator('g.simpul.kartu').nth(n).click({ force: true });
            await tidur(200);
          }
        }
      }
      await hal.screenshot({ path: path.join(KELUAR, `${nama}.png`) });
      if (await hal.evaluate(() => window.__disusupi !== undefined)) throw new Error(`XSS: teks jahat DIEKSEKUSI di ${rute}`);
      const terlihat = await hal.evaluate(() => document.body.innerText.includes('__disusupi'));
      console.log(`${rute}: muat ${msMuat} ms · teks jahat ${terlihat ? 'tampil sebagai teks (aman)' : 'tidak tampil di layar ini'}`);
      await hal.close();
    }
    console.log(`tangkapan layar: ${KELUAR}`);
    if (galat.length) throw new Error(`ada galat di peramban:\n  ${galat.join('\n  ')}`);
    console.log('LULUS: tidak ada eksekusi teks jahat, tanpa galat konsol, tanpa permintaan keluar.');
  } catch (e) {
    console.error(`GAGAL: ${e.message}`);
    console.error(logServer.slice(-2000));
    process.exitCode = 1;
  } finally {
    if (peramban) await peramban.close();
    server.kill();
    fs.rmSync(kerja, { recursive: true, force: true });
  }
})();
