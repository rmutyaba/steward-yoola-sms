# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
"""Yoola SMS. The HTTP API is mocked: nothing is ever sent to yoolasms.com."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import requests

from odoo import fields
from odoo.addons.steward_sms_yoola.tools import yoola
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged

POST = "odoo.addons.steward_sms_yoola.tools.yoola.requests.post"
SECRET = "whsec_test_123"
SENT = {
    "status": "success",
    "message_id": 12345,
    "recipients": 1,
    "successful": 1,
    "failed": 0,
    "credits_used": 1,
    "balance": 4350,
}


def response(status, payload):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    resp = MagicMock(status_code=status, content=text.encode(), text=text)
    if isinstance(payload, str):
        resp.json.side_effect = ValueError("not json")
    else:
        resp.json.return_value = payload
    return resp


class YoolaCase(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write(
            {
                "country_id": cls.env.ref("base.ug").id,
                "sms_yoola_active": True,
                "sms_yoola_api_key": "key-123",
                "sms_yoola_sender": "RBMLTD",
                "sms_yoola_sandbox": False,
                "sms_yoola_callback_secret": SECRET,
                "sms_yoola_low_balance": 100,
            }
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Ruth Namubiru", "phone": "0772 123456", "company_id": cls.company.id}
        )
        cls.admin = cls.env["res.users"].create(
            {
                "name": "Yo Admin",
                "login": "yo_admin",
                "email": "yo.admin@example.com",
                "group_ids": [(6, 0, cls.env.ref("base.group_system").ids)],
                "company_id": cls.company.id,
                "company_ids": [(6, 0, cls.company.ids)],
            }
        )

    def send_sms(self, body="Hello Ruth", result=None, partner=None):
        with patch(POST, return_value=result or response(200, SENT)) as post:
            message = (partner or self.partner)._message_sms(body)
        notification = message.notification_ids.filtered(lambda n: n.notification_type == "sms")
        return post, message, notification

    def admin_notices(self, subject):
        return self.env["mail.message"].search(
            [("partner_ids", "in", self.admin.partner_id.ids), ("subject", "=", subject)]
        )


@tagged("post_install", "-at_install")
class TestYoolaClient(YoolaCase):
    def test_helpers(self):
        self.assertEqual(yoola.number_digits("+256 772-123456"), "256772123456")
        self.assertTrue(yoola.valid_sender("RBMLTD"))
        self.assertFalse(yoola.valid_sender("RBM LTD"))
        self.assertFalse(yoola.valid_sender("ABCDEFGHIJKL"))
        self.assertEqual(yoola.delivery_status("DELIVRD"), "delivered")
        self.assertEqual(yoola.delivery_status("Undelivered"), "failed")
        self.assertEqual(yoola.delivery_status("rejected"), "rejected")
        self.assertIsNone(yoola.delivery_status("queued"))
        self.assertEqual(yoola.keyword(" stop "), "stop")
        self.assertEqual(yoola.keyword("Stop All"), "stop")
        self.assertEqual(yoola.keyword("start"), "start")
        self.assertIsNone(yoola.keyword("stop the noise"))
        self.assertEqual(yoola.parse_time("2027-01-15 10:00:05"), datetime(2027, 1, 15, 7, 0, 5))
        self.assertEqual(yoola.parse_time("2027-01-15T10:00:05Z"), datetime(2027, 1, 15, 10, 0, 5))
        self.assertIsNone(yoola.parse_time("soon"))
        self.assertEqual(yoola.read_balance({"data": {"credits": "1,250"}}), 1250)
        self.assertIsNone(yoola.read_balance({"status": "success"}))
        self.assertEqual(len(yoola.report_entries({"data": [{"status": "x"}, {"phone": "1"}]})), 1)
        self.assertEqual(len(yoola.report_entries({"message_id": 1, "status": "Delivered"})), 1)

    def test_signature(self):
        raw = b'{"a": 1}'
        good = hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        self.assertTrue(yoola.signature_ok(SECRET, raw, good))
        self.assertTrue(yoola.signature_ok(SECRET, raw, good.upper()))
        self.assertFalse(yoola.signature_ok(SECRET, raw + b" ", good))
        self.assertFalse(yoola.signature_ok("", raw, good))
        self.assertFalse(yoola.signature_ok(SECRET, raw, ""))

    def test_client_errors(self):
        client = yoola.YoolaClient("k")
        cases = [
            (response(401, {"message": "Invalid API key"}), "auth"),
            (response(200, {"status": "error", "message": "Insufficient credit"}), "credit"),
            (response(200, dict(SENT, successful=0, failed=1, message="Invalid phone number")), "number"),
            (response(502, "<html>Bad gateway</html>"), "server"),
        ]
        for resp, kind in cases:
            with self.subTest(kind=kind), patch(POST, return_value=resp), self.assertRaises(yoola.YoolaError) as err:
                client.send("+256772123456", "Hi")
            self.assertEqual(err.exception.kind, kind)
        with self.assertRaises(yoola.YoolaError):
            yoola.YoolaClient("").balance()


@tagged("post_install", "-at_install")
class TestYoolaSending(YoolaCase):
    def test_sms_from_any_record_goes_through_yoola(self):
        post, _message, notification = self.send_sms()
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[0], "https://yoolasms.com/api/v1/send")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["api_key"], "key-123")
        self.assertEqual(payload["phone"], "256772123456")
        self.assertEqual(payload["sender"], "RBMLTD")
        self.assertEqual(payload["message"], "Hello Ruth")
        self.assertNotIn("sandbox", payload)
        self.assertEqual(notification.notification_status, "pending")
        tracker = notification.sms_tracker_ids
        self.assertEqual(tracker.sms_yoola_message_id, "12345")
        self.assertEqual(tracker.sms_yoola_company_id, self.company)
        self.assertEqual(self.company.sms_yoola_balance, 4350)

    def test_same_text_to_many_numbers_is_one_request(self):
        sms = self.env["sms.sms"].create(
            [{"number": n, "body": "Classes resume Monday"} for n in ("+256772000001", "+256772000002")]
        )
        with patch(POST, return_value=response(200, dict(SENT, recipients=2, successful=2))) as post:
            sms._send(unlink_sent=False)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["json"]["phone"], "256772000001,256772000002")
        self.assertEqual(set(sms.mapped("state")), {"pending"})

    def test_sandbox(self):
        self.company.write({"sms_yoola_sandbox": True, "sms_yoola_sender": False})
        post, _message, notification = self.send_sms(result=response(200, {"status": "success"}))
        self.assertIs(post.call_args.kwargs["json"]["sandbox"], True)
        self.assertNotIn("sender", post.call_args.kwargs["json"])
        self.assertEqual(notification.notification_status, "sent")

    def test_errors_show_on_the_message(self):
        for resp, failure_type in [
            (response(401, {"message": "Invalid API key"}), "sms_acc"),
            (response(200, {"status": "error", "message": "Insufficient credit"}), "sms_credit"),
            (response(500, {}), "sms_server"),
        ]:
            with self.subTest(failure_type=failure_type):
                _post, _message, notification = self.send_sms(result=resp)
                self.assertEqual(notification.notification_status, "exception")
                self.assertEqual(notification.failure_type, failure_type)

    def test_network_down(self):
        with patch(POST, side_effect=requests.ConnectionError("no route")):
            message = self.partner._message_sms("Hello")
        notification = message.notification_ids
        self.assertEqual(notification.notification_status, "exception")
        self.assertEqual(notification.failure_type, "sms_server")

    def test_other_companies_keep_their_provider(self):
        self.company.sms_yoola_active = False
        with patch(POST) as post, patch("odoo.addons.sms.tools.sms_api.SmsApi._send_sms_batch", return_value=[]) as iap:
            self.partner._message_sms("Hello")
        post.assert_not_called()
        iap.assert_called_once()

    def test_sender_id_checked(self):
        with self.assertRaises(ValidationError):
            self.company.sms_yoola_sender = "RBM LIMITED"
        self.company.sms_yoola_sender = "RBM2027"

    def test_settings_and_secrets(self):
        settings = self.env["res.config.settings"].create({})
        self.assertTrue(settings.sms_yoola_active)
        action = settings.action_sms_yoola_account()
        self.assertEqual(action["res_id"], self.company.id)
        user = self.env["res.users"].create(
            {"name": "Yo User", "login": "yo_user", "group_ids": [(6, 0, self.env.ref("base.group_user").ids)]}
        )
        company = self.company.with_user(user)
        self.assertTrue(company.sms_yoola_active)
        for field in ("sms_yoola_api_key", "sms_yoola_callback_secret"):
            with self.assertRaises(AccessError):
                company.read([field])

    def test_test_message_and_local_numbers(self):
        self.company.sms_yoola_test_number = "0701 555010"
        with patch(POST, return_value=response(200, SENT)) as post:
            action = self.company.action_sms_yoola_send_test()
        self.assertEqual(post.call_args.kwargs["json"]["phone"], "256701555010")
        self.assertIn("12345", action["params"]["message"])
        self.company.sms_yoola_test_number = False
        with self.assertRaises(UserError):
            self.company.action_sms_yoola_send_test()
        self.assertEqual(self.company._sms_yoola_e164("+254 712 345678"), "+254712345678")
        self.assertEqual(self.company._sms_yoola_e164("256772123456"), "+256772123456")

    def test_credit_and_low_credit_notice(self):
        with patch(POST, return_value=response(200, {"balance": "1,250"})) as post:
            self.company.action_sms_yoola_check_balance()
        self.assertEqual(post.call_args.args[0], "https://yoolasms.com/api/v1/balance")
        self.assertEqual(post.call_args.kwargs["json"], {"api_key": "key-123"})
        self.assertEqual(self.company.sms_yoola_balance, 1250)
        self.assertFalse(self.admin_notices("Top up SMS credit"))
        with patch(POST, return_value=response(200, {"data": {"credits": 40}})):
            self.env["res.company"]._cron_sms_yoola_balance()
        self.assertEqual(self.company.sms_yoola_balance, 40)
        self.assertEqual(len(self.admin_notices("Top up SMS credit")), 1)
        self.send_sms(result=response(200, dict(SENT, balance=39)))
        self.assertEqual(len(self.admin_notices("Top up SMS credit")), 1, "one notice until topped up")
        self.company._sms_yoola_set_balance(5000)
        self.company._sms_yoola_set_balance(10)
        self.assertEqual(len(self.admin_notices("Top up SMS credit")), 2)
        with patch(POST, return_value=response(200, {"status": "success"})), self.assertRaises(UserError):
            self.company.action_sms_yoola_check_balance()


@tagged("post_install", "-at_install")
class TestYoolaDelivery(YoolaCase):
    def callback(self, payload, event="sms_delivery", secret=SECRET, company=None):
        raw = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json", "X-YoolaSMS-Event": event, "User-Agent": "YoolaSMS-Webhook/1.0"}
        if secret:
            headers["X-YoolaSMS-Signature"] = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.url_open(f"/sms_yoola/callback/{(company or self.company).id}", data=raw, headers=headers)

    def test_delivered_and_not_delivered(self):
        _post, _message, notification = self.send_sms()
        self.company._sms_yoola_on_delivery(
            12345, "0772123456", "delivered", delivered_at="2027-01-15 10:00:05", network="64110"
        )
        tracker = notification.sms_tracker_ids
        self.assertEqual(notification.notification_status, "sent")
        self.assertEqual(tracker.sms_yoola_state, "delivered")
        self.assertEqual(tracker.sms_yoola_delivered_on, datetime(2027, 1, 15, 7, 0, 5))
        self.assertEqual(tracker.sms_yoola_network, "64110")
        _post, _message, other = self.send_sms(result=response(200, dict(SENT, message_id=999)))
        self.company._sms_yoola_on_delivery("999", "+256772123456", "rejected", reason="Barred number")
        self.assertEqual(other.notification_status, "exception")
        self.assertEqual(other.failure_type, "sms_rejected")
        self.assertEqual(other.failure_reason, "Barred number")
        self.assertFalse(self.company._sms_yoola_on_delivery("999", False, "queued"))
        self.assertFalse(self.company._sms_yoola_on_delivery("77777", False, "delivered"))

    def test_fetch_reports_cron(self):
        _post, _message, notification = self.send_sms()
        _post, _message, old = self.send_sms(result=response(200, dict(SENT, message_id=555)))
        self.env.cr.execute(
            "UPDATE sms_tracker SET create_date = %s WHERE id = %s",
            (fields.Datetime.now() - timedelta(days=5), old.sms_tracker_ids.id),
        )
        old.sms_tracker_ids.invalidate_recordset()
        report = {"status": "success", "data": [{"phone": "256772123456", "status": "Failed", "reason": "Absent"}]}
        with patch(POST, return_value=response(200, report)) as post:
            self.env["res.company"]._cron_sms_yoola_reports()
        self.assertEqual(post.call_count, 1, "only the last 3 days")
        self.assertEqual(post.call_args.args[0], "https://yoolasms.com/api/v1/delivery_report")
        self.assertEqual(post.call_args.kwargs["json"]["message_id"], "12345")
        self.assertEqual(notification.failure_type, "sms_not_delivered")
        self.assertEqual(notification.failure_reason, "Absent")
        self.company.sms_yoola_poll_reports = False
        with patch(POST) as post:
            self.env["res.company"]._cron_sms_yoola_reports()
        post.assert_not_called()

    def test_signed_callback(self):
        _post, _message, notification = self.send_sms(result=response(200, dict(SENT, message_id=48213)))
        payload = {
            "event": "sms_delivery",
            "message_id": 48213,
            "yoola_ref": "YOOLA-8F2K1M",
            "phone": "0772123456",
            "status": "delivered",
            "reason": None,
            "network_code": "64110",
            "delivered_at": "2027-01-15T10:00:05+03:00",
            "timestamp": "2027-01-15T10:00:06+03:00",
        }
        self.assertEqual(self.callback(payload).status_code, 200)
        notification.invalidate_recordset()
        self.assertEqual(notification.notification_status, "sent")
        self.assertTrue(self.company.sms_yoola_last_callback)
        self.assertEqual(self.callback(payload).status_code, 200, "Yoola's retries are harmless")

    def test_callback_refused(self):
        _post, _message, notification = self.send_sms(result=response(200, dict(SENT, message_id=48214)))
        payload = {"message_id": 48214, "phone": "256772123456", "status": "failed"}
        self.assertEqual(self.callback(payload, secret="wrong").status_code, 401)
        self.assertEqual(self.callback(payload, secret=None).status_code, 401)
        notification.invalidate_recordset()
        self.assertEqual(notification.notification_status, "pending")
        self.company.sms_yoola_api_key = False
        self.assertEqual(self.callback(payload).status_code, 404)

    def test_replies_stop_and_start(self):
        payload = {
            "from": "256772123456",
            "to": "8008",
            "message": "When do exams start?",
            "network": "MTN",
            "inbox_id": 7,
            "received_at": "2027-01-15 10:00:00",
        }
        self.assertEqual(self.callback(payload, event="inbound_sms").status_code, 200)
        self.partner.invalidate_recordset()
        self.assertIn("When do exams start?", self.partner.message_ids[:1].body)
        Blacklist = self.env["phone.blacklist"].sudo()
        self.callback(dict(payload, message=" stop "), event="inbound_sms")
        self.assertTrue(Blacklist.search([("number", "=", "+256772123456")]))
        self.callback(dict(payload, message="START"), event="inbound_sms")
        self.assertFalse(Blacklist.search([("number", "=", "+256772123456")]))
        self.callback(dict(payload, **{"from": "256709999999", "message": "Who is this?"}), event="inbound_sms")
        self.assertIn("Who is this?", str(self.admin_notices("SMS reply from an unknown number").body))
