# Sistem Antrian Service Bengkel (Odoo 18 Community)

Modul custom Odoo `bengkel_antrian` untuk antrian service bengkel. Isinya check-in kendaraan
oleh Security, nomor antrian Booking / Non-Booking, panggilan SA dengan suara di monitor TV,
kasir, sampai Gate Out. Dibuat berdasarkan dokumen *Proses Bisnis Sistem Antrian Service Bengkel*.

## Fitur

| Layar | Siapa | Isi |
|---|---|---|
| **Security** (menu *Antrian Bengkel > Security*, responsif di HP) | Security | Check In nomor polisi, daftar check-in hari ini (bisa ubah nopol sebelum dipanggil), Check Out: scan QR gate pass lewat kamera atau input nopol |
| **Dashboard SA** | Service Advisor | Panggil Berikutnya (Booking didahulukan), pilih nomor mana pun, Panggil Ulang, Mulai Layani, Tidak Hadir, Transfer, Finish, Counter Call |
| **Kasir** | Kasir | Daftar kendaraan siap bayar, Tandai Lunas, Cetak Gate Pass QR |
| **Monitor TV** (`/antrian/monitor/<token>`) | Publik, tanpa login | Panel Booking, Non-Booking, Ke Kasir, nomor yang sedang dipanggil (besar), suara panggilan Bahasa Indonesia |
| **Laporan** | Admin | Jumlah antrian, rata-rata waktu tunggu dan waktu layanan per SA (pivot/grafik), log panggilan |
| **Konfigurasi** | Admin | Cabang (jam tutup, toleransi booking, maks. panggil ulang, URL monitor), Service Advisor (meja, Khusus Booking) |

Status antrian: **Check In → Dipanggil → On Progress → Finish → Gate Out**. Cabangnya:
*Tidak Hadir* (bisa dipanggil lagi / dikembalikan / batal), *No Show*, dan *Batal*.

Contoh suara panggilan: *"Nomor antrian B 3, kendaraan B, 1 2 3 4, X Y Z, silakan menuju Meja 2."*
Angka nomor polisi dieja satu per satu supaya tidak dibaca "seribu dua ratus...".

### Cakupan skenario pengecualian (dokumen bagian 5)

| No | Penanganan | Status |
|---|---|---|
| E1 Customer baru | Kolom *Customer Baru*, data dilengkapi SA di form | Penanda otomatis menunggu integrasi IDMS |
| E2 Toleransi booking | Setting *Toleransi Booking* per cabang (0–7 hari) | Dipakai saat integrasi IDMS aktif |
| E3 Check-in ganda | Ditolak, menampilkan nomor yang sudah ada | ✅ |
| E4 Salah ketik nopol | Bisa diedit selama status Check In, perubahan tercatat di chatter (audit log) | ✅ |
| E5 Tidak hadir | Panggil Ulang sampai batas, Tidak Hadir, bisa dipanggil lagi; setelah jam tutup otomatis No Show | ✅ |
| E6 Dua SA menekan Panggil bersamaan | Row locking (`FOR UPDATE SKIP LOCKED`) | ✅ |
| E7 IDMS down | Antrian tetap dibuat lokal dengan status *Belum Terverifikasi* | ✅ lokal; sinkron ulang menunggu integrasi IDMS |
| E8 Pindah SA | Wizard Transfer, suara memanggil ulang ke meja baru | ✅ |
| E9 Masih menunggu saat reset | Ditutup otomatis sebagai Batal "Tidak Terlayani" | ✅ |
| E10 Panggilan bersamaan | Monitor mengantrikan suara dan memutarnya berurutan | ✅ |
| E11 Booking ganda | Ambil reservasi jam terdekat | Menunggu integrasi IDMS |

### Belum dikerjakan: integrasi IDMS

API IDMS belum ada. Titik integrasinya sudah disiapkan tetapi masih kosong:
`_idms_lookup()` dan `_idms_push_service_queue()` di `addons/bengkel_antrian/models/antrian_queue.py`.
Selama belum aktif:
- semua antrian berstatus **Belum Terverifikasi**;
- Security menandai **Customer Booking** secara manual saat Check In;
- SA mengisi data customer, tipe customer (Retail/Fleet), dan nomor reservasi di form antrian.

Desain integrasinya menunggu keputusan. Lihat [docs/prompt-belajar-integrasi-idms.md](docs/prompt-belajar-integrasi-idms.md).

## Menjalankan dengan Docker

Butuh Docker dan Docker Compose.

