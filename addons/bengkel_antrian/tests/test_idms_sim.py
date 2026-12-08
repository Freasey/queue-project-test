from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "bengkel_antrian")
class TestIdmsSimulation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.cabang = cls.env["antrian.cabang"].create({
            "name": "Cabang IDMS", "sequence": 0, "tz": "UTC",
            "idms_mode": "simulation", "booking_tolerance_days": 1,
        })

        def user(login, *groups):
            return cls.env["res.users"].create({
                "name": login, "login": login,
                "groups_id": [(6, 0, [cls.env.ref("base.group_user").id]
                               + [cls.env.ref(f"bengkel_antrian.{g}").id for g in groups])],
            })

        cls.security = user("i_security", "group_antrian_security")
        cls.cashier = user("i_cashier", "group_antrian_cashier")
        cls.u_sa = user("i_sa", "group_antrian_sa")
        cls.env["antrian.service.advisor"].create(
            {"user_id": cls.u_sa.id, "cabang_id": cls.cabang.id, "meja": "Meja 9"})
        cls.Queue = cls.env["antrian.queue"]
        cls.Rsv = cls.env["idms.sim.reservation"]
        cls.WO = cls.env["idms.sim.work.order"]
        cls.Vehicle = cls.env["idms.sim.vehicle"]
        cls.SQ = cls.env["idms.sim.service.queue"]
        cls.now = fields.Datetime.now()

    def check_in(self, plate, booking=False):
        info = self.Queue.with_user(self.security).action_check_in(plate, booking, self.cabang.id)
        return self.Queue.browse(info["id"])

    def serve(self, ticket):
        ticket.with_user(self.u_sa).action_call()
        ticket.with_user(self.u_sa).action_start_service()
        ticket.with_user(self.u_sa).action_finish()

    def gate_out(self, plate):
        return self.Queue.with_user(self.security).action_gate_out_by_plate(plate, self.cabang.id)

    def test_booking_from_reservation(self):
        rsv = self.Rsv.create({"license_plate": "b 7001 rsv", "scheduled_arrival": self.now,
                               "customer_name": "Agus", "vehicle_model": "Avanza"})
        self.assertEqual(rsv.license_plate, "B 7001 RSV")
        self.assertTrue(rsv.name.startswith("RSV/"))
        t = self.check_in("B 7001 RSV")
        self.assertEqual(t.queue_type, "booking")
        self.assertEqual(t.verification_state, "verified")
        self.assertFalse(t.is_new_customer)
        self.assertEqual(t.booking_reference, rsv.name)
        self.assertEqual(t.customer_name, "Agus")
        self.assertEqual(rsv.state, "arrived")
        self.assertEqual(rsv.queue_name, t.name)
        self.assertEqual(t.idms_sync_state, "synced")
        log = self.SQ.search([("queue_id", "=", t.id)])
        self.assertEqual(len(log), 1)
        self.assertEqual((log.event, log.license_plate, log.queue_name), ("Check In", "B 7001 RSV", t.name))

    def test_manual_flag_ignored_when_idms_available(self):
        t = self.check_in("B 7002 XX", booking=True)
        self.assertEqual(t.queue_type, "non_booking")
        self.assertTrue(t.is_new_customer)
        self.assertEqual(t.verification_state, "verified")

    def test_double_booking_takes_nearest(self):
        far = self.Rsv.create({"license_plate": "D 7003 RSV",
                               "scheduled_arrival": self.now + timedelta(hours=6)})
        near = self.Rsv.create({"license_plate": "D 7003 RSV",
                                "scheduled_arrival": self.now - timedelta(minutes=30)})
        t = self.check_in("D 7003 RSV")
        self.assertEqual(t.booking_reference, near.name)
        self.assertEqual((near.state, far.state), ("arrived", "booked"))

    def test_booking_tolerance(self):
        self.Rsv.create({"license_plate": "F 7004 RSV", "customer_name": "Fajar",
                         "scheduled_arrival": self.now - timedelta(days=3)})
        self.Rsv.create({"license_plate": "F 7005 RSV",
                         "scheduled_arrival": self.now - timedelta(days=3)})
        late = self.check_in("F 7004 RSV")
        self.assertEqual(late.queue_type, "non_booking")
        self.assertFalse(late.is_new_customer)
        self.assertEqual(late.customer_name, "Fajar")
        self.cabang.booking_tolerance_days = 3
        self.assertEqual(self.check_in("F 7005 RSV").queue_type, "booking")

    def test_vehicle_data_from_latest_work_order(self):
        self.Vehicle.create({"license_plate": "B 7006 VHC", "customer_name": "Dari Vehicle",
                             "vehicle_model": "Calya"})
        self.WO.create({"license_plate": "B 7006 VHC", "customer_name": "PKB Lama",
                        "pkb_date": self.now - timedelta(days=200)})
        self.WO.create({"license_plate": "B 7006 VHC", "customer_name": "PKB Terakhir",
                        "customer_type": "fleet", "pkb_date": self.now - timedelta(days=10)})
        t = self.check_in("B 7006 VHC")
        self.assertEqual(t.queue_type, "non_booking")
        self.assertFalse(t.is_new_customer)
        self.assertEqual(t.customer_name, "PKB Terakhir")
        self.assertEqual(t.vehicle_model, "Calya")
        self.assertEqual(t.customer_type, "fleet")

    def test_idms_down_then_resync(self):
        rsv = self.Rsv.create({"license_plate": "B 7007 RSV", "scheduled_arrival": self.now,
                               "customer_name": "Budi"})
        self.cabang.idms_sim_down = True
        cfg = self.Queue.with_user(self.security).security_config(self.cabang.id)
        self.assertFalse(cfg["idms_available"])
        t = self.check_in("B 7007 RSV", booking=True)
        self.assertEqual(t.queue_type, "booking")
        self.assertEqual(t.verification_state, "unverified")
        self.assertEqual(t.idms_sync_state, "pending")
        self.assertFalse(self.SQ.search([("queue_id", "=", t.id)]))
        self.assertEqual(self.cabang.idms_pending_count, 1)

        self.cabang.idms_sim_down = False
        self.assertEqual(t.idms_sync_state, "synced")
        self.assertEqual(t.verification_state, "verified")
        self.assertEqual(t.customer_name, "Budi")
        self.assertEqual(rsv.state, "arrived")
        self.assertEqual(self.SQ.search([("queue_id", "=", t.id)]).event, "Kirim ulang (IDMS sempat down)")

    def test_cron_resends_pending(self):
        self.cabang.idms_sim_down = True
        t = self.check_in("B 7008 XX")
        self.assertEqual(t.idms_sync_state, "pending")
        self.env.flush_all()
        self.env.cr.execute("UPDATE antrian_cabang SET idms_sim_down = false WHERE id = %s", [self.cabang.id])
        self.cabang.invalidate_recordset()
        self.Queue._cron_housekeeping()
        self.assertEqual(t.idms_sync_state, "synced")

    def test_pkb_created_and_checkout_uses_pkb(self):
        t = self.check_in("B 7009 XX")
        self.serve(t)
        self.assertTrue(t.pkb_number.startswith("PKB/"))
        pkb = self.WO.search([("name", "=", t.pkb_number)])
        self.assertEqual((pkb.queue_name, pkb.license_plate, pkb.payment_state), (t.name, "B 7009 XX", "unpaid"))
        events = self.SQ.search([("queue_id", "=", t.id)], order="id").mapped("event")
        self.assertEqual(events, ["Check In", "Dipanggil / assign SA", "Mulai Layani", "Finish"])

        self.assertFalse(self.gate_out("B 7009 XX")["ok"])
        pkb.payment_state = "paid"
        res = self.gate_out("B 7009 XX")
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(self.SQ.search([("queue_id", "=", t.id)], limit=1).event, "Gate Out")

    def test_checkout_fleet_from_pkb(self):
        t = self.check_in("B 7010 XX")
        self.serve(t)
        self.WO.search([("name", "=", t.pkb_number)]).customer_type = "fleet"
        res = self.gate_out("B 7010 XX")
        self.assertTrue(res["ok"], res["message"])

    def test_cashier_paid_updates_pkb(self):
        t = self.check_in("B 7011 XX")
        self.serve(t)
        t.with_user(self.cashier).action_mark_paid()
        self.assertEqual(self.WO.search([("name", "=", t.pkb_number)]).payment_state, "paid")

    def test_mode_off_does_nothing(self):
        self.cabang.idms_mode = "off"
        t = self.check_in("B 7012 XX", booking=True)
        self.assertEqual((t.queue_type, t.verification_state, t.idms_sync_state),
                         ("booking", "unverified", "na"))
        self.serve(t)
        self.assertFalse(t.pkb_number)
        self.assertFalse(self.SQ.search([("queue_id", "=", t.id)]))
