# Prompt belajar: integrasi IDMS dengan "IDMS tiruan" dan lapisan penghubung (adapter)

Salin seluruh teks di dalam kotak di bawah ke Claude (atau AI lain), lalu ikuti alurnya.
Setelah paham, putuskan apakah poin 4 dikerjakan seperti usulan, diubah, atau ditunda.

---

```text
Saya sedang membangun sistem antrian service bengkel memakai Odoo 18 Community (modul custom
"bengkel_antrian"). Saya ingin BELAJAR, bukan langsung dibuatkan kode. Tolong jelaskan dalam
Bahasa Indonesia yang sederhana, bertahap, dengan contoh yang memakai konteks proyek saya.
Setelah tiap bagian, beri 1-2 pertanyaan singkat untuk mengecek pemahaman saya, dan tunggu
jawaban saya sebelum lanjut ke bagian berikutnya.

KONTEKS PROYEK
- Security input nomor polisi saat kendaraan datang (Check In).
- Sistem harus bertanya ke IDMS (sistem dealer yang terpisah dari Odoo) lewat API:
  1. Reservation: apakah nomor polisi ini punya booking hari ini (field "Scheduled Arrival Date
     And Time")? Ada toleransi hari 0-7 yang diatur di config. Jika ada booking ganda di hari
     yang sama, ambil yang jamnya terdekat.
  2. Vehicle Information / Work Order: jika tidak booking, ambil data kendaraan & customer dari
     Work Order dengan tanggal PKB terakhir. Jika tidak ditemukan sama sekali -> "Customer Baru".
  3. Service Queue: sistem antrian MENGIRIM data antrian ke IDMS (nomor antrian, tipe, nopol,
     waktu check-in, SA, status) saat Check In dan saat dipanggil/assign SA.
  4. PKB: saat Check Out, cek tipe customer (Fleet/Retail) dan status bayar.
- Masalahnya: API IDMS BELUM ADA (belum ada dokumentasi endpoint, format data, maupun cara login).
- Kalau IDMS down/timeout, antrian tetap harus dibuat lokal dengan status "Belum Terverifikasi"
  dan dikirim ulang otomatis ke Service Queue nanti.
- Di kode sudah ada dua fungsi kosong sebagai titik integrasi: _idms_lookup(cabang, plate) dan
  _idms_push_service_queue().

USULAN DEVELOPER YANG INGIN SAYA PAHAMI
"Buat IDMS tiruan di dalam Odoo (data contoh Reservation, Vehicle Info/WO, PKB) supaya semua alur
bisa dicoba dari awal sampai akhir. Lapisan penghubungnya bisa diganti ke API asli nanti cukup
lewat pengaturan (URL dan kredensial). Pengiriman ke Service Queue punya log dan coba ulang
otomatis kalau gagal."

YANG INGIN SAYA PELAJARI (urutkan dari dasar)
1. Apa itu integrasi sistem lewat API (REST/JSON), request & response, autentikasi, timeout.
   Pakai contoh: Odoo bertanya "B 1234 XYZ booking hari ini?" ke IDMS.
2. Apa itu "mock" / "IDMS tiruan" (fake/stub service), dan kenapa dipakai ketika API asli belum ada.
   Apa bedanya dengan langsung menunggu API asli?
3. Apa itu pola "adapter" (lapisan penghubung): satu antarmuka yang sama, dua implementasi
   (tiruan dan asli), dipilih lewat pengaturan. Gambarkan dengan diagram teks sederhana.
4. Apa itu "kontrak data" (contoh JSON request/response) dan kenapa penting disepakati dengan
   tim IDMS sejak awal. Buatkan contoh kontrak untuk keempat integrasi di atas, tandai mana yang
   masih asumsi.
5. Bagaimana menangani kegagalan: timeout, retry dengan jeda (backoff), antrian kirim ulang
   (outbox/log), idempotency (supaya data tidak terkirim dua kali). Kaitkan dengan skenario
   "IDMS down saat Security check-in".
6. Risiko dan biaya pendekatan ini: apa yang bisa salah jika data tiruan berbeda dari API asli,
   berapa besar pekerjaannya, dan bagian mana yang harus dikerjakan ulang saat API asli datang.
7. Alternatif lain selain usulan di atas (misalnya: hanya input manual tanpa tiruan, atau menunggu
   API asli), lengkap dengan kelebihan dan kekurangannya.
8. Daftar pertanyaan yang sebaiknya saya ajukan ke tim/vendor IDMS sebelum integrasi dimulai.

Di akhir, buat ringkasan 1 halaman: istilah penting, keputusan yang harus saya ambil, dan
rekomendasimu beserta alasannya.
```

---

Setelah selesai belajar, cukup beri tahu salah satu:
- **"Lanjut poin 4 sesuai usulan"**, atau
- **"Lanjut poin 4 dengan perubahan: ..."**, atau
- **"Tunda poin 4"** (sistem tetap jalan dengan penanda Booking manual dan status *Belum Terverifikasi*).