1. Salin pengaturan:

   ```bash
   cp .env.example .env
   ```

2. Buat database dan pasang modul (sekali saja). Perintah ini menyertakan **data contoh** (user uji coba):

   ```bash
   docker compose --profile local-db run --rm odoo odoo -d antrian -i bengkel_antrian --load-language=id_ID --stop-after-init
   ```

   Untuk server sungguhan, tambahkan `--without-demo=all` supaya tanpa data contoh.

3. Jalankan:

   ```bash
   docker compose --profile local-db up -d
   ```

4. Buka `http://localhost:8069` dan login `admin` / `admin`. Segera ganti password admin.

**Memakai Neon** sebagai database: isi `DB_HOST`, `DB_USER`, `DB_PASSWORD` di `.env` dengan
koneksi **langsung** Neon (bukan host `-pooler`). Buat database `antrian` dulu dari dashboard Neon,
lalu jalankan perintah langkah 2 dan 3 **tanpa** `--profile local-db`.

**Update modul** setelah ada perubahan kode:

```bash
docker compose run --rm odoo odoo -d antrian -u bengkel_antrian --stop-after-init
```

### User contoh (data contoh)

| Login / password | Peran |
|---|---|
| `admin` / `admin` | Admin / Kepala Bengkel (semua akses) |
| `security` / `security` | Security |
| `sa1` / `sa1` | Service Advisor, Meja 1 |
| `sa2` / `sa2` | Service Advisor, Meja 2 |
| `sa3` / `sa3` | Service Advisor Khusus Booking, Meja 3 |
| `kasir` / `kasir` | Kasir |

### Memberi akses ke user

1. *Pengaturan → Pengguna & Perusahaan → Pengguna → Baru*: isi nama dan login (tipe *Internal User*),
   lalu set password lewat *Aksi → Ubah Kata Sandi*.
2. Di tab **Hak Akses**, bagian **Antrian Bengkel**, pilih sesuai peran (tidak perlu Mode Pengembang):

   | Dropdown | Pilihan |
   |---|---|
   | Service Advisor | *Service Advisor*, atau *Admin / Kepala Bengkel* (otomatis termasuk akses Security dan Kasir) |
   | Security | *Security* |
   | Kasir | *Kasir* |

3. Khusus Service Advisor: daftarkan juga di *Antrian Bengkel → Konfigurasi → Service Advisor*
   (pilih user, isi Meja, centang Khusus Booking bila perlu). Tanpa ini, user belum bisa memanggil antrian.

### Memasang monitor TV

1. Login Admin, buka *Antrian Bengkel > Konfigurasi > Cabang*, salin **URL Monitor TV**.
2. Buka URL itu di browser TV (Chrome disarankan), tekan F11 untuk layar penuh.
3. Klik layar sekali (atau tekan OK di remote) untuk mengaktifkan suara. Browser mewajibkan ini.
4. Dua monitor (depan meja SA dan ruang tunggu) boleh memakai URL yang sama.

Suara memakai fitur bicara bawaan browser (Web Speech API, `id-ID`). Pastikan browser TV punya suara
Bahasa Indonesia; Chrome dan Edge umumnya sudah punya. Kalau URL bocor, klik **Ganti Token Monitor**.

## Modul bawaan

Modul hanya bergantung pada `base`, `web`, dan `mail` (`mail` dipakai untuk audit log). Modul lain
(Sales, Inventory, Website, dan seterusnya) tidak dipasang. Menu Discuss disembunyikan untuk selain
Administrator.

## Struktur

```
addons/bengkel_antrian/
├── models/          antrian_queue.py (alur utama), antrian_cabang.py, antrian_service_advisor.py, antrian_call_log.py
├── wizards/         Transfer SA, Batalkan antrian
├── controllers/     Monitor TV publik + data JSON, halaman Gate Pass QR
├── views/           Form/list/pivot, menu, template monitor & gate pass
├── static/src/      backend/ (OWL: Dashboard SA, Security app), monitor/ (JS + CSS TV)
├── security/        Grup: Security, Service Advisor, Kasir, Admin / Kepala Bengkel
├── data/            Cabang default, cron No Show & reset harian (tiap 15 menit)
├── demo/            User & SA contoh
└── tests/           Tes otomatis alur antrian
```

## Tes otomatis

```bash
docker compose --profile local-db run --rm odoo odoo -d antrian_test -i bengkel_antrian --test-tags=/bengkel_antrian --without-demo=all --stop-after-init
```
