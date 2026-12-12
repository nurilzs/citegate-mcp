# Penjelasan sederhana CiteGate

## Masalahnya apa?

AI bisa menulis daftar pustaka yang terlihat meyakinkan, padahal paper-nya tidak ada. AI juga bisa mengambil paper asli lalu mengubah tahun, nama jurnal, penulis, atau DOI-nya.

Contohnya AI menulis:

> Smith, J. (2025). Universal Proof of Journal Legitimacy. International Journal of Perfect Research.

Judul dan jurnalnya terdengar resmi, tetapi paper itu belum tentu ada.

## CiteGate itu apa?

CiteGate adalah penjaga gerbang untuk daftar pustaka buatan AI.

Sebelum agent riset memberikan jawaban final, semua referensinya harus melewati CiteGate dulu. Kalau ada referensi yang bermasalah, gerbangnya tetap tertutup dan draft belum boleh selesai.

## Alurnya

1. Pengguna meminta agent membuat proposal atau paper.
2. Agent menulis klaim dan daftar referensi.
3. Agent mengirim daftar referensi itu ke CiteGate.
4. CiteGate mencari referensi tersebut di Crossref, OpenAlex, dan Semantic Scholar.
5. CiteGate memberi status untuk setiap referensi.
6. Referensi yang benar boleh dipertahankan.
7. Referensi yang metadata-nya salah harus dikoreksi.
8. Referensi yang tidak ditemukan harus dihapus atau diganti.
9. Referensi pengganti diperiksa lagi dari awal.
10. Setelah semuanya beres, gerbang dibuka dan daftar pustaka final boleh keluar.

## Status referensi

- `verified`: paper ditemukan dan data yang ditulis AI cocok.
- `metadata_mismatch`: paper ditemukan, tetapi ada data yang salah, misalnya tahun atau nama jurnal.
- `not_found`: paper tidak ditemukan di database yang diperiksa. Ini belum tentu berarti paper palsu.
- `ambiguous`: ada beberapa paper yang mirip sehingga manusia harus memilih.
- `insufficient_data`: data yang diberikan kurang. Minimal harus ada DOI atau judul.
- `source_error`: database pemeriksa sedang error atau tidak bisa dihubungi.

## MCP itu apa?

MCP adalah cara agent AI memanggil program lain.

Agent AI tidak memeriksa Crossref sendiri. Agent memanggil tool yang disediakan CiteGate, misalnya:

- `verify_reference`: periksa satu referensi.
- `verify_references`: periksa banyak referensi.
- `start_citation_audit`: mulai pemeriksaan satu draft.
- `check_citation_audit`: periksa semua referensi dalam draft.
- `correct_reference_metadata`: koreksi data referensi yang salah.
- `replace_reference`: ganti referensi yang bermasalah.
- `get_citation_audit`: lihat apakah gerbang sudah terbuka.

Nama tool itu kita yang menentukan. Di balik setiap nama ada function Python sungguhan yang menjalankan pekerjaannya.

## Kenapa tidak cukup memeriksa DOI?

DOI yang bisa dibuka belum tentu DOI untuk paper yang disebut AI.

Misalnya AI menulis judul A, tetapi DOI yang diberikan ternyata milik paper B. DOI-nya asli, tetapi pasangan judul dan DOI-nya salah.

Karena itu CiteGate tidak hanya memeriksa DOI. Judul, penulis, tahun, dan nama jurnal juga dicocokkan.

## Crossref, OpenAlex, dan Semantic Scholar itu apa?

Ketiganya adalah database paper.

- Crossref menyimpan metadata resmi dari penerbit, terutama untuk DOI.
- OpenAlex adalah katalog besar paper, penulis, jurnal, dan abstrak.
- Semantic Scholar adalah database dan mesin pencari paper.

CiteGate memakai ketiganya sebagai sumber bukti. CiteGate bukan database baru.

## DOAJ itu apa?

DOAJ adalah daftar jurnal open access yang sudah melewati proses peninjauan DOAJ.

CiteGate memakai DOAJ untuk melihat bukti tentang jurnal, misalnya nama penerbit, ISSN, lisensi, biaya publikasi, dan proses peer review.

Kalau jurnal tidak ada di DOAJ, jurnal itu belum tentu predator. Jurnal berbayar atau jurnal tertutup memang biasanya tidak masuk DOAJ.

## Dukungan klaim itu apa?

Paper asli belum tentu mendukung kalimat yang ditulis AI.

Misalnya AI menulis, "Metode X terbukti menyembuhkan semua penyakit," lalu mengutip paper asli tentang metode X. Paper-nya ada, tetapi isinya belum tentu mengatakan hal tersebut.

CiteGate membaca abstrak paper dan memberi status kasar:

- mendukung,
- lemah,
- mungkin bertentangan,
- atau bukti tidak cukup.

Ini bukan bukti final karena yang dibaca hanya abstrak, bukan isi paper lengkap.

## Audit trail itu apa?

Audit trail adalah catatan riwayat pemeriksaan.

Isinya misalnya:

- referensi awal dari AI,
- hasil pemeriksaannya,
- data apa yang dikoreksi,
- referensi apa yang dihapus,
- referensi penggantinya apa,
- hasil pemeriksaan ulang,
- dan siapa yang menyetujui pengecualian.

Fungsinya supaya keputusan CiteGate dan agent bisa ditelusuri, bukan hilang begitu saja.

## Benchmark itu apa?

Benchmark adalah ujian untuk CiteGate.

Kita menyiapkan 24 referensi yang jawaban benarnya sudah kita ketahui. CiteGate disuruh memeriksa semuanya. Setelah itu jawabannya dicocokkan dengan kunci jawaban.

Hasilnya 22 dari 24 status tepat. Enam referensi fabrikasi tidak ada yang lolos sebagai `verified`.

Benchmark bukan fitur untuk pengguna. Benchmark hanya bukti akurasi untuk tim dan juri.

## Kode-kodenya untuk apa?

- `citegate/core.py`: memeriksa referensi ke database paper.
- `citegate/audit.py`: menjaga gerbang draft dan mencatat audit trail.
- `citegate/mcp_server.py`: menyediakan tool MCP untuk agent AI.
- `citegate/http_server.py`: menjalankan demo web lokal.
- `web/index.html`: tampilan demo web.
- `benchmark/`: ujian akurasi CiteGate.
- `tests/`: pengujian otomatis kode.
- `examples/`: contoh draft dan konfigurasi MCP.
- `submission/`: cover, slide, dan naskah pengumpulan hackathon.

## Bedanya dengan MCP pemeriksa referensi lain

MCP pemeriksa referensi lain sudah ada. Jadi kita tidak boleh bilang CiteGate adalah yang pertama.

Pembeda CiteGate adalah gerbangnya. MCP lain umumnya memberi tahu referensi ini benar atau salah. CiteGate memblokir draft sampai referensi yang bermasalah dikoreksi atau diganti, penggantinya diperiksa ulang, dan semua keputusannya dicatat.

Singkatnya:

> MCP lain memeriksa referensi. CiteGate memastikan agent menindaklanjuti hasil pemeriksaan itu sebelum draft selesai.


