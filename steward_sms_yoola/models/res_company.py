# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
import logging
import re
from datetime import timedelta

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..tools import yoola
from ..tools.sms_api import SmsApiYoola

_logger = logging.getLogger(__name__)

REPORT_WINDOW_DAYS = 3


class ResCompany(models.Model):
    _inherit = "res.company"

    sms_yoola_active = fields.Boolean(
        string="Send SMS Through Yoola",
        help="Every SMS this company sends (from any app) goes through Yoola SMS instead of the default service.",
    )
    sms_yoola_api_key = fields.Char(string="Yoola API Key", groups="base.group_system")
    sms_yoola_sender = fields.Char(
        string="Sender ID",
        help="Sender name approved by Yoola: letters and digits only, at most 11. Leave empty for Yoola's default.",
    )
    sms_yoola_sandbox = fields.Boolean(
        string="Yoola Sandbox",
        default=True,
        help="Yoola checks each request but sends nothing and charges nothing. Turn it off to go live.",
    )
    sms_yoola_callback_secret = fields.Char(
        string="Callback Secret",
        groups="base.group_system",
        help="Shown on the My API Key page of the Yoola dashboard. Used to check that delivery reports and "
        "replies really come from Yoola.",
    )
    sms_yoola_callback_url = fields.Char(string="Callback URL", compute="_compute_sms_yoola_callback_url")
    sms_yoola_last_callback = fields.Datetime(
        string="Last Callback",
        readonly=True,
        help="When Yoola last reached this server. Empty means callbacks are not set up or cannot get through.",
    )
    sms_yoola_poll_reports = fields.Boolean(
        string="Fetch Delivery Reports",
        default=True,
        help="Every hour, ask Yoola for the delivery report of SMS that have none yet. Keep it on until the callback "
        "URL is set on the Yoola dashboard and reachable from the internet.",
    )
    sms_yoola_balance = fields.Float(string="SMS Credit", digits=(16, 0), readonly=True)
    sms_yoola_balance_date = fields.Datetime(string="Credit Checked On", readonly=True)
    sms_yoola_low_balance = fields.Integer(
        string="Warn Below",
        default=500,
        help="When the credit falls below this, the administrators get a notice to top up. 0 = never.",
    )
    sms_yoola_low_warned = fields.Boolean(readonly=True)
    sms_yoola_test_number = fields.Char(string="Test Number")

    @api.depends("sms_yoola_active")
    def _compute_sms_yoola_callback_url(self):
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        for company in self:
            company.sms_yoola_callback_url = f"{base}/sms_yoola/callback/{company.id}" if company.id else False

    @api.constrains("sms_yoola_sender")
    def _check_sms_yoola_sender(self):
        for company in self:
            if company.sms_yoola_sender and not yoola.valid_sender(company.sms_yoola_sender):
                raise ValidationError(
                    self.env._("The sender ID can only have letters and digits, at most 11 (for example RBMLTD).")
                )

    def _get_sms_api_class(self):
        self.ensure_one()
        if self.sms_yoola_active:
            return SmsApiYoola
        return super()._get_sms_api_class()

    # ------------------------------------------------------------------ client and credit

    def _sms_yoola_client(self):
        self.ensure_one()
        return yoola.YoolaClient(self.sudo().sms_yoola_api_key)

    def _sms_yoola_admins(self):
        self.ensure_one()
        group = self.env.ref("base.group_system").sudo()
        return group.all_user_ids.filtered(
            lambda u: u.active and not u._is_superuser() and self in u.company_ids and not u.share
        )

    def _sms_yoola_tell_admins(self, subject, body):
        """A notice in the administrators' inbox (and by email if they chose so)."""
        self.ensure_one()
        partners = self._sms_yoola_admins().partner_id
        if partners:
            self.env["mail.thread"].sudo().message_notify(
                partner_ids=partners.ids, subject=subject, body=body, subtype_xmlid="mail.mt_comment"
            )
        return partners

    def _sms_yoola_set_balance(self, value):
        try:
            balance = float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            return
        for company in self.sudo():
            company.write({"sms_yoola_balance": balance, "sms_yoola_balance_date": fields.Datetime.now()})
            low = company.sms_yoola_low_balance and balance < company.sms_yoola_low_balance
            if not low:
                company.sms_yoola_low_warned = False
            elif not company.sms_yoola_low_warned:
                company.sms_yoola_low_warned = True
                company._sms_yoola_tell_admins(
                    self.env._("Top up SMS credit"),
                    self.env._(
                        "%(company)s has %(balance)s Yoola SMS credits left (warning level %(level)s). Top up on the "
                        "Yoola dashboard so that messages keep going out.",
                        company=company.name,
                        balance=int(balance),
                        level=company.sms_yoola_low_balance,
                    ),
                )

    def action_sms_yoola_check_balance(self):
        self.ensure_one()
        try:
            balance = self._sms_yoola_client().balance()
        except (yoola.YoolaError, requests.RequestException) as err:
            raise UserError(self.env._("Could not read the SMS credit from Yoola: %(err)s", err=err)) from err
        self._sms_yoola_set_balance(balance)
        return self._sms_yoola_notify(
            self.env._("%(company)s has %(balance)s SMS credits.", company=self.name, balance=int(balance))
        )

    def action_sms_yoola_send_test(self):
        self.ensure_one()
        if not self.sms_yoola_test_number:
            raise UserError(self.env._("Enter a test number first."))
        number = self._sms_yoola_e164(self.sms_yoola_test_number)
        try:
            message_id, body = self._sms_yoola_client().send(
                number,
                self.env._("Test message from %(company)s.", company=self.name),
                sender=self.sms_yoola_sender or None,
                sandbox=self.sms_yoola_sandbox,
            )
        except (yoola.YoolaError, requests.RequestException) as err:
            raise UserError(self.env._("The test message failed: %(err)s", err=err)) from err
        if "balance" in body:
            self._sms_yoola_set_balance(body["balance"])
        text = self.env._("Test message sent to %(num)s.", num=number)
        if message_id:
            text += " " + self.env._("Yoola reference: %(ref)s.", ref=message_id)
        if self.sms_yoola_sandbox:
            text += " " + self.env._("Sandbox is on, so nothing was really sent.")
        return self._sms_yoola_notify(text)

    def _sms_yoola_notify(self, message):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"type": "success", "message": message, "next": {"type": "ir.actions.act_window_close"}},
        }

    def _sms_yoola_e164(self, number):
        """A number in international form (+256772123456); local numbers take the company's country code."""
        from odoo.addons.phone_validation.tools import phone_validation

        if not number:
            return False
        country = self.country_id or self.env.ref("base.ug")
        formatted = phone_validation.phone_format(
            number, country.code, country.phone_code, force_format="E164", raise_exception=False
        )
        if formatted and re.fullmatch(r"\+\d{7,15}", formatted):
            return formatted
        digits = yoola.number_digits(number)
        if str(number).strip().startswith(("+", "00")):
            return "+" + digits.removeprefix("00") if digits else False
        code = str(country.phone_code or "")
        if digits.startswith("0"):
            digits = code + digits[1:]
        elif code and not digits.startswith(code):
            digits = code + digits
        return f"+{digits}" if digits else False

    @api.model
    def _cron_sms_yoola_balance(self):
        for company in self.sudo().search([("sms_yoola_api_key", "!=", False)]):
            try:
                company._sms_yoola_set_balance(company._sms_yoola_client().balance())
            except (yoola.YoolaError, requests.RequestException) as err:
                _logger.warning("Yoola SMS credit for %s: %s", company.name, err)
        return True

    # ------------------------------------------------------------------ delivery reports

    def _sms_yoola_on_delivery(self, message_id, number, status, reason=None, delivered_at=None, network=None):
        """One recipient's final delivery result, from a callback or a fetched report.

        Extension point: other modules (for example a messaging log) override it to record the result too.
        Returns the SMS trackers updated.
        """
        self.ensure_one()
        state = yoola.delivery_status(status)
        Tracker = self.env["sms.tracker"].sudo()
        if not state or not message_id:
            return Tracker
        trackers = Tracker.search(
            [("sms_yoola_message_id", "=", str(message_id)), ("sms_yoola_company_id", "=", self.id)]
        )
        if number and len(trackers) > 1:
            wanted = yoola.number_digits(self._sms_yoola_e164(str(number)))
            trackers = trackers.filtered(lambda t: yoola.number_digits(t.sms_yoola_number) == wanted)
        trackers = trackers.filtered(lambda t: t.sms_yoola_state != state)
        if trackers:
            trackers._sms_yoola_apply(state, reason=reason, when=yoola.parse_time(delivered_at), network=network)
        return trackers

    def _sms_yoola_fetch_reports(self, message_ids):
        """Ask Yoola for the delivery reports of ``message_ids``."""
        self.ensure_one()
        client = self._sms_yoola_client()
        for message_id in {m for m in message_ids if m}:
            try:
                entries = client.delivery_report(message_id)
            except (yoola.YoolaError, requests.RequestException) as err:
                _logger.info("Yoola delivery report %s: %s", message_id, err)
                continue
            for entry in entries:
                self._sms_yoola_on_delivery(
                    entry.get("message_id") or message_id,
                    entry.get("phone") or entry.get("mobile"),
                    entry.get("status") or entry.get("delivery_status"),
                    reason=entry.get("reason"),
                    delivered_at=entry.get("delivered_at") or entry.get("updated_at"),
                    network=entry.get("network_code") or entry.get("network"),
                )
        return True

    def _sms_yoola_pending_message_ids(self, since, limit):
        """Yoola message ids sent since ``since`` that have no delivery report yet. Extended by other modules."""
        self.ensure_one()
        trackers = (
            self.env["sms.tracker"]
            .sudo()
            .search(
                [
                    ("sms_yoola_company_id", "=", self.id),
                    ("sms_yoola_message_id", "!=", False),
                    ("sms_yoola_state", "=", False),
                    ("create_date", ">=", since),
                ],
                order="id",
                limit=limit,
            )
        )
        return set(trackers.mapped("sms_yoola_message_id"))

    @api.model
    def _cron_sms_yoola_reports(self, limit=200):
        since = fields.Datetime.now() - timedelta(days=REPORT_WINDOW_DAYS)
        for company in self.sudo().search(
            [
                ("sms_yoola_api_key", "!=", False),
                ("sms_yoola_poll_reports", "=", True),
                ("sms_yoola_sandbox", "=", False),
            ]
        ):
            pending = company._sms_yoola_pending_message_ids(since, limit)
            if pending:
                company._sms_yoola_fetch_reports(pending)
        return True

    # ------------------------------------------------------------------ callbacks and replies

    def _sms_yoola_callback(self, event, data):
        """Handle one signed callback from Yoola."""
        self.ensure_one()
        self.sudo().sms_yoola_last_callback = fields.Datetime.now()
        if event == "sms_delivery":
            self._sms_yoola_on_delivery(
                data.get("message_id"),
                data.get("phone"),
                data.get("status"),
                reason=data.get("reason"),
                delivered_at=data.get("delivered_at") or data.get("timestamp"),
                network=data.get("network_code"),
            )
        elif event == "inbound_sms":
            self._sms_yoola_on_inbound(data)
        else:
            _logger.info("Yoola SMS for %s: callback event %s", self.name, event)
        return True

    def _sms_yoola_find_partner(self, number):
        """The contact whose phone is ``number`` (international form)."""
        Partner = self.env["res.partner"].sudo()
        digits = yoola.number_digits(number)
        if len(digits) < 7:
            return Partner
        partners = Partner.search([("phone_sanitized", "=", number)], limit=20)
        if not partners:
            # Without the phonenumbers library, stored numbers are not normalised: compare them here.
            candidates = Partner.search([("phone", "ilike", digits[-3:])], limit=500)
            partners = candidates.filtered(lambda p: yoola.number_digits(self._sms_yoola_e164(p.phone)) == digits)
        return partners.filtered(lambda p: p.company_id in (self, self.env["res.company"]))[:1] or partners[:1]

    def _sms_yoola_on_inbound(self, data):
        """A reply to the company's Yoola number. Logged on the contact; STOP opts the number out of SMS
        (phone blacklist), START opts it back in. Extension point. Returns (partner, keyword)."""
        self.ensure_one()
        number = self._sms_yoola_e164(str(data.get("from") or ""))
        text = str(data.get("message") or "").strip()
        partner = self._sms_yoola_find_partner(number)
        word = yoola.keyword(text)
        Blacklist = self.env["phone.blacklist"].sudo()
        note = ""
        if number and word == "stop":
            Blacklist._add([number], message=self.env._("Replied %(text)s to an SMS.", text=text))
            note = self.env._("SMS turned off at their request.")
        elif number and word == "start":
            Blacklist._remove([number], message=self.env._("Replied %(text)s to an SMS.", text=text))
            note = self.env._("SMS turned back on at their request.")
        body = self.env._("SMS reply from %(num)s: %(text)s", num=number, text=text)
        if partner:
            partner.message_post(body=f"{body} {note}".strip(), subtype_xmlid="mail.mt_note")
        else:
            self._sms_yoola_tell_admins(self.env._("SMS reply from an unknown number"), f"{body} {note}".strip())
        return partner, word
