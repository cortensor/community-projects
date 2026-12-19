> **English:** this is the Malay README. The full README in English is [README.md](README.md).

<p align="center"><img src="brand/logo-512.png" width="112" height="112" alt="Follow-Through"></p>

<h1 align="center">Follow-Through</h1>

<p align="center"><a href="https://github.com/aimanmalib/followthrough/actions/workflows/ci.yml"><img src="https://github.com/aimanmalib/followthrough/actions/workflows/ci.yml/badge.svg" alt="CI"></a> <a href="https://github.com/aimanmalib/followthrough/releases/latest"><img src="https://img.shields.io/github/v/release/aimanmalib/followthrough" alt="Keluaran terkini"></a> <a href="https://github.com/aimanmalib/followthrough/blob/main/LICENSE"><img src="https://img.shields.io/github/license/aimanmalib/followthrough" alt="Lesen: MIT"></a> <a href="https://pypi.org/project/openminion/0.1.27/"><img src="https://img.shields.io/badge/OpenMinion%20SDK-0.1.27-1c1f26" alt="Dibina atas OpenMinion SDK 0.1.27"></a></p>

<p align="center"><b>Your CONTRIBUTING follow-up rules, applied every day, with a human approving every comment.</b> · <i>Peraturan susulan CONTRIBUTING anda, dijalankan setiap hari, dengan manusia meluluskan setiap komen.</i><br>
<a href="https://youtu.be/-dhE8pWmJqM">▶︎ video demo, 154 s</a> · <a href="https://aimanmalib.github.io/followthrough/ms/">halaman demo</a> · <a href="https://aimanmalib.github.io/followthrough/ms/check/">semak satu benang dalam pelayar</a> · <a href="#cuba-tanpa-kunci-satu-arahan">demo satu arahan</a> · <a href="#jalankan-pada-repositori-anda-dua-langkah">jalankan pada repo anda</a> · <a href="#cara-follow-through-memakai-openminion-sdk">cara ia memakai OpenMinion</a> · <a href="README.md">English</a> · <a href="CHANGELOG.md">changelog</a><br>
Dibina di Malaysia oleh <a href="https://aimanmalib.com">Aiman Malib</a> · <a href="https://sasateguh.com">Sasa Teguh</a></p>

