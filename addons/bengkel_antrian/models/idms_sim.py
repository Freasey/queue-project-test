from odoo import _, api, fields, models

from .antrian_queue import normalize_plate


def plate_key(plate):
    return normalize_plate(plate).replace(" ", "")


class IdmsSimPlateMixin(models.AbstractModel):
    _name = "idms.sim.plate.mixin"
    _description = "Simulasi IDMS: nomor polisi"

    license_plate = fields.Char("Nomor Polisi", required=True, index=True)
    plate_key = fields.Char(compute="_compute_plate_key", store=True, index=True)

    @api.depends("license_plate")
    def _compute_plate_key(self):
        for rec in self:
            rec.plate_key = plate_key(rec.license_plate)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("license_plate"):
                vals["license_plate"] = normalize_plate(vals["license_plate"])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("license_plate"):
            vals["license_plate"] = normalize_plate(vals["license_plate"])
        return super().write(vals)


class IdmsSimReservation(models.Model):
    _name = "idms.sim.reservation"
    _inherit = ["idms.sim.plate.mixin"]
    _description = "Simulasi IDMS: Reservation"
    _order = "scheduled_arrival desc, id desc"

    name = fields.Char(
        "No. Reservasi", required=True, copy=False, readonly=True,
        default=lambda self: _("Baru"),
    )
    scheduled_arrival = fields.Datetime(
        "Scheduled Arrival Date And Time", required=True, default=fields.Datetime.now
    )
    customer_name = fields.Char("Nama Customer")
    customer_phone = fields.Char("No. HP")
    vehicle_model = fields.Char("Model Kendaraan")
    service_type = fields.Char("Jenis Service")
    state = fields.Selection(
        [("booked", "Booked"), ("arrived", "Sudah Datang"), ("cancelled", "Batal")],
        string="Status", default="booked", required=True,
        help="Reservasi yang dipakai saat Check In otomatis menjadi Sudah Datang. "
        "Kembalikan ke Booked untuk mencoba lagi.",
    )
    queue_name = fields.Char("Nomor Antrian", readonly=True)
    note = fields.Text("Catatan")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == _("Baru"):
                vals["name"] = self.env["ir.sequence"].next_by_code("idms.sim.reservation") or "/"
        return super().create(vals_list)


class IdmsSimVehicle(models.Model):
    _name = "idms.sim.vehicle"
    _inherit = ["idms.sim.plate.mixin"]
    _description = "Simulasi IDMS: Vehicle Information"
    _order = "license_plate"
    _rec_name = "license_plate"

    vin = fields.Char("No. Rangka (VIN)")
    vehicle_model = fields.Char("Model Kendaraan")
    year = fields.Integer("Tahun")
    customer_name = fields.Char("Nama Customer")
    customer_phone = fields.Char("No. HP")
    customer_type = fields.Selection(
        [("retail", "Retail"), ("fleet", "Fleet")], string="Tipe Customer",
        default="retail", required=True,
    )
    work_order_ids = fields.One2many(
        "idms.sim.work.order", compute="_compute_work_orders", string="Riwayat PKB"
    )
    work_order_count = fields.Integer(compute="_compute_work_orders", string="Jumlah PKB")

    _sql_constraints = [
        ("plate_key_uniq", "unique(plate_key)", "Nomor polisi sudah terdaftar di Vehicle Information."),
    ]

    def _compute_work_orders(self):
        WO = self.env["idms.sim.work.order"]
        for rec in self:
            rec.work_order_ids = WO.search([("plate_key", "=", rec.plate_key)]) if rec.plate_key else WO
            rec.work_order_count = len(rec.work_order_ids)


