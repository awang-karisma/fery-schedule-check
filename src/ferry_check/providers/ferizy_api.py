"""Signed client for the Ferizy (ASDP) API gateway used by trip.ferizy.com.

Mirrors the web app's own request scheme:

1. ``POST /ferizy/auth/VG9rZW4=`` with the client id and ``clientId|timestamp`` AES-encrypted
   returns an access token and an AES-encrypted client secret.
2. Every call carries ``AIFSignature = HMAC-SHA512(secret,
   "METHOD:PATH:token:sha256(body):timestamp")`` plus the ``AIF*`` headers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ferry_check.config import WIB
from ferry_check.http import HttpError, check, new_session

API_BASE = "https://api-gateway.ferizy.com"
CLIENT_ID = "asdp@ticket-prod.com"
# Public key embedded in the trip.ferizy.com bundle (base64 of "ad1c498e921442cf").
AES_KEY = base64.b64decode("YWQxYzQ5OGU5MjE0NDJjZg==")
AUTH_PATH = "/ferizy/auth/VG9rZW4="

ORIGIN_PATH = "/ferizy/homepage/origin"
DESTINATION_PATH = "/ferizy/homepage/destination"
SERVICE_TYPE_PATH = "/ferizy/homepage/service-type"
CHECK_IN_PATH = "/ferizy/ticket/schedule/check_in"
SHIP_SCHEDULE_PATH = "/ferizy/ticket/ship/schedule"


def aes_encrypt(text: str, key: bytes = AES_KEY) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text.encode()) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return base64.b64encode(enc.update(data) + enc.finalize()).decode()


def aes_decrypt(text: str, key: bytes = AES_KEY) -> str:
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    raw = dec.update(base64.b64decode(text)) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return (unpadder.update(raw) + unpadder.finalize()).decode()


def timestamp(now: datetime | None = None) -> str:
    return (now or datetime.now(WIB)).astimezone(WIB).strftime("%Y-%m-%dT%H:%M:%S+07:00")


def sign(method: str, path: str, token: str, body: str, ts: str, secret: str) -> str:
    message = f"{method}:{path}:{token}:{hashlib.sha256(body.encode()).hexdigest()}:{ts}"
    return hmac.new(secret.encode(), message.encode(), hashlib.sha512).hexdigest()


log = logging.getLogger(__name__)

class FerizyApi:
    def __init__(self, session=None, timeout: float = 30.0, delay: float = 0.0):
        self.session = session or new_session(
            timeout,
            {"Origin": "https://trip.ferizy.com", "Referer": "https://trip.ferizy.com/"},
        )
        self.delay = delay
        self._token: str | None = None
        self._secret: str | None = None

    def authenticate(self) -> None:
        ts = timestamp()
        r = self.session.post(
            API_BASE + AUTH_PATH,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-ClientId": aes_encrypt(CLIENT_ID),
                "X-Signature": aes_encrypt(f"{CLIENT_ID}|{ts}"),
                "X-Timestamp": ts,
            },
            data=json.dumps({"grant_type": "client_credentials"}),
        )
        check(r, "Ferizy auth")
        data = (r.json() or {}).get("data") or {}
        if not data.get("accessToken"):
            raise HttpError(f"Ferizy auth: no token in response: {r.text[:200]}")
        self._token = data["accessToken"]
        self._secret = aes_decrypt(data["clientSecret"])

    def call(self, method: str, path: str, params: dict[str, str] | None = None, body: dict | None = None,
             accept_status: tuple[int, ...] = ()) -> dict:
        if not self._token:
            self.authenticate()
        payload = json.dumps(body) if body is not None else ""
        r = self._send(method, path, params, payload)
        if r.status_code == 401:
            # The site's public client shares one token that the server replaces from time
            # to time; the old one then answers "Token has expired" / "Invalid Token".
            log.info("Ferizy %s: token rejected (HTTP 401), signing in again", path)
            self.authenticate()
            r = self._send(method, path, params, payload)
        if r.status_code not in accept_status:
            check(r, f"Ferizy {path}")
        try:
            return r.json()
        except ValueError as exc:
            raise HttpError(f"Ferizy {path}: non-JSON response: {r.text[:200]}") from exc

    def _send(self, method: str, path: str, params: dict[str, str] | None, payload: str):
        ts = timestamp()
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._token}",
            "AIFSignature": sign(method, path, self._token, payload, ts, self._secret),
            "AIFMethod": method,
            "AIFClientId": CLIENT_ID,
            "AIFTimestamp": ts,
            "AIFUrlPath": path,
            **(params or {}),
        }
        if self.delay:
            time.sleep(self.delay)
        return self.session.request(method, API_BASE + path, headers=headers, data=payload or None)

    # Endpoints ---------------------------------------------------------

    def origins(self) -> list[dict]:
        return self.call("GET", ORIGIN_PATH)["originHarbour"]["data"]

    def destinations(self, origin_id: str) -> list[dict]:
        return self.call("GET", DESTINATION_PATH, {"AIFHarbourOriginId": str(origin_id)})["destinationHarbour"]["data"]

    def service_types(self, route_id: str) -> list[dict]:
        return self.call("GET", SERVICE_TYPE_PATH, {"AIFRouteId": str(route_id)})["jenisPenggunaJasa"]["data"]

    def check_in_slots(self, route_id: str) -> list[dict]:
        device_time = datetime.now(WIB).isoformat(timespec="seconds")
        res = self.call("GET", CHECK_IN_PATH, {"AIFRouteId": str(route_id), "AIFDeviceTime": device_time},
                        accept_status=(404,))
        if str(res.get("responseCode") or res.get("ResponseCode")) == "404":
            return []  # "Data not found": no schedule published for this route yet
        return (res.get("jadwalMasukPelabuhan") or {}).get("data") or []

    def ship_schedule(self, body: dict) -> dict:
        return self.call("POST", SHIP_SCHEDULE_PATH, body=body, accept_status=(400,))
