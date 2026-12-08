import logging
import re
import uuid
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

QUEUE_TYPES = [("booking", "Booking"), ("non_booking", "Non-Booking")]
QUEUE_PREFIX = {"booking": "B", "non_booking": "N"}

STATES = [
    ("waiting", "Check In"),
    ("called", "Dipanggil"),
    ("absent", "Tidak Hadir"),
    ("in_progress", "On Progress"),
    ("finished", "Finish"),
    ("gate_out", "Gate Out"),
    ("no_show", "No Show"),
    ("cancelled", "Batal"),
]

# Status yang masih "hidup" pada hari antrian dibuat.
OPEN_STATES = ("waiting", "called", "absent")

PLATE_RE = re.compile(r"^[A-Z0-9 ]{3,15}$")

GROUP_SECURITY = "bengkel_antrian.group_antrian_security"
GROUP_SA = "bengkel_antrian.group_antrian_sa"
GROUP_CASHIER = "bengkel_antrian.group_antrian_cashier"
GROUP_ADMIN = "bengkel_antrian.group_antrian_admin"


def normalize_plate(plate):
    """'b  1234xyz ' -> 'B 1234XYZ' (huruf besar, spasi tunggal)."""
    return re.sub(r"\s+", " ", (plate or "").upper()).strip()


def spoken_plate(plate):
    """Nomor polisi untuk suara: 'B 1234 XYZ' -> 'B, 1 2 3 4, X Y Z'.

    Angka dieja satu per satu supaya tidak dibaca "seribu dua ratus...".
    """
    parts = []
    for token in re.findall(r"[A-Z]+|[0-9]+", normalize_plate(plate)):
        parts.append(" ".join(token))
    return ", ".join(parts)