class IdmsSimWorkOrder(models.Model):
    _name = "idms.sim.work.order"
    _inherit = ["idms.sim.plate.mixin"]
    _description = "Simulasi IDMS: Work Order / PKB"
    _order = "pkb_date desc, id desc"

    name = fields.Char(
        "No. PKB", required=True, copy=False, readonly=True, default=lambda self: _("Baru")
    )
    pkb_date = fields.Datetime("Tanggal PKB", required=True, default=fields.Datetime.now)
    customer_name = fields.Char("Nama Customer")
    customer_phone = fields.Char("No. HP")
    vehicle_model = fields.Char("Model Kendaraan")
    customer_type = fields.Selection(
        [("retail", "Retail"), ("fleet", "Fleet")], string="Tipe Customer",
        default="retail", required=True,
    )
    payment_state = fields.Selection(
        [("unpaid", "Belum Lunas"), ("paid", "Lunas")], string="Status Bayar",
        default="unpaid", required=True,
    )
    amount = fields.Float("Total Biaya")
    sa_name = fields.Char("Service Advisor")
    queue_name = fields.Char("Nomor Antrian")
    note = fields.Text("Pekerjaan / Catatan")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == _("Baru"):
                vals["name"] = self.env["ir.sequence"].next_by_code("idms.sim.work.order") or "/"
        return super().create(vals_list)


class IdmsSimServiceQueue(models.Model):
    _name = "idms.sim.service.queue"
    _description = "Simulasi IDMS: Service Queue"
    _order = "id desc"

    queue_id = fields.Many2one("antrian.queue", string="Antrian (Odoo)", ondelete="set null", index=True)
    cabang_name = fields.Char("Cabang")
    queue_name = fields.Char("Nomor Antrian")
    queue_type = fields.Char("Tipe")
    license_plate = fields.Char("Nomor Polisi")
    check_in_time = fields.Datetime("Waktu Check In")
    sa_name = fields.Char("Service Advisor")
    status = fields.Char("Status Antrian")
    event = fields.Char("Kejadian")
    received_time = fields.Datetime("Diterima IDMS", default=fields.Datetime.now)


EVENT_LABELS = {
    "check_in": "Check In",
    "call": "Dipanggil / assign SA",
    "start": "Mulai Layani",
    "finish": "Finish",
    "transfer": "Transfer SA",
    "gate_out": "Gate Out",
    "resync": "Kirim ulang (IDMS sempat down)",
}


