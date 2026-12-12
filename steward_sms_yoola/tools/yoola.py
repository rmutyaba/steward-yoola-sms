# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
"""A small client for the Yoola SMS API (https://yoolasms.com/api-integration). No Odoo imports.

All calls are JSON POSTs to ``https://yoolasms.com/api/v1/<endpoint>`` with ``api_key`` in the body.

* ``send``: ``message``, ``phone`` (comma-separated international numbers without +), optional ``sender``
  and ``sandbox``. Success: ``{"status": "success", "message_id": 12345, "recipients": 500,
  "successful": 500, "failed": 0, "credits_used": 500, "balance": 4350}``.
* ``balance`` and ``delivery_report`` (``message_id``): Yoola publishes no response sample, so the readers
  below accept the usual shapes.
* Callbacks (delivery reports, replies) are signed: HMAC-SHA256 of the raw body with the callback secret
  from the Yoola dashboard, lowercase hex, in the ``X-YoolaSMS-Signature`` header.
"""

import hashlib
import hmac
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import requests

API_URL = "https://yoolasms.com/api/v1/"
TIMEOUT = 20
SENDER_RE = re.compile(r"^[A-Za-z0-9]{1,11}$")
YOOLA_TZ = ZoneInfo("Africa/Kampala")

# Yoola delivery status (and the usual SMSC spellings) -> delivered / failed / rejected
DELIVERY_STATUS = {
    "delivered": "delivered",
    "delivrd": "delivered",
    "success": "delivered",
    "successful": "delivered",
    "failed": "failed",
    "undelivered": "failed",
    "undeliv": "failed",
    "expired": "failed",
    "rejected": "rejected",
    "rejectd": "rejected",
}
STOP_WORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}
START_WORDS = {"START", "UNSTOP", "SUBSCRIBE"}


class YoolaError(Exception):
    """Yoola refused the request. ``kind`` is one of: auth, credit, number, server."""

    def __init__(self, message, kind="server", body=None):
        super().__init__(message)
        self.kind = kind
        self.body = body or {}


def number_digits(number):
    """Yoola wants international digits without the plus: 256772123456."""
    return re.sub(r"\D", "", number or "")


def valid_sender(sender):
    return bool(SENDER_RE.match(sender or ""))


def delivery_status(status):
    return DELIVERY_STATUS.get(str(status or "").strip().lower())


def keyword(text):
    """STOP / START replies, whatever the spacing and case; None otherwise."""
    word = re.sub(r"\s+", "", str(text or "")).upper()
    if word in STOP_WORDS:
        return "stop"
    if word in START_WORDS:
        return "start"
    return None


def parse_time(value):
    """A Yoola time (ISO 8601, with or without offset; no offset = Kampala time) as naive UTC, or None."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=YOOLA_TZ)
    return moment.astimezone(UTC).replace(tzinfo=None)


def signature_ok(secret, raw_body, signature):
    if not (secret and signature):
        return False
    expected = hmac.new(secret.encode(), raw_body or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def read_balance(body):
    """The credit balance in a Yoola answer, or None."""
    for key in ("balance", "credits", "credit", "sms_balance"):
        for source in (body, body.get("data") if isinstance(body.get("data"), dict) else {}):
            value = source.get(key)
            if value is None:
                continue
            try:
                return float(str(value).replace(",", ""))
            except ValueError:
                continue
    return None


def report_entries(body):
    """Delivery report entries in a ``delivery_report`` answer, whatever its shape."""
    data = body
    for key in ("data", "reports", "report", "recipients", "results"):
        if isinstance(body.get(key), list | dict):
            data = body[key]
            break
    entries = data if isinstance(data, list) else [data]
    return [e for e in entries if isinstance(e, dict) and (e.get("status") or e.get("delivery_status"))]


def _error_kind(status_code, message):
    text = str(message or "").lower()
    if status_code in (401, 403) or "api key" in text or "api_key" in text or "unauthor" in text:
        return "auth"
    if "credit" in text or "balance" in text or "insufficient" in text:
        return "credit"
    if "number" in text or "phone" in text:
        return "number"
    return "server"


class YoolaClient:
    def __init__(self, api_key, timeout=TIMEOUT, session=None):
        self.api_key = api_key
        self.timeout = timeout
        self.session = session or requests

    def call(self, endpoint, payload=None):
        """POST to Yoola; returns the JSON body. Raises YoolaError or requests.RequestException."""
        if not self.api_key:
            raise YoolaError("The Yoola API key is not set.", kind="auth")
        response = self.session.post(
            API_URL + endpoint,
            json={"api_key": self.api_key, **(payload or {})},
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=self.timeout,
        )
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {"data": body}
        status = str(body.get("status") or "").lower()
        if response.status_code >= 400 or status == "error" or body.get("error"):
            message = body.get("message") or body.get("error") or body.get("errors") or response.text[:300]
            if response.status_code >= 400:
                message = f"HTTP {response.status_code}: {message}"
            raise YoolaError(str(message), kind=_error_kind(response.status_code, message), body=body)
        return body

    def send(self, numbers, message, sender=None, sandbox=False):
        """Send ``message`` to one or more numbers. Returns ``(message_id or None, body)``."""
        if isinstance(numbers, str):
            numbers = [numbers]
        payload = {"message": message, "phone": ",".join(number_digits(n) for n in numbers if n)}
        if sender:
            payload["sender"] = sender
        if sandbox:
            payload["sandbox"] = True
        body = self.call("send", payload)
        if body.get("successful") == 0 and body.get("failed"):
            text = body.get("message") or "Yoola could not send the SMS."
            raise YoolaError(text, kind=_error_kind(200, text), body=body)
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        message_id = body.get("message_id") or data.get("message_id")
        return (str(message_id) if message_id else None), body

    def balance(self):
        body = self.call("balance")
        value = read_balance(body)
        if value is None:
            raise YoolaError(f"Could not read the credit from Yoola's answer: {str(body)[:200]}", body=body)
        return value

    def delivery_report(self, message_id):
        return report_entries(self.call("delivery_report", {"message_id": str(message_id)}))
