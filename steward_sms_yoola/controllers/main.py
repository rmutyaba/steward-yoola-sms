# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
"""Signed callbacks from Yoola SMS: delivery reports and replies.

Set the company's Callback URL (https://<your domain>/sms_yoola/callback/<company id>) on the Yoola dashboard
under My API Key. Any 2xx answer stops Yoola's retries, so unknown events and unknown messages get 200; only a
bad signature gets 401.
"""

import json
import logging

from odoo import http
from odoo.http import request

from ..tools import yoola

_logger = logging.getLogger(__name__)


class YoolaCallback(http.Controller):
    @http.route(
        "/sms_yoola/callback/<int:company_id>",
        type="http",
        auth="public",
        methods=["POST"],
        csrf=False,
        save_session=False,
    )
    def sms_yoola_callback(self, company_id, **_kwargs):
        raw = request.httprequest.get_data()
        company = request.env["res.company"].sudo().browse(company_id).exists()
        if not company or not company.sms_yoola_api_key:
            return request.make_response("unknown account", status=404)
        signature = request.httprequest.headers.get("X-YoolaSMS-Signature", "")
        if not yoola.signature_ok(company.sms_yoola_callback_secret, raw, signature):
            _logger.warning("Yoola callback for company %s: bad or missing signature", company_id)
            return request.make_response("bad signature", status=401)
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return request.make_response("bad body", status=400)
        event = request.httprequest.headers.get("X-YoolaSMS-Event") or data.get("event")
        company.with_company(company)._sms_yoola_callback(event, data)
        return request.make_response("ok", headers=[("Content-Type", "text/plain")])