class AntrianIdms(models.AbstractModel):

    _name = "antrian.idms"
    _description = "Adapter IDMS"

    @api.model
    def is_available(self, cabang):
        return cabang.idms_mode == "simulation" and not cabang.idms_sim_down

    @api.model
    def lookup(self, cabang, plate, now=None):
        if not self.is_available(cabang):
            return None
        key = plate_key(plate)
        now = now or fields.Datetime.now()
        today = cabang._local_today()
        tol = cabang.booking_tolerance_days

        reservations = self.env["idms.sim.reservation"].sudo().search(
            [("plate_key", "=", key), ("state", "=", "booked")]
        )

        def in_tolerance(rsv):
            if not tol:
                return True
            return abs((cabang._to_local(rsv.scheduled_arrival).date() - today).days) <= tol

        valid = reservations.filtered(in_tolerance)
        booking = min(valid, key=lambda r: abs(r.scheduled_arrival - now), default=None)

        wo = self.env["idms.sim.work.order"].sudo().search(
            [("plate_key", "=", key)], order="pkb_date desc, id desc", limit=1
        )
        vehicle = self.env["idms.sim.vehicle"].sudo().search([("plate_key", "=", key)], limit=1)
        other_rsv = reservations[:1]

        sources = [s for s in (booking, wo, vehicle, other_rsv) if s]

        def first(field):
            for src in sources:
                value = src[field] if field in src._fields else False
                if value:
                    return value
            return False

        return {
            "booking": bool(booking),
            "found": bool(sources),
            "booking_reference": booking.name if booking else False,
            "reservation_id": booking.id if booking else False,
            "customer_name": first("customer_name"),
            "customer_phone": first("customer_phone"),
            "vehicle_model": first("vehicle_model"),
            "customer_type": (wo or vehicle).customer_type if (wo or vehicle) else "retail",
        }

    @api.model
    def mark_reservation_arrived(self, reservation_id, ticket):
        if reservation_id:
            self.env["idms.sim.reservation"].sudo().browse(reservation_id).write(
                {"state": "arrived", "queue_name": ticket.name}
            )

    @api.model
    def push_service_queue(self, ticket, event):
        if not self.is_available(ticket.cabang_id):
            return None
        self.env["idms.sim.service.queue"].sudo().create(
            {
                "queue_id": ticket.id,
                "cabang_name": ticket.cabang_id.name,
                "queue_name": ticket.name,
                "queue_type": dict(ticket._fields["queue_type"].selection).get(ticket.queue_type),
                "license_plate": ticket.license_plate,
                "check_in_time": ticket.check_in_time,
                "sa_name": ticket.sa_id.name or False,
                "status": ticket._state_label(),
                "event": EVENT_LABELS.get(event, event),
            }
        )
        return True

    @api.model
    def create_pkb(self, ticket):
        if not self.is_available(ticket.cabang_id):
            return None
        pkb = self.env["idms.sim.work.order"].sudo().create(
            {
                "license_plate": ticket.license_plate,
                "pkb_date": fields.Datetime.now(),
                "customer_name": ticket.customer_name,
                "customer_phone": ticket.customer_phone,
                "vehicle_model": ticket.vehicle_model,
                "customer_type": ticket.customer_type,
                "sa_name": ticket.sa_id.name,
                "queue_name": ticket.name,
            }
        )
        return pkb.name

    def _find_pkb(self, ticket):
        if not ticket.pkb_number:
            return self.env["idms.sim.work.order"]
        return self.env["idms.sim.work.order"].sudo().search(
            [("name", "=", ticket.pkb_number)], limit=1
        )

    @api.model
    def get_pkb_status(self, ticket):
        if not self.is_available(ticket.cabang_id):
            return None
        pkb = self._find_pkb(ticket)
        if not pkb:
            return None
        return {"name": pkb.name, "customer_type": pkb.customer_type, "payment_state": pkb.payment_state}

    @api.model
    def mark_pkb_paid(self, ticket):
        if not self.is_available(ticket.cabang_id):
            return None
        pkb = self._find_pkb(ticket)
        if pkb:
            pkb.payment_state = "paid"
        return True


class AntrianCabangIdms(models.Model):
    _inherit = "antrian.cabang"

    idms_mode = fields.Selection(
        [("off", "Tidak aktif (input manual)"), ("simulation", "Simulasi IDMS (data di Odoo)")],
        string="Integrasi IDMS",
        default="simulation",
        required=True,
        help="Tidak aktif: Security menandai Booking manual, SA mengisi data customer. "
        "Simulasi: data diambil dari menu Simulasi IDMS.",
    )
    idms_sim_down = fields.Boolean(
        "Simulasi IDMS Down",
        help="Centang untuk meniru IDMS mati/timeout (skenario E7): antrian tetap dibuat "
        "dengan status Belum Terverifikasi dan dikirim ulang otomatis setelah IDMS normal.",
    )
    idms_pending_count = fields.Integer(
        "Menunggu Kirim Ulang", compute="_compute_idms_pending_count"
    )

    def _compute_idms_pending_count(self):
        Queue = self.env["antrian.queue"]
        for cabang in self:
            cabang.idms_pending_count = Queue.search_count(
                [("cabang_id", "=", cabang.id), ("idms_sync_state", "=", "pending")]
            )

    def write(self, vals):
        res = super().write(vals)
        if vals.get("idms_sim_down") is False or vals.get("idms_mode") == "simulation":
            self.env["antrian.queue"]._idms_resync(self)
        return res

    def action_idms_resync(self):
        self.env["antrian.queue"]._idms_resync(self)
        return True

    def action_open_idms_service_queue(self):
        return self.env["ir.actions.act_window"]._for_xml_id(
            "bengkel_antrian.action_idms_sim_service_queue"
        )
