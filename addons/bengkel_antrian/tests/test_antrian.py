from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.antrian_queue import normalize_plate, spoken_plate


@tagged("post_install", "-at_install", "bengkel_antrian")
class TestAntrian(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.cabang = cls.env["antrian.cabang"].create({"name": "Cabang Test", "sequence": 0, "max_recall": 2})

        def user(login, *groups):
            return cls.env["res.users"].create({
                "name": login, "login": login,
                "groups_id": [(6, 0, [cls.env.ref("base.group_user").id]
                               + [cls.env.ref(f"bengkel_antrian.{g}").id for g in groups])],
            })

        cls.security = user("t_security", "group_antrian_security")
        cls.cashier = user("t_cashier", "group_antrian_cashier")
        cls.u_sa1 = user("t_sa1", "group_antrian_sa")
        cls.u_sa2 = user("t_sa2", "group_antrian_sa")
        cls.u_sa_booking = user("t_sa3", "group_antrian_sa")
        SA = cls.env["antrian.service.advisor"]
        cls.sa1 = SA.create({"user_id": cls.u_sa1.id, "cabang_id": cls.cabang.id, "meja": "Meja 1"})
        cls.sa2 = SA.create({"user_id": cls.u_sa2.id, "cabang_id": cls.cabang.id, "meja": "Meja 2"})
        cls.sa_booking = SA.create({"user_id": cls.u_sa_booking.id, "cabang_id": cls.cabang.id,
                                    "meja": "Meja 3", "booking_only": True})
        cls.Queue = cls.env["antrian.queue"]

    def check_in(self, plate, booking=False):
        info = self.Queue.with_user(self.security).action_check_in(plate, booking, self.cabang.id)
        return self.Queue.browse(info["id"])

    def as_sa(self, user):
        return self.Queue.with_user(user)

    # ------------------------------------------------------------ util
    def test_plate_helpers(self):
        self.assertEqual(normalize_plate("  b 1234   xyz "), "B 1234 XYZ")
        self.assertEqual(spoken_plate("B 1234 XYZ"), "B, 1 2 3 4, X Y Z")
        with self.assertRaises(ValidationError):
            self.check_in("B-1234/XYZ")

    # ------------------------------------------------------------ check in
    def test_numbering_separate_counters(self):
        n1 = self.check_in("B 1 AA")
        b1 = self.check_in("B 2 AA", booking=True)
        n2 = self.check_in("B 3 AA")
        b2 = self.check_in("B 4 AA", booking=True)
        self.assertEqual([n1.name, n2.name, b1.name, b2.name], ["N-001", "N-002", "B-001", "B-002"])
        self.assertEqual(n1.state, "waiting")
        self.assertEqual(n1.verification_state, "unverified")

    def test_duplicate_check_in_rejected(self):
        t = self.check_in("b 1234 xyz")
        with self.assertRaisesRegex(UserError, t.name):
            self.check_in("B1234XYZ")
        # Setelah dibatalkan, boleh check in lagi.
        t.with_user(self.security).action_cancel_direct("Salah input")
        self.assertEqual(self.check_in("B 1234 XYZ").name, "N-002")

    def test_daily_reset(self):
        t = self.check_in("B 10 AA")
        t.date = fields.Date.today() - timedelta(days=1)
        self.Queue._cron_housekeeping()
        self.assertEqual(t.state, "cancelled")
        self.assertEqual(self.check_in("B 11 AA").name, "N-001")

    def test_edit_plate_only_while_waiting(self):
        t = self.check_in("B 20 AA")
        t.with_user(self.security).write({"license_plate": "b 21 aa"})
        self.assertEqual(t.license_plate, "B 21 AA")
        self.as_sa(self.u_sa1).action_call_next()
        with self.assertRaises(UserError):
            t.with_user(self.security).write({"license_plate": "B 22 AA"})

    # ------------------------------------------------------------ panggil
    def test_call_next_booking_first_and_assign(self):
        n1 = self.check_in("B 30 AA")
        b1 = self.check_in("B 31 AA", booking=True)
        info = self.as_sa(self.u_sa1).action_call_next()
        self.assertEqual(info["id"], b1.id)
        self.assertEqual(b1.state, "called")
        self.assertEqual(b1.sa_id, self.sa1)
        log = b1.call_log_ids
        self.assertEqual(len(log), 1)
        self.assertIn("Nomor antrian B 1, kendaraan B, 3 1, A A, silakan menuju Meja 1", log.message)
        # SA lain mendapat nomor berikutnya.
        self.assertEqual(self.as_sa(self.u_sa2).action_call_next()["id"], n1.id)

    def test_sa_must_finish_current_call(self):
        self.check_in("B 40 AA")
        self.check_in("B 41 AA")
        self.as_sa(self.u_sa1).action_call_next()
        with self.assertRaises(UserError):
            self.as_sa(self.u_sa1).action_call_next()

    def test_booking_only_sa(self):
        n1 = self.check_in("B 50 AA")
        with self.assertRaises(UserError):
            self.as_sa(self.u_sa_booking).action_call_next()
        with self.assertRaises(UserError):
            n1.with_user(self.u_sa_booking).action_call()

    def test_call_taken_by_other_sa(self):
        t = self.check_in("B 60 AA")
        t.with_user(self.u_sa1).action_call()
        with self.assertRaises(UserError):
            t.with_user(self.u_sa2).action_call()

    def test_recall_then_absent_then_no_show(self):
        t = self.check_in("B 70 AA")
        t.with_user(self.u_sa1).action_call()
        t.with_user(self.u_sa1).action_recall()
        self.assertEqual(t.state, "called")
        t.with_user(self.u_sa1).action_recall()  # max_recall = 2
        self.assertEqual(t.state, "absent")
        self.assertEqual(t.call_count, 3)
        # Masih bisa dipanggil lagi sebelum jam tutup.
        t.with_user(self.u_sa2).action_call()
        self.assertEqual(t.sa_id, self.sa2)
        t.with_user(self.u_sa2).action_mark_absent()
        with patch.object(type(self.cabang), "_is_past_closing", return_value=True):
            self.Queue._cron_housekeeping()
        self.assertEqual(t.state, "no_show")

    def test_other_sa_cannot_process(self):
        t = self.check_in("B 80 AA")
        t.with_user(self.u_sa1).action_call()
        with self.assertRaises(UserError):
            t.with_user(self.u_sa2).action_start_service()

    def test_transfer(self):
        t = self.check_in("B 90 AA")
        t.with_user(self.u_sa1).action_call()
        wiz = self.env["antrian.transfer.wizard"].with_user(self.u_sa1).create(
            {"queue_id": t.id, "new_sa_id": self.sa2.id})
        wiz.action_transfer()
        self.assertEqual(t.sa_id, self.sa2)
        self.assertEqual(t.call_log_ids[0].kind, "transfer")
        t.with_user(self.u_sa2).action_start_service()
        self.assertEqual(t.state, "in_progress")

    # ------------------------------------------------------------ alur penuh
    def test_full_flow_retail_and_gate_pass(self):
        t = self.check_in("B 100 AA", booking=True)
        sa = self.as_sa(self.u_sa1)
        sa.action_call_next()
        t.with_user(self.u_sa1).action_start_service()
        t.with_user(self.u_sa1).action_finish()
        self.assertEqual(t.state, "finished")
        self.assertGreaterEqual(t.service_minutes, 0)
        t.with_user(self.u_sa1).action_counter_call()
        self.assertEqual(t.call_log_ids[0].kind, "cashier")
        self.assertIn("kasir untuk pembayaran", t.call_log_ids[0].message)

        # Retail belum lunas: ditolak.
        res = self.Queue.with_user(self.security).action_gate_out_by_plate("B 100 AA", self.cabang.id)
        self.assertFalse(res["ok"])
        # SA tidak boleh menandai lunas.
        with self.assertRaises(AccessError):
            t.with_user(self.u_sa1).action_mark_paid()
        t.with_user(self.cashier).action_mark_paid()
        self.assertTrue(t.gate_pass_token)
        res = self.Queue.with_user(self.security).action_gate_out_by_token(
            f"https://contoh/antrian/gatepass/{t.gate_pass_token}")
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(t.state, "gate_out")
        # QR tidak bisa dipakai dua kali.
        res = self.Queue.with_user(self.security).action_gate_out_by_token(t.gate_pass_token)
        self.assertFalse(res["ok"])

    def test_fleet_gate_out_without_payment(self):
        t = self.check_in("B 110 AA")
        t.with_user(self.u_sa1).action_call()
        t.with_user(self.u_sa1).write({"customer_type": "fleet"})
        res = self.Queue.with_user(self.security).action_gate_out_by_plate("B 110 AA", self.cabang.id)
        self.assertFalse(res["ok"])  # belum selesai dikerjakan
        t.with_user(self.u_sa1).action_start_service()
        t.with_user(self.u_sa1).action_finish()
        res = self.Queue.with_user(self.security).action_gate_out_by_plate("B 110 AA", self.cabang.id)
        self.assertTrue(res["ok"], res["message"])

    def test_security_cannot_call(self):
        self.check_in("B 120 AA")
        with self.assertRaises(AccessError):
            self.Queue.with_user(self.security).action_call_next()

    # ------------------------------------------------------------ layar
    def test_monitor_data(self):
        b1 = self.check_in("B 130 AA", booking=True)
        self.check_in("B 131 AA")
        first = self.Queue.sudo()._monitor_data(self.cabang)
        self.assertEqual(first["booking"]["waiting"], ["B-001"])
        self.assertEqual(first["announcements"], [])
        b1.with_user(self.u_sa1).action_call()
        data = self.Queue.sudo()._monitor_data(self.cabang, first["last_log_id"])
        self.assertEqual(data["booking"]["called"], [{"number": "B-001", "meja": "Meja 1"}])
        self.assertEqual(data["non_booking"]["waiting"], ["N-001"])
        self.assertEqual(len(data["announcements"]), 1)
        # Monitor tidak menampilkan nomor polisi (data IDMS hanya di backend).
        self.assertNotIn("license_plate", str(data["booking"]))

    def test_dashboard_data(self):
        self.check_in("B 140 AA")
        self.check_in("B 141 AA", booking=True)
        data = self.as_sa(self.u_sa1).sa_dashboard_data()
        self.assertEqual([t["name"] for t in data["waiting"]], ["B-001", "N-001"])
        self.assertEqual(data["sa"]["meja"], "Meja 1")