class AntrianQueue(models.Model):
    _name = "antrian.queue"
    _description = "Antrian Service"
    _inherit = ["mail.thread"]
    _order = "date desc, queue_type, number"
    _rec_name = "name"

    name = fields.Char("Nomor Antrian", readonly=True, copy=False, index=True)
    queue_type = fields.Selection(
        QUEUE_TYPES, string="Tipe", required=True, readonly=True, tracking=True
    )
    number = fields.Integer("Urutan", readonly=True, copy=False)
    date = fields.Date("Tanggal", required=True, readonly=True, index=True)
    cabang_id = fields.Many2one(
        "antrian.cabang", string="Cabang", required=True, readonly=True, index=True
    )
    license_plate = fields.Char("Nomor Polisi", required=True, tracking=True)
    plate_key = fields.Char(
        "Kunci Nopol", compute="_compute_plate_key", store=True, index=True
    )
    state = fields.Selection(
        STATES,
        string="Status",
        default="waiting",
        required=True,
        readonly=True,
        tracking=True,
        index=True,
    )
    sa_id = fields.Many2one(
        "antrian.service.advisor", string="Service Advisor", readonly=True, tracking=True
    )
    meja = fields.Char(related="sa_id.meja", string="Meja")

    # Waktu proses
    check_in_time = fields.Datetime("Waktu Check In", readonly=True)
    first_call_time = fields.Datetime("Pertama Dipanggil", readonly=True)
    call_time = fields.Datetime("Terakhir Dipanggil", readonly=True)
    call_count = fields.Integer("Jumlah Panggilan", readonly=True)
    service_start_time = fields.Datetime("Mulai Dilayani", readonly=True)
    finish_time = fields.Datetime("Waktu Finish", readonly=True)
    cashier_call_time = fields.Datetime("Dipanggil ke Kasir", readonly=True)
    gate_out_time = fields.Datetime("Waktu Gate Out", readonly=True)
    waiting_minutes = fields.Float(
        "Waktu Tunggu (menit)",
        compute="_compute_durations",
        store=True,
        aggregator="avg",
        help="Dari Check In sampai pertama kali dipanggil SA.",
    )
    service_minutes = fields.Float(
        "Waktu Layanan (menit)",
        compute="_compute_durations",
        store=True,
        aggregator="avg",
        help="Dari Mulai Layani sampai Finish.",
    )

    # Data kendaraan / customer (dilengkapi SA, nanti juga dari IDMS)
    verification_state = fields.Selection(
        [("unverified", "Belum Terverifikasi"), ("verified", "Terverifikasi IDMS")],
        string="Verifikasi IDMS",
        default="unverified",
        readonly=True,
    )
    is_new_customer = fields.Boolean("Customer Baru", tracking=True)
    booking_reference = fields.Char("No. Reservasi", tracking=True)
    customer_name = fields.Char("Nama Customer", tracking=True)
    customer_phone = fields.Char("No. HP Customer")
    vehicle_model = fields.Char("Model Kendaraan")
    customer_type = fields.Selection(
        [("retail", "Retail"), ("fleet", "Fleet")],
        string="Tipe Customer",
        default="retail",
        required=True,
        tracking=True,
        help="Fleet boleh Gate Out tanpa lunas. Retail wajib lunas (Gate Pass QR).",
    )
    notes = fields.Text("Catatan")

    # Pembayaran & gate pass
    payment_state = fields.Selection(
        [("unpaid", "Belum Lunas"), ("paid", "Lunas")],
        string="Pembayaran",
        default="unpaid",
        required=True,
        readonly=True,
        tracking=True,
    )
    paid_time = fields.Datetime("Waktu Lunas", readonly=True)
    gate_pass_token = fields.Char("Token Gate Pass", readonly=True, copy=False, index=True)
    cancel_reason = fields.Char("Alasan Batal", readonly=True, tracking=True)

    call_log_ids = fields.One2many("antrian.call.log", "queue_id", string="Panggilan")

    _sql_constraints = [
        (
            "number_uniq",
            "unique(cabang_id, date, queue_type, number)",
            "Nomor antrian sudah dipakai.",
        ),
        ("gate_pass_token_uniq", "unique(gate_pass_token)", "Token gate pass harus unik."),
    ]

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------
    @api.depends("license_plate")
    def _compute_plate_key(self):
        for rec in self:
            rec.plate_key = normalize_plate(rec.license_plate).replace(" ", "") or False

    @api.depends("check_in_time", "first_call_time", "service_start_time", "finish_time")
    def _compute_durations(self):
        for rec in self:
            rec.waiting_minutes = (
                (rec.first_call_time - rec.check_in_time).total_seconds() / 60.0
                if rec.first_call_time and rec.check_in_time
                else 0.0
            )
            rec.service_minutes = (
                (rec.finish_time - rec.service_start_time).total_seconds() / 60.0
                if rec.finish_time and rec.service_start_time
                else 0.0
            )

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "license_plate" in vals:
                vals["license_plate"] = self._validate_plate(vals["license_plate"])
        return super().create(vals_list)

    def write(self, vals):
        if "license_plate" in vals:
            plate = self._validate_plate(vals["license_plate"])
            vals["license_plate"] = plate
            for rec in self:
                if rec.license_plate == plate:
                    continue
                if rec.state != "waiting":
                    raise UserError(
                        _(
                            "Nomor polisi %(name)s tidak bisa diubah karena sudah "
                            "dipanggil (status %(state)s).",
                            name=rec.name,
                            state=rec._state_label(),
                        )
                    )
                rec._check_duplicate_check_in(rec.cabang_id, rec.date, plate, exclude=rec)
        return super().write(vals)

    @api.model
    def _validate_plate(self, plate):
        plate = normalize_plate(plate)
        if not PLATE_RE.match(plate):
            raise ValidationError(
                _(
                    "Nomor polisi '%s' tidak valid. Gunakan huruf dan angka, "
                    "mis. B 1234 XYZ.",
                    plate,
                )
            )
        return plate

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------
    def _state_label(self):
        self.ensure_one()
        return dict(STATES)[self.state]

    def _check_any_group(self, *groups):
        user = self.env.user
        if self.env.su or any(user.has_group(g) for g in groups + (GROUP_ADMIN,)):
            return
        raise AccessError(_("Anda tidak punya akses untuk aksi ini."))

    @api.model
    def _get_cabang(self, cabang_id=False):
        cabang = (
            self.env["antrian.cabang"].browse(cabang_id)
            if cabang_id
            else self.env["antrian.cabang"]._get_default_cabang()
        )
        if not cabang.exists():
            raise UserError(_("Belum ada Cabang. Buat dulu di menu Konfigurasi > Cabang."))
        return cabang

    @api.model
    def _get_current_sa(self, raise_if_missing=True):
        sa = self.env["antrian.service.advisor"].search(
            [("user_id", "=", self.env.uid)], limit=1
        )
        if not sa and raise_if_missing:
            raise UserError(
                _("Akun Anda belum terdaftar sebagai Service Advisor. Hubungi Admin.")
            )
        return sa

    def _check_own_ticket(self, sa):
        """SA hanya boleh memproses antrian miliknya sendiri (Admin boleh semua)."""
        for rec in self:
            if rec.sa_id != sa and not self.env.user.has_group(GROUP_ADMIN):
                raise UserError(
                    _(
                        "Antrian %(name)s ditangani %(sa)s. Gunakan Transfer jika "
                        "ingin memindahkan.",
                        name=rec.name,
                        sa=rec.sa_id.display_name or "-",
                    )
                )

    def _check_state(self, allowed, action_label):
        for rec in self:
            if rec.state not in allowed:
                raise UserError(
                    _(
                        "Antrian %(name)s berstatus %(state)s, tidak bisa %(action)s.",
                        name=rec.name,
                        state=rec._state_label(),
                        action=action_label,
                    )
                )

    def _check_duplicate_check_in(self, cabang, date, plate, exclude=None):
        """E3: nomor polisi yang sama tidak boleh check-in dua kali di hari yang sama."""
        domain = [
            ("cabang_id", "=", cabang.id),
            ("date", "=", date),
            ("plate_key", "=", plate.replace(" ", "")),
            ("state", "!=", "cancelled"),
        ]
        if exclude:
            domain.append(("id", "not in", exclude.ids))
        existing = self.search(domain, limit=1)
        if existing:
            raise UserError(
                _(
                    "Nomor polisi %(plate)s sudah check-in hari ini dengan nomor "
                    "antrian %(name)s (status %(state)s).",
                    plate=plate,
                    name=existing.name,
                    state=existing._state_label(),
                )
            )

    def _announcement_text(self, destination, kind="call"):
        self.ensure_one()
        prefix = QUEUE_PREFIX[self.queue_type]
        text = _(
            "Nomor antrian %(prefix)s %(number)s, kendaraan %(plate)s, silakan menuju %(dest)s.",
            prefix=prefix,
            number=self.number,
            plate=spoken_plate(self.license_plate),
            dest=destination,
        )
        if kind == "cashier":
            text = text[:-1] + _(" untuk pembayaran.")
        return text

    def _announce(self, kind, destination):
        for rec in self:
            self.env["antrian.call.log"].sudo().create(
                {
                    "queue_id": rec.id,
                    "kind": kind,
                    "destination": destination,
                    "message": rec._announcement_text(destination, kind),
                    "user_id": self.env.uid,
                }
            )

    def _idms_lookup(self, cabang, plate):
        """Titik integrasi IDMS (Reservation + Vehicle Information/WO).

        BELUM AKTIF: menunggu keputusan desain integrasi IDMS. Selama belum aktif,
        fungsi ini mengembalikan None sehingga antrian dibuat dengan status
        "Belum Terverifikasi" (sesuai skenario E7, IDMS tidak tersedia).

        Nanti diharapkan mengembalikan dict, mis.:
            {"booking": True/False, "booking_reference": "...",
             "found": True/False, "customer_name": "...", "vehicle_model": "...",
             "customer_type": "retail"/"fleet"}
        """
        return None

    def _idms_push_service_queue(self):
        """Titik integrasi IDMS Service Queue (kirim antrian saat check-in & assign SA).

        BELUM AKTIF: lihat ``_idms_lookup``.
        """
        return True

    # ------------------------------------------------------------------
    # Check In (Security)
    # ------------------------------------------------------------------
    @api.model
    def action_check_in(self, license_plate, is_booking=False, cabang_id=False):
        """Buat nomor antrian dari nomor polisi. Dipanggil dari layar Security.

        ``is_booking`` adalah penanda Booking manual dari Security, dipakai selama
        integrasi IDMS Reservation belum aktif.
        """
        self._check_any_group(GROUP_SECURITY, GROUP_SA)
        cabang = self._get_cabang(cabang_id)
        plate = self._validate_plate(license_plate)

        # Kunci baris cabang: nomor urut & cek duplikat jadi aman walau
        # beberapa Security check-in bersamaan.
        self.env.cr.execute(
            "SELECT id FROM antrian_cabang WHERE id = %s FOR UPDATE", [cabang.id]
        )
        today = cabang._local_today()
        self._check_duplicate_check_in(cabang, today, plate)

        idms = self._idms_lookup(cabang, plate)
        queue_type = "booking" if (is_booking or (idms and idms.get("booking"))) else "non_booking"

        self.env.cr.execute(
            """SELECT COALESCE(MAX(number), 0) FROM antrian_queue
               WHERE cabang_id = %s AND date = %s AND queue_type = %s""",
            [cabang.id, today, queue_type],
        )
        number = self.env.cr.fetchone()[0] + 1

        vals = {
            "name": f"{QUEUE_PREFIX[queue_type]}-{number:03d}",
            "queue_type": queue_type,
            "number": number,
            "date": today,
            "cabang_id": cabang.id,
            "license_plate": plate,
            "check_in_time": fields.Datetime.now(),
        }
        if idms is not None:
            vals.update(
                verification_state="verified",
                is_new_customer=not idms.get("found", True),
                booking_reference=idms.get("booking_reference"),
                customer_name=idms.get("customer_name"),
                vehicle_model=idms.get("vehicle_model"),
                customer_type=idms.get("customer_type") or "retail",
            )
        ticket = self.create(vals)
        ticket._idms_push_service_queue()
        return ticket._ticket_info()

    # ------------------------------------------------------------------
    # Service Advisor
    # ------------------------------------------------------------------
    @api.model
    def action_call_next(self):
        """Panggil Berikutnya: Booking didahulukan, lalu urutan nomor terkecil."""
        self._check_any_group(GROUP_SA)
        sa = self._get_current_sa()
        self._check_sa_free(sa)
        today = sa.cabang_id._local_today()
        type_filter = "AND queue_type = 'booking'" if sa.booking_only else ""
        # SKIP LOCKED (E6): jika dua SA menekan bersamaan, masing-masing
        # mendapat nomor berbeda.
        self.env.cr.execute(
            f"""SELECT id FROM antrian_queue
                WHERE cabang_id = %s AND date = %s AND state = 'waiting' {type_filter}
                ORDER BY CASE WHEN queue_type = 'booking' THEN 0 ELSE 1 END, number
                LIMIT 1
                FOR UPDATE SKIP LOCKED""",
            [sa.cabang_id.id, today],
        )
        row = self.env.cr.fetchone()
        if not row:
            raise UserError(
                _("Tidak ada antrian Booking yang menunggu.")
                if sa.booking_only
                else _("Tidak ada antrian yang menunggu.")
            )
        ticket = self.browse(row[0])
        ticket.invalidate_recordset()
        ticket._do_call(sa)
        return ticket._ticket_info()

    def action_call(self):
        """Panggil nomor tertentu (SA boleh memilih nomor mana pun)."""
        self.ensure_one()
        self._check_any_group(GROUP_SA)
        sa = self._get_current_sa()
        self._check_sa_free(sa)
        if sa.booking_only and self.queue_type != "booking":
            raise UserError(_("Anda SA Khusus Booking, hanya bisa memanggil antrian Booking."))
        self.env.cr.execute(
            """SELECT id FROM antrian_queue
               WHERE id = %s AND state IN ('waiting', 'absent')
               FOR UPDATE SKIP LOCKED""",
            [self.id],
        )
        if not self.env.cr.fetchone():
            self.invalidate_recordset()
            raise UserError(
                _(
                    "Antrian %(name)s sudah diambil SA lain atau statusnya berubah "
                    "(%(state)s). Muat ulang daftar.",
                    name=self.name,
                    state=self._state_label(),
                )
            )
        self.invalidate_recordset()
        self._do_call(sa)
        return self._ticket_info()

    def _check_sa_free(self, sa):
        busy = self.search([("sa_id", "=", sa.id), ("state", "=", "called")], limit=1)
        if busy:
            raise UserError(
                _(
                    "Anda masih memanggil %(name)s. Klik Mulai Layani atau Tidak Hadir "
                    "dulu sebelum memanggil nomor lain.",
                    name=busy.name,
                )
            )

    def _do_call(self, sa):
        self.ensure_one()
        now = fields.Datetime.now()
        self.write(
            {
                "state": "called",
                "sa_id": sa.id,
                "call_count": 1,
                "call_time": now,
                "first_call_time": self.first_call_time or now,
            }
        )
        self._announce("call", sa.meja)
        self._idms_push_service_queue()

    def action_recall(self):
        """Panggil Ulang. Setelah melewati batas, otomatis Tidak Hadir."""
        self.ensure_one()
        self._check_any_group(GROUP_SA)
        self._check_state(["called"], _("dipanggil ulang"))
        sa = self._get_current_sa(raise_if_missing=False) or self.sa_id
        self._check_own_ticket(sa)
        recalls = self.call_count  # panggilan pertama tidak dihitung sebagai ulang
        vals = {"call_count": self.call_count + 1, "call_time": fields.Datetime.now()}
        self._announce("recall", self.sa_id.meja)
        if recalls >= self.cabang_id.max_recall:
            vals["state"] = "absent"
        self.write(vals)
        return self._ticket_info()

    def action_mark_absent(self):
        """Tidak Hadir: SA bebas memanggil nomor lain; antrian bisa dipanggil lagi."""
        self._check_any_group(GROUP_SA)
        self._check_state(["called"], _("ditandai Tidak Hadir"))
        self._check_own_ticket(self._get_current_sa(raise_if_missing=False))
        self.write({"state": "absent"})
        return True

    def action_back_to_queue(self):
        """Kembalikan antrian Tidak Hadir ke daftar menunggu."""
        self._check_any_group(GROUP_SA, GROUP_SECURITY)
        self._check_state(["absent"], _("dikembalikan ke antrian"))
        self.write({"state": "waiting", "sa_id": False, "call_count": 0})
        return True

    def action_start_service(self):
        """Mulai Layani: penerimaan kendaraan oleh SA (pembuatan PKB di IDMS)."""
        self._check_any_group(GROUP_SA)
        self._check_state(["called"], _("mulai dilayani"))
        self._check_own_ticket(self._get_current_sa(raise_if_missing=False))
        self.write({"state": "in_progress", "service_start_time": fields.Datetime.now()})
        self._idms_push_service_queue()
        return True

    def action_finish(self):
        """Finish: pekerjaan bengkel selesai."""
        self._check_any_group(GROUP_SA)
        self._check_state(["in_progress"], _("di-Finish"))
        self._check_own_ticket(self._get_current_sa(raise_if_missing=False))
        self.write({"state": "finished", "finish_time": fields.Datetime.now()})
        self._idms_push_service_queue()
        return True

    def action_counter_call(self):
        """Counter Call: panggil customer ke kasir (suara + monitor)."""
        self._check_any_group(GROUP_SA, GROUP_CASHIER)
        self._check_state(["finished"], _("dipanggil ke kasir"))
        self._announce("cashier", _("kasir"))
        self.write({"cashier_call_time": fields.Datetime.now()})
        return True

    def action_cancel_direct(self, reason):
        self._check_any_group(GROUP_SA, GROUP_SECURITY)
        self._check_state(["waiting", "absent"], _("dibatalkan"))
        self.write({"state": "cancelled", "cancel_reason": reason or _("Dibatalkan")})
        return True

    def action_open_cancel_wizard(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Batalkan Antrian"),
            "res_model": "antrian.cancel.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_queue_ids": self.ids},
        }

    def action_open_transfer_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Transfer ke SA Lain"),
            "res_model": "antrian.transfer.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_queue_id": self.id},
        }

    def _transfer_to(self, new_sa):
        """E8: pindahkan antrian ke SA lain."""
        self.ensure_one()
        self._check_any_group(GROUP_SA)
        self._check_state(["called", "in_progress", "finished"], _("ditransfer"))
        if new_sa == self.sa_id:
            raise UserError(_("Antrian sudah ditangani SA tersebut."))
        if new_sa.booking_only and self.queue_type != "booking":
            raise UserError(_("SA tujuan Khusus Booking, tidak bisa menerima antrian Non-Booking."))
        if self.state == "called":
            self._check_sa_free(new_sa)
        old = self.sa_id
        self.write({"sa_id": new_sa.id})
        self._message_log(
            body=_(
                "Transfer dari %(old)s ke %(new)s.",
                old=old.display_name or "-",
                new=new_sa.display_name,
            )
        )
        if self.state == "called":
            self._announce("transfer", new_sa.meja)
        self._idms_push_service_queue()

    # ------------------------------------------------------------------
    # Kasir
    # ------------------------------------------------------------------
    def action_mark_paid(self):
        self._check_any_group(GROUP_CASHIER)
        self._check_state(["finished"], _("ditandai lunas"))
        now = fields.Datetime.now()
        for rec in self:
            if rec.payment_state == "paid":
                continue
            rec.write(
                {
                    "payment_state": "paid",
                    "paid_time": now,
                    "gate_pass_token": uuid.uuid4().hex,
                }
            )
        return True

    def action_print_gate_pass(self):
        self.ensure_one()
        if self.payment_state != "paid" or not self.gate_pass_token:
            raise UserError(_("Gate pass hanya tersedia setelah pembayaran lunas."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/antrian/gatepass/{self.gate_pass_token}",
            "target": "new",
        }

    # ------------------------------------------------------------------
    # Gate Out (Security)
    # ------------------------------------------------------------------
    def _do_gate_out(self):
        self.ensure_one()
        self.write({"state": "gate_out", "gate_out_time": fields.Datetime.now()})
        self._idms_push_service_queue()
        return {
            "ok": True,
            "message": _("%(plate)s (%(name)s) boleh keluar. Gate Out tercatat.",
                         plate=self.license_plate, name=self.name),
            "ticket": self._ticket_info(),
        }

    @api.model
    def action_gate_out_by_plate(self, license_plate, cabang_id=False):
        """Check Out dengan input nomor polisi (terutama untuk customer Fleet)."""
        self._check_any_group(GROUP_SECURITY)
        cabang = self._get_cabang(cabang_id)
        plate = self._validate_plate(license_plate)
        tickets = self.search(
            [
                ("cabang_id", "=", cabang.id),
                ("plate_key", "=", plate.replace(" ", "")),
                ("state", "not in", ("cancelled", "no_show")),
            ],
            order="check_in_time desc",
            limit=1,
        )
        if not tickets:
            return {"ok": False, "message": _("Nomor polisi %s tidak ditemukan di antrian.", plate)}
        ticket = tickets
        if ticket.state == "gate_out":
            return {
                "ok": False,
                "message": _("%(plate)s sudah Gate Out pada %(time)s.", plate=plate,
                             time=ticket._fmt_time(ticket.gate_out_time)),
                "ticket": ticket._ticket_info(),
            }
        if ticket.state != "finished":
            return {
                "ok": False,
                "message": _("Kendaraan %(plate)s belum selesai dikerjakan (status %(state)s).",
                             plate=plate, state=ticket._state_label()),
                "ticket": ticket._ticket_info(),
            }
        if ticket.customer_type == "fleet" or ticket.payment_state == "paid":
            return ticket._do_gate_out()
        return {
            "ok": False,
            "message": _("Customer Retail %s belum lunas. Check Out ditolak, arahkan ke kasir.", plate),
            "ticket": ticket._ticket_info(),
        }

    @api.model
    def action_gate_out_by_token(self, token):
        """Check Out dengan scan QR gate pass."""
        self._check_any_group(GROUP_SECURITY)
        token = (token or "").strip()
        # QR berisi URL gate pass; ambil token di bagian akhir.
        token = token.rstrip("/").rsplit("/", 1)[-1]
        ticket = self.search([("gate_pass_token", "=", token)], limit=1) if token else self
        if not ticket:
            return {"ok": False, "message": _("QR gate pass tidak dikenal.")}
        if ticket.state == "gate_out":
            return {
                "ok": False,
                "message": _("%(plate)s sudah Gate Out pada %(time)s.",
                             plate=ticket.license_plate,
                             time=ticket._fmt_time(ticket.gate_out_time)),
                "ticket": ticket._ticket_info(),
            }
        if ticket.state != "finished" or ticket.payment_state != "paid":
            return {
                "ok": False,
                "message": _("Gate pass %s tidak valid untuk keluar.", ticket.name),
                "ticket": ticket._ticket_info(),
            }
        return ticket._do_gate_out()

    # ------------------------------------------------------------------
    # Data untuk layar (Security app, Dashboard SA, Monitor TV)
    # ------------------------------------------------------------------
    def _fmt_time(self, dt):
        self.ensure_one()
        local = self.cabang_id._to_local(dt)
        return local.strftime("%H:%M") if local else ""

    def _ticket_info(self):
        self.ensure_one()
        now = fields.Datetime.now()
        wait_ref = self.first_call_time or now
        return {
            "id": self.id,
            "name": self.name,
            "queue_type": self.queue_type,
            "license_plate": self.license_plate,
            "state": self.state,
            "state_label": self._state_label(),
            "sa_name": self.sa_id.name or "",
            "meja": self.sa_id.meja or "",
            "check_in_time": self._fmt_time(self.check_in_time),
            "call_time": self._fmt_time(self.call_time),
            "wait_minutes": int((wait_ref - self.check_in_time).total_seconds() // 60)
            if self.check_in_time
            else 0,
            "call_count": self.call_count,
            "is_new_customer": self.is_new_customer,
            "verification_state": self.verification_state,
            "customer_type": self.customer_type,
            "payment_state": self.payment_state,
            "cashier_called": bool(self.cashier_call_time),
        }

    @api.model
    def security_today_list(self, cabang_id=False):
        self._check_any_group(GROUP_SECURITY, GROUP_SA)
        cabang = self._get_cabang(cabang_id)
        tickets = self.search(
            [("cabang_id", "=", cabang.id), ("date", "=", cabang._local_today())],
            order="check_in_time desc",
        )
        return [t._ticket_info() for t in tickets]

    @api.model
    def sa_dashboard_data(self):
        self._check_any_group(GROUP_SA)
        sa = self._get_current_sa(raise_if_missing=False)
        cabang = sa.cabang_id or self._get_cabang()
        today = cabang._local_today()
        base = [("cabang_id", "=", cabang.id)]
        waiting = self.search(base + [("date", "=", today), ("state", "=", "waiting")])
        absent = self.search(base + [("date", "=", today), ("state", "=", "absent")])
        mine = self.search(
            base + [("sa_id", "=", sa.id), ("state", "in", ("called", "in_progress", "finished"))],
            order="call_time desc",
        ) if sa else self.browse()
        served_today = self.search_count(
            base + [("date", "=", today), ("sa_id", "=", sa.id),
                    ("state", "in", ("in_progress", "finished", "gate_out"))]
        ) if sa else 0
        order = lambda r: (r.queue_type != "booking", r.number)  # noqa: E731
        return {
            "sa": {
                "name": sa.name,
                "meja": sa.meja,
                "booking_only": sa.booking_only,
            } if sa else False,
            "cabang": cabang.name,
            "today": today.strftime("%d-%m-%Y"),
            "called": [t._ticket_info() for t in mine.filtered(lambda r: r.state == "called")],
            "in_progress": [t._ticket_info() for t in mine.filtered(lambda r: r.state == "in_progress")],
            "finished": [t._ticket_info() for t in mine.filtered(lambda r: r.state == "finished")],
            "waiting": [t._ticket_info() for t in waiting.sorted(order)],
            "absent": [t._ticket_info() for t in absent.sorted(order)],
            "stats": {
                "waiting_booking": len(waiting.filtered(lambda r: r.queue_type == "booking")),
                "waiting_non_booking": len(waiting.filtered(lambda r: r.queue_type == "non_booking")),
                "served_today": served_today,
            },
        }

    @api.model
    def _monitor_data(self, cabang, after_log_id=None):
        """Data monitor TV. Hanya nomor antrian & meja (tanpa data IDMS).

        ``after_log_id`` None = pemuatan pertama (tanpa pengumuman lama);
        selain itu kirim panggilan dengan id log lebih besar.
        """
        today = cabang._local_today()
        base = [("cabang_id", "=", cabang.id), ("date", "=", today)]
        called = self.search(base + [("state", "=", "called")], order="call_time desc")
        waiting = self.search(base + [("state", "=", "waiting")], order="number")
        cashier = self.search(
            [("cabang_id", "=", cabang.id), ("state", "=", "finished"),
             ("payment_state", "=", "unpaid"),
             ("cashier_call_time", ">=", fields.Datetime.now() - timedelta(minutes=30))],
            order="cashier_call_time desc",
            limit=5,
        )
        Log = self.env["antrian.call.log"]
        last = Log.search([("cabang_id", "=", cabang.id)], limit=1, order="id desc")
        announcements = []
        if after_log_id is not None:
            logs = Log.search(
                [("cabang_id", "=", cabang.id), ("id", ">", after_log_id),
                 ("create_date", ">=", fields.Datetime.now() - timedelta(minutes=2))],
                order="id asc",
            )
            announcements = [
                {"id": log.id, "text": log.message, "number": log.queue_id.name,
                 "destination": log.destination or "", "kind": log.kind}
                for log in logs
            ]

        def panel(qtype):
            return {
                "called": [{"number": t.name, "meja": t.sa_id.meja or ""}
                           for t in called if t.queue_type == qtype],
                "waiting": [t.name for t in waiting if t.queue_type == qtype],
            }

        latest = Log.search(
            [("cabang_id", "=", cabang.id), ("create_date", ">=", fields.Datetime.now() - timedelta(minutes=30))],
            limit=1, order="id desc",
        )
        return {
            "cabang": cabang.name,
            "last_log_id": last.id or 0,
            "announcements": announcements,
            "latest": {"number": latest.queue_id.name, "destination": latest.destination or "",
                       "kind": latest.kind} if latest else False,
            "booking": panel("booking"),
            "non_booking": panel("non_booking"),
            "cashier": [t.name for t in cashier],
        }

    # ------------------------------------------------------------------
    # Cron
    # ------------------------------------------------------------------
    @api.model
    def _cron_housekeeping(self):
        """Dijalankan berkala (tiap 15 menit).

        * E5/No Show: setelah jam tutup, antrian hari ini yang Dipanggil/Tidak Hadir
          menjadi No Show.
        * E9/Reset harian: antrian hari sebelumnya yang masih terbuka ditutup
          (Menunggu -> Batal "Tidak Terlayani", Dipanggil/Tidak Hadir -> No Show).
          Nomor otomatis mulai dari 1 lagi karena dihitung per tanggal.
        """
        for cabang in self.env["antrian.cabang"].search([]):
            today = cabang._local_today()
            old = self.search(
                [("cabang_id", "=", cabang.id), ("date", "<", today), ("state", "in", OPEN_STATES)]
            )
            old.filtered(lambda r: r.state == "waiting").write(
                {"state": "cancelled", "cancel_reason": _("Tidak Terlayani (tutup harian)")}
            )
            old.filtered(lambda r: r.state in ("called", "absent")).write({"state": "no_show"})
            if cabang._is_past_closing():
                self.search(
                    [("cabang_id", "=", cabang.id), ("date", "=", today),
                     ("state", "in", ("called", "absent"))]
                ).write({"state": "no_show"})
