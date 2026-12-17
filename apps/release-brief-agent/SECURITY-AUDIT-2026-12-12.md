# Security Audit — release-brief-agent (12 Des 2026)

Metode: full audit gaya Cloudflare security-audit-skill, dijalankan tangan kanan internal
(4 wilayah: auth/secrets/config · input/injection/path · supply-chain lokal · threat model +
verifikasi independen/second-check). Read-only, tanpa API berbayar, tanpa dependency check
eksternal (OSV dilewati sesuai pagar lokal), kode target tidak dijalankan.

## Vonis

**Tidak ada temuan Critical/High/Medium. Maksimum Low.**
Postur sehat untuk kelasnya: tool tunggal READ_ONLY + idempotent, changelog deterministik
terpisah dari narasi model, nol secret hardcoded, direktori config `.openminion/` izin 700.
Prompt injection tidak bisa memicu aksi/menulis file — dampak maksimum narasi brief menyesatkan.

Hitungan final: **Critical 0 · High 0 · Medium 0 · Low 8 · Info 9** (termasuk 2 temuan
baru wilayah 4; 1 klaim Medium diturunkan ke Low oleh second-check, 1 kandidat ditolak
sebagai kerentanan).

## Threat model ringkas

- **Aset:** kredensial provider di `.openminion/`; isi commit (bisa repo private);
  integritas brief terbit; file lokal operator; mesin operator saat `pip install`.
- **Aktor:** operator/judge (trusted); penulis commit (semi-trusted, bisa pihak ketiga);
  provider/model (semi-trusted, output tak terpercaya); penyerang supply-chain PyPI;
  pembaca brief/repo publik.
- **Batas kepercayaan:** file input → prompt (`src/agent.py:64,73-74`); lokal → provider
  eksternal; output model → terminal/file (`src/agent.py:84-88`); PyPI → venv
  (`requirements.txt:1`); folder lokal → publikasi git/zip.
- **Bukan ancaman:** penyerang remote (tidak ada server/auth surface), privilege
  escalation, multi-tenancy, DoS publik, operator jahat ke mesinnya sendiri.

## Temuan Low (final, terverifikasi silang)

1. **`.gitignore` belum menutup `.env`/`*.pem`/`*.key`/output brief** — `.gitignore:1-3`
   hanya `.venv/`, `.openminion/`, `__pycache__/`. Brief repo private bisa ikut ter-commit.
   Fix: tambah `.env`, `.env.*` (kecuali `.env.example`), `*.pem`, `*.key`, `/brief.md`, `*.log`.
2. **Folder belum repo git sendiri** — berada di dalam repo home; `git add` ceroboh atau
   zip manual bisa menyeret `.openminion/` (config provider) dan `.venv/`.
   Fix: `git init` di folder ini, verifikasi `git ls-files` bersih, publikasi hanya file ter-track.
3. **Prompt injection dari isi commit** — `src/agent.py:73-74` commit ditempel mentah,
   `INSTRUCTIONS` (`:22-29`) tak menyatakan commit data tak terpercaya. Penulis commit
   pihak ketiga bisa membuat narasi menyembunyikan breaking change / menyisipkan link.
   Fix: satu kalimat klausul untrusted-data + delimiter jelas.
4. **Markdown/HTML injection ke brief** — `src/tools.py:91-97` subject/scope/version
   verbatim (link phishing, image beacon, heading palsu; bukan XSS di GitHub).
   Fix: escape markdown/HTML atau code-span; validasi `--version`.
5. **Transitive dependency tak terkunci, tanpa hash** — `requirements.txt:1` hanya
   `openminion==0.1.25` (direct ter-pin eksak, sha256 wheel pernah diverifikasi manual).
   Diklaim Medium, **diturunkan Low** oleh second-check: demo CLI lokal, install sekali,
   likelihood rendah. Naik Medium bila install massal/CI/produksi.
   Fix: lockfile + `--require-hashes`.
6. **Tanpa LICENSE** — hak pakai/salin tak jelas bagi juri/pengguna (legal, bukan celah).
   Fix: tambah LICENSE (MIT/Apache-2.0) + sebut di README.
7. **Session-id default tetap `release-brief-demo`** (`src/agent.py:59`) — bila SDK
   menyimpan konteks per sesi, run antar-repo/judge di mesin sama bisa tercampur.
   Fix: session-id unik per run (UUID/timestamp).
8. **Output model verbatim jalur injeksi kedua** — `src/agent.py:84-88` menempel
   `result.text` apa adanya; menutup `tools.py` saja tidak menutup jalur ini.
   Fix: escape/saring link-HTML-escape pada output sebelum ditulis/dicetak.

## Info

- Docs mengungkap nama model/quirk proxy (base-url sudah diredaksi) — fingerprinting saja.
- README tanpa peringatan jangan commit config `.openminion/` (`README.md:36`).
- Input file tak terbatas ukuran (`src/agent.py:64`) — self-DoS/biaya token; cap murah di
  `parse_commits` (≤1 MiB, ≤10.000 baris) disarankan. Regex bukan ReDoS.
- Terminal escape injection via subject (`src/agent.py:85` print verbatim).
- `--out` overwrite/symlink (`src/agent.py:87-88`) — **ditolak sebagai kerentanan** CLI
  lokal (path pilihan operator); hardening opsional `--force`.
- Tanpa peringatan commit terkirim ke provider eksternal — satu baris README.
- Tanpa tautan resmi PyPI di README; versi Python tak dipin (`README.md:34` python3.11,
  sintaks butuh ≥3.10, artefak 3.12) — kompatibilitas.
- Pesan error provider dicetak verbatim (`src/agent.py:78`); import SDK di luar `try`
  membuat pesan ramah "SDK not installed" tak tercapai (robustness).

## Kontrol positif terverifikasi

- Nol secret/token/API key hardcoded (grep pola secret bersih); key tak pernah disentuh
  kode aplikasi, murni `openminion setup` eksternal.
- Tool READ_ONLY + idempotent; tidak ada subprocess/eval/exec/pickle di `src/`.
- Examples sintetis; tidak ada binary/blob mencurigakan, symlink, atau file executable.
- Direct dependency exact-pin; install via venv + `python -m pip`, tanpa curl|sh/sudo.

## Wajib sebelum repo publik (murah, urut prioritas)

1. Lengkapi `.gitignore` + `git init` di folder ini + verifikasi `git ls-files` bersih
   dari `.openminion/`/`.venv/` (temuan 1–2).
2. Klausul untrusted-data + delimiter commit di prompt (temuan 3).
3. Session-id unik per run (temuan 7).
4. LICENSE (temuan 6) dan lockfile ber-hash (temuan 5).
5. Escape markdown output brief + cap input (temuan 4, 8, Info) — sekalian jalan.