**17 Disember 2026 (UTC): 472 benang terbuka dalam openminion/openminion. 19 perlu susulan, 30 menunggu penyelenggara, 68 boleh disemak dalam keluaran terkini.** [Lihat senarai](https://aimanmalib.github.io/followthrough/ms/openminion/) · 976 permintaan GitHub, semuanya `GET`, 0 tulisan.

## Juri dalam 2 minit

- ▶︎ [Video demo, 154 s](https://youtu.be/-dhE8pWmJqM) (Inggeris): hasil beku bagi openminion/openminion, satu benang dijejak hingga pull request miliknya, kemudian pintu kelulusan pada repo kotak pasir. Disemak: 48 daripada 50 baris hasil itu yang meminta seseorang bertindak sepadan dengan rekod GitHub tentang siapa bertindak terakhir dan bila; tiada yang bercanggah, dan 2 benang dipadam selepas hasil dibekukan ([`scripts/check_results.py`](scripts/check_results.py), 18 Disember 2026 UTC).
- Jalankan tanpa kunci: [`demo/run.sh`](demo/run.sh) hanya perlukan Docker dan memainkan semula 86 jawapan model yang dirakam, tanpa rangkaian. [Satu baris `uvx`](#hidup-tanpa-kunci-model-satu-baris) menyapu openminion/openminion secara hidup dengan token GitHub sahaja. Atau [semak satu benang dalam pelayar anda](https://aimanmalib.github.io/followthrough/ms/check/): fail peraturan yang sama berjalan melalui Pyodide dan membaca benang itu dari GitHub tanpa log masuk.
- Enam dapatan OpenMinion difailkan di huluan (#1220 hingga #1223, #1245, dan #1293 dari ukuran Portal Cortensor); lima ada skrip tanpa kunci dalam [`repro/`](repro/README.md). Pembaikan dicadangkan dalam #1231, #1232, #1246, #1271 dan #1296, belum digabung: [kedudukan setiap satu](#huluan).
- Yang belum menjadi: persetujuan label 0.171, 0.204 dan 0.195 berbanding sasaran 0.80. Setiap angka ada dalam [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md); [`JUDGES.md`](JUDGES.md) memberi bukti bagi setiap kriteria penilaian (Inggeris).

<p align="center"><a href="https://aimanmalib.github.io/followthrough/ms/openminion/"><img src="docs/images/results-phone-ms-dark.png" width="300" alt="Halaman hasil dalam Bahasa Melayu pada iPhone 13, skema gelap: openminion/openminion pada 17 Disember 2026 (UTC), 472 benang terbuka, 19 susulan perlu dihantar, 30 menunggu penyelenggara dan 68 sedia untuk disahkan"></a></p>

Follow-Through menjalankan peraturan susulan dalam CONTRIBUTING sesebuah repositori setiap hari: ia membaca setiap
benang isu yang berubah, menentukan siapa menunggu siapa, mendraf susulan yang akan ditulis oleh penyelenggara,
menunggu manusia meluluskannya, dan tidak pernah menghantar peringatan yang sama dua kali.

Repositori yang sibuk menulis peraturan ini, kemudian menjejaknya dengan tangan. Repositori OpenMinion menerima
188 isu dan 318 pull request dalam 31 hari hingga 17 November 2026, dan mempunyai 107 item terbuka pada 18 November.
CONTRIBUTING-nya menetapkan susulan selepas 7 hari kalendar tanpa jawapan, meminta kemas kini bila tarikh yang
dipersetujui terlepas, memberi 3 hari kalendar selepas susulan sebelum kerja diambil alih, dan mengekalkan isu yang
dibaiki terbuka dengan `status:awaiting-release` sehingga pembaikan disahkan dalam keluaran. Follow-Through menukar
ayat-ayat itu menjadi tindakan bertarikh, dan setiap tarikh yang dipaparkan boleh dijejak kepada komen sebenar.
Bot stale menutup benang ikut umur; Follow-Through membaca setiap benang untuk mencari siapa menunggu siapa, mendraf
susulan yang diminta panduan itu, dan tidak menutup apa-apa.

> **Tidak rasmi.** Tiada kaitan dengan, sokongan atau pengesahan daripada pasukan OpenMinion atau Cortensor. Ia membaca
> data GitHub awam dengan permintaan GET sahaja dan tidak mengepos ke mana-mana kecuali repositori dalam senarai benar,
> selepas manusia bersetuju.

Dibina untuk **Cortensor Hackathon #5** (November hingga Disember 2026) sebagai ejen atas OpenMinion SDK.

## Ciri

- **Siapa menunggu siapa.** Satu subagen OpenMinion bagi setiap benang yang berubah memulangkan keadaan benang
  bertaip: menunggu penyelenggara, penyumbang, keluaran, tiada sesiapa, atau tidak jelas.
- **Petikan mesti wujud.** Setiap tarikh yang dipakai model datang bersama petikan yang mesti wujud kata demi kata
  dalam satu komen sebenar, dan tarikh itu mesti masa komen tersebut. Jika tidak, bacaan ditolak, benang ditanda
  tidak jelas, dan penolakan dikira.
- **Peraturan, bukan tekaan.** Lima tindakan datang daripada peraturan berketentuan dengan jam yang boleh ditetapkan
  (`--now`). Tetingkap, label, model, harga dan had berada dalam `config/*.toml`, bukan dalam kod.
- **Draf seperti tulisan penyelenggara.** Paling banyak 120 patah perkataan, memetik langkah CONTRIBUTING, dengan setiap
  tarikh yang dikira dan tanpa @sebutan.
- **Satu laluan tulis.** `post_comment` menyemak fail henti, kemudian senarai benar, kemudian bertanya manusia
  (`allow_once` atau `deny`). Tiada jawapan bermakna tiada pos.
- **Tiada peringatan berulang.** Lejar menahan draf kedua sehingga benang berubah.
- **Had belanja.** USD 1.00 setiap sapuan dan USD 20.00 keseluruhan (`config/budget.toml`).
- **Bahasa Inggeris dan Melayu.** Baris arahan, ringkasan dan halaman HTML-nya menerima `--lang en|ms`.

## Cuba tanpa kunci: satu arahan

Untuk melihat dahulu, [halaman demo](https://aimanmalib.github.io/followthrough/ms/) memaparkan digest bagi repositori
sampel sintetik ([dalam bahasa Inggeris](https://aimanmalib.github.io/followthrough/)), dibina semula dari `main` setiap kali push.
Untuk menjalankannya sendiri:

```sh
demo/run.sh
```

Hanya perlukan Docker. Ia membina imej kecil dan menjalankan saluran sebenar atas repositori sampel sintetik, dengan
setiap jawapan model dimainkan semula dari `fixtures/recorded/`. Bekas itu tiada rangkaian dan tiada kunci; imej
dibuang selepas itu. Permintaan yang tidak pernah dirakam menggagalkan larian dengan beza, bukan menghubungi API.
Panduan demo (bahasa Inggeris): [`demo/README.md`](demo/README.md), dari sapuan ke digest, draf dan kelulusan.

Tanpa Docker, sampel yang sama berjalan atas bacaan tersimpan tanpa model:

```sh
uv sync
uv run followthrough sweep --fixture --lang ms
```

### Hidup, tanpa kunci model: satu baris

```sh
GITHUB_TOKEN=$(gh auth token) uvx --from git+https://github.com/aimanmalib/followthrough followthrough sweep --live --repo openminion/openminion --reader labels --lang ms
```

Perlukan [uv](https://docs.astral.sh/uv/) dan token GitHub (akses baca repositori awam sudah cukup). Pembaca labels
tidak membaca mesej dan tidak memanggil model: label status, tarikh dan aktiviti permintaan tarik memutuskan apa yang
boleh, dan digest menyebut berapa benang dibiarkan tanpa keputusan. Permintaan tarik yang ditulis terakhir oleh
penyelenggara tidak dikira susulan melainkan ia permintaan perubahan. Keluaran, cache dan petikan disimpan dalam folder
tempat arahan dijalankan; `config/` dan `locales/` datang bersama pakej. Untuk repositori lain, salin
[`config/`](config/) ke folder itu dan ubah label serta tempohnya: peraturannya mengikut panduan CONTRIBUTING
openminion/openminion ([ADR 0028](docs/decisions/0028-key-free-live-run.md), bahasa Inggeris).

## Jalankan pada repositori anda: dua langkah

1. Pasang dan tetapkan kunci (Python 3.12 dan [uv](https://docs.astral.sh/uv/)):

   ```sh
   git clone https://github.com/aimanmalib/followthrough && cd followthrough
   uv sync
   export ANTHROPIC_API_KEY=...
   export GITHUB_TOKEN=$(gh auth token)
   ```

2. Sapu, baca ringkasan, semak draf:

   ```sh
   uv run followthrough sweep --live --repo owner/name --draft --lang ms
   uv run followthrough post --repo owner/name --number 42 --draft out/<tarikh>/drafts/42.md
   ```

`post` memaparkan draf dan bertanya `allow_once` atau `deny`. Ia menolak repositori yang tiada dalam
`config/safety.toml` `allow_post_repos`; tambah repositori anda di situ dahulu.

## Cara Follow-Through memakai OpenMinion SDK

Ejen pembaca (`Agent`) memanggil `subagent()` sekali bagi setiap benang yang berubah, dengan `output_type=ThreadState`
(Pydantic). Permintaan tarik terbuka tidak melalui pembaca ini: kod membaca siapa yang bertindak terakhir daripada garis
masanya, dan satu subagen kecil membaca mesej terakhir penyelenggara sahaja, dengan petikan yang mesti wujud dalam
mesej itu. Alat `get_thread` (`@tool(min_scope="READ_ONLY", idempotent=True)`) membaca snapshot tersimpan, bukan
rangkaian. Draf ditulis oleh subagen pendraf. `post_comment` ditanda `@tool(dangerous=True, min_scope="WRITE_SAFE")`
dan dijalankan dengan `approval_callback`. Rajah alir penuh ada dalam [README Inggeris](README.md#how-follow-through-uses-the-openminion-sdk);
apa yang berfungsi dan apa yang patah ada dalam [`BUILDING_BLOCKS.md`](BUILDING_BLOCKS.md).

## Huluan

Dapatan semasa membina atas OpenMinion, dan kedudukan setiap satu. Disemak dengan carian GitHub pada 17 Disember 2026 (UTC), #1293 pada 18 Disember:
jadual ini ada 6 isu (pengarang projek ini memfailkan kesemua 6, #1220 hingga #1223, #1245 dan #1293, semuanya terbuka;
baris terakhir berkaitan dengan #634, difailkan pelapor lain, pada lapisan berbeza) dan 5 pull request pembaikan (semuanya
terbuka, belum digabung) dalam `openminion/openminion`. Pada 17 dan 18 Disember seorang penyelenggara menyemak empat yang pertama
dan meminta perubahan; #1296 dibuka sebagai draf pada 18 Disember. CI huluan belum berjalan pada kelima-limanya (aliran kerja dari fork menunggu kelulusan penyelenggara).

| Dapatan | Penghasilan semula | Isu | Pull request pembaikan | Status |
| --- | --- | --- | --- | --- |
| Pepijat: parameter `@tool` bertaip `datetime` menamatkan giliran sebelum pengendali berjalan | [`tool-datetime-argument`](repro/tool-datetime-argument/README.md) | [#1220](https://github.com/openminion/openminion/issues/1220), terbuka | dicadangkan dalam [#1231](https://github.com/openminion/openminion/pull/1231); perubahan diminta | masih ada dalam 0.1.27; pembaikan sedang disemak |
| Pepijat: `cron run` melaporkan ok tanpa daemon, dan larian tidak pernah bermula | [`cron-run-ok-without-daemon`](repro/cron-run-ok-without-daemon/README.md) | [#1221](https://github.com/openminion/openminion/issues/1221), terbuka | dicadangkan dalam [#1232](https://github.com/openminion/openminion/pull/1232); perubahan diminta | masih ada dalam 0.1.27; pembaikan sedang disemak |
| Soalan prestasi: ejen dengan alat berhias atas satu runtime bergilir satu demi satu | [`shared-runtime-turns-run-one-at-a-time`](repro/shared-runtime-turns-run-one-at-a-time/README.md) | [#1222](https://github.com/openminion/openminion/issues/1222), terbuka (berkaitan: [#371](https://github.com/openminion/openminion/issues/371), ditutup) | tidak dirancang | masih ada dalam 0.1.27; penyelenggara membalas pada 17 Disember |
| Soalan prestasi: giliran pertama serentak atas fail SQLite baharu berlumba pada migrasi | [`concurrent-first-turns-race-on-migrations`](repro/concurrent-first-turns-race-on-migrations/README.md) | [#1223](https://github.com/openminion/openminion/issues/1223), terbuka | dicadangkan dalam [#1271](https://github.com/openminion/openminion/pull/1271); perubahan diminta; disemak semula tanpa kunci, draf | masih ada dalam 0.1.27; dijejak pada 18 Disember kepada tiga pemilik; semakan semula meliputi dua, yang ketiga menunggu keputusan penyelenggara |
| Pepijat: `openminion skill ingest` gagal dengan `UNKNOWN` bila id pengguna tiada entri passwd (`docker run --user 1000`) | satu arahan `docker run` dalam isu; ujian regresi dalam pull request | [#1245](https://github.com/openminion/openminion/issues/1245), terbuka | dicadangkan dalam [#1246](https://github.com/openminion/openminion/pull/1246); perubahan diminta | masih ada dalam 0.1.27; pembaikan sedang disemak |
| Ukuran (Portal Cortensor): `timeout_seconds` pengekstrakan fakta automatik tidak pernah sampai ke permintaannya, jadi penyedia yang perlahan menahan permintaan pertama setiap giliran | [`fact-extraction-timeout-dropped`](repro/fact-extraction-timeout-dropped/README.md) | [#1293](https://github.com/openminion/openminion/issues/1293), terbuka (berkaitan: [#634](https://github.com/openminion/openminion/issues/634), difailkan pelapor lain, lapisan berbeza) | dicadangkan dalam [#1296](https://github.com/openminion/openminion/pull/1296); draf, pilihan (berkesan hanya bila `timeout_seconds` ditetapkan) | masih ada dalam 0.1.27 dan pada `dev` (18 Disember) |

## Ujian dan hasil yang diukur

Semua angka dari [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md):

- 645 ujian luar talian lulus dalam CI pada 19 Disember 2026 (UTC), pada tag v1.2.0, tanpa kunci dan tanpa rangkaian. CI awam juga menjalankan `demo/run.sh` di bawah bash 3.2 (shell macOS).
- Kotak pasir: `deny` tidak mengepos apa-apa, `allow_once` mengepos tepat 1 komen, fail henti menamatkan larian dengan kod keluar 5.
- Sapuan kedua tanpa perubahan menghasilkan 0 draf; satu benang berubah menghasilkan tepat 1.
- Sapuan hidup `openminion/openminion`: setiap permintaan GitHub ialah `GET`, 0 tulis, setiap larian di bawah USD 1.00. Pada 17 Disember 2026 (UTC) sapuan 18:33 memutuskan kesemua 472 benang terbuka dalam 4.4 minit; larian pertama petang itu memutuskan 470 daripada 471. Setiap benang sapuan itu, dengan tindakan dan sebabnya, ada di [halaman hasil beku](https://aimanmalib.github.io/followthrough/ms/openminion/). Pada 18 Disember 2026 (UTC) model penulis draf menulis susulan bagi 20 baris tindakannya (19 perlu susulan, 1 ambil alih) daripada tarikhnya sahaja (USD 0.40 ditempah: setiap draf diambil daripada panggilan alat draf, bukan jawapan akhir, jadi setiap giliran ditempah pada rizabnya); kesemua 20 lulus semakan dan dilipat di bawah barisnya di situ, dalam bahasa Inggeris, tanpa dipos ([ADR 0035](docs/decisions/0035-drafts-next-to-the-frozen-result.md)).
- Semakan bebas hasil beku: `scripts/check_results.py` membandingkan kesemua 50 baris yang meminta seseorang bertindak dengan GitHub pada 18 Disember 2026 (UTC), membaca benang dan pull request berkaitannya dengan 206 permintaan `GET` tanpa model. 48 sepadan tentang siapa bertindak terakhir, pada hari apa, dan umur yang peraturan perlukan; 0 bercanggah; 2 benang (#1074, #1075) dipadam selepas hasil dibekukan dan tidak boleh disemak.
- Audit susulan: semua 29 benang "perlu susulan" daripada sapuan 16 Disember disemak pada isunya dan pada pull request yang berkaitan. 8 masih mempunyai penyelenggara sebagai yang terakhir bertindak, 7 hari atau lebih sebelumnya; 7 daripadanya betul, dan dalam yang kelapan (#567) mesej terakhir penyelenggara menangguhkan kerja yang sudah diterima, yang hanya kelihatan bila mesej itu dibaca. Membaca pull request mengubah 20 jawapan: dalam 14 daripadanya, penyumbang sudah bertindak dalam pull request yang tidak dibaca oleh peraturan lama. Peraturan itu kini membaca pull request, dan 29 benang itu menjadi kes ujian. Larian audit yang lebih awal, pada isu sahaja, mengesahkan 23; angka itu salah (pembetulan dalam `docs/TEST-RESULTS.md`).
- Persetujuan label: 0.171 dan 0.204 selepas semakan petikan dalam dua larian ujian November, dan 0.195 (0.293 seperti dibaca) dalam larian ketiga Disember atas 41 isu yang sama dengan larian pertama, dibaca kali kedua selepas penalaan pada set dev sahaja (ADR 0020). Sasaran 0.80, tidak dicapai.
- Main semula tanpa kunci: 86 pertukaran dijawab, 0 terlepas.

## Had dan nota jujur

- H1 dicapai pada larian ulangan, bukan larian pertama: pada 17 Disember 2026 (UTC) sapuan 18:21 memutuskan 470 daripada 471 benang (semakan petikan menolak satu bacaan dan benang itu tiada label sandaran); ulangan yang dirancang pada 18:33 memutuskan kesemua 472. 397 daripada 472 diputuskan dari label atau aktiviti pull request tanpa giliran model. Sapuan lebih awal memutuskan lebih sedikit, 301 daripada 431 pada 17 Disember pukul 02:43 dan jauh lebih sedikit dalam garis asas 15 Disember ([sapuan harian](docs/TEST-RESULTS.md)).
- Persetujuan dengan label status ialah 0.171, 0.204 dan 0.195 (tiga larian ujian), jauh di bawah sasaran 0.80.
- Semakan petikan menolak kira-kira separuh bacaan hidup yang segar.
- Belum ada pembaikan yang digabung di huluan. Pembaikan dicadangkan dalam lima pull request terbuka (#1231, #1232, #1246, #1271, #1296); pada 17 dan 18 Disember seorang penyelenggara meminta perubahan pada empat yang pertama, dan #1296 ialah draf ([Huluan](#huluan)).
- Sapuan tidak memakai rangkaian inferens Cortensor; ejen memanggil model Anthropic melalui penyedia terbina OpenMinion.
  Portal Cortensor (`oss-20b`, 17 Disember 2026, tiga larian setiap satu) lulus giliran biasa 3 daripada 3 dan output
  bertaip 2 daripada 3, tetapi tiada giliran yang memerlukan panggilan alat selesai: 0 daripada 9 ujian alat dan 0
  daripada 3 bacaan pull request sebenar, setiap satu pada had 480 s atau ralat penyedia ([Portal Cortensor](LEARNED.md#cortensor-portal)).
  Diulang pada 18 Disember dengan `brain.auto_fact_extraction.enabled = false`: masih 0 daripada 9 ujian alat dan 0
  daripada 3 bacaan. Portal menahan permintaan alat ejen sendiri kira-kira 438 s lalu menjawab HTTP 504
  `router_timeout`; bacaan menerima panggilan alat pertama, kemudian HTTP 502 `model_tool_contract_violation`
  ([pengekstrakan fakta dimatikan](LEARNED.md#with-automatic-fact-extraction-turned-off)).
- OpenMinion dipin pada 0.1.27. Empat dapatan dan demo diukur semula pada 0.1.27; sapuan hidup dan larian persetujuan
  label bulan November memakai 0.1.23.

## Kebergantungan luar (External dependencies)

| Kebergantungan | Kegunaan | Terma |
| --- | --- | --- |
| [OpenMinion SDK](https://github.com/openminion/openminion) 0.1.27 | ejen, subagen, alat, kelulusan, penjadualan | Apache-2.0 |
| Anthropic API, melalui penyedia `anthropic` terbina OpenMinion | membaca benang dan menulis draf dalam sapuan hidup | perkhidmatan berbayar, kunci anda sendiri; demo dan ujian tidak memanggilnya |
| GitHub REST API | membaca isu dan pull request, `GET` sahaja; satu `POST` bagi setiap komen yang diluluskan manusia, ke repositori dalam senarai benar | token anda sendiri |
| Docker, dengan imej `python:3.12-slim` dan `ghcr.io/astral-sh/uv` | `demo/run.sh` sahaja | tidak diperlukan untuk sapuan hidup |
| [Hatchling](https://github.com/pypa/hatch) | membina pakej (`pyproject.toml`), supaya `uvx` memasangnya bersama `config/` dan `locales/` | MIT; masa binaan sahaja |
| 43 pakej Python, termasuk OpenMinion | dikunci dalam `uv.lock` | setiap pakej dan lesennya: [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md) |
| [Pyodide](https://github.com/pyodide/pyodide) 314.0.8, dari jsDelivr, dengan binaan pydantic miliknya | halaman semak satu benang menjalankan fail peraturan dalam pelayar pelawat, dimuat hanya selepas butang ditekan | MPL-2.0 (pydantic: MIT) |
| Fon Figtree dan Geist Mono | halaman demo, dihidangkan dari repositori ini | [SIL OFL 1.1](docs/site/fonts/OFL.txt) |

Repositori sampel dalam `fixtures/` ialah data sintetik. `config/models.toml` turut menamakan dua penyedia sandaran; kod
tidak pernah beralih kepadanya, dan tiada keputusan di sini memakainya.

## Lesen

MIT. Lihat [`LICENSE`](LICENSE).
