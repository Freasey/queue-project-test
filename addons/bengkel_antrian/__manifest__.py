{
    "name": "Antrian Service Bengkel",
    "version": "18.0.1.0.0",
    "category": "Services",
    "summary": "Sistem antrian service bengkel: Check In Security, panggilan SA, "
    "monitor TV dengan suara, kasir, dan Gate Out",
    "description": """
Antrian Service Bengkel
=======================
* Check In kendaraan oleh Security (web responsif di HP) dengan nomor polisi.
* Nomor antrian Booking (B-001) dan Non-Booking (N-001), counter terpisah, reset harian.
* Backend Service Advisor: Panggil Berikutnya (Booking didahulukan), Panggil Ulang, Mulai Layani, Finish, Counter Call, Tidak Hadir, Transfer.
* Monitor TV publik (tanpa login, memakai token) dengan suara panggilan Bahasa Indonesia.
* Kasir: Tandai Lunas dan cetak Gate Pass QR.
* Gate Out: scan QR gate pass atau input nomor polisi (Fleet boleh tanpa lunas).
* Laporan waktu tunggu dan waktu layanan per SA.

* Simulasi IDMS (Reservation, Vehicle Information, Work Order/PKB, Service Queue) yang datanya
  bisa diubah bebas, lewat adapter ``antrian.idms`` yang nanti bisa diganti ke API asli.
""",
    "author": "Freasey",
    "license": "LGPL-3",
    "depends": ["base", "web", "mail"],
    "data": [
        "security/antrian_security.xml",
        "security/ir.model.access.csv",
        "data/antrian_data.xml",
        "data/ir_cron.xml",
        "data/idms_sim_data.xml",
        "wizards/antrian_transfer_wizard_views.xml",
        "wizards/antrian_cancel_wizard_views.xml",
        "views/antrian_cabang_views.xml",
        "views/antrian_service_advisor_views.xml",
        "views/antrian_queue_views.xml",
        "views/antrian_call_log_views.xml",
        "views/antrian_templates.xml",
        "views/antrian_menus.xml",
        "views/idms_sim_views.xml",
    ],
    "demo": [
        "demo/antrian_demo.xml",
        "demo/idms_sim_demo.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "bengkel_antrian/static/src/backend/**/*",
        ],
    },
    "application": True,
    "installable": True,
}
