"""Pilao as the program sees it (``apps/api/app/routers/dce_desk.py``), in memory."""

import json
import re
import uuid
from typing import Any

import httpx

KEY = "pilao_dce_good"
PART = 10


class FakePilao:
    def __init__(self) -> None:
        self.notices: list[dict[str, Any]] = []
        self.uploads: dict[str, dict[str, Any]] = {}
        self.files: dict[str, dict[str, bytes]] = {}
        self.refused: dict[str, list[dict[str, str]]] = {}
        self.finished: list[str] = []
        self.skipped: list[str] = []
        self.refuse: str | None = None  # a file name the antivirus refuses
        self.checks = 0  # how many times the DCE still answers « being checked »
        self.cuts = 0  # how many of the next requests are lost
        self.broken: str | None = None  # a notice whose « DCE complet » fails, always
        self.parts = 0
        self.asked: list[str] = []

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.answer))

    def _refusal(self, status: int, code: str, message: str) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": code, "message": message}})

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api")
        self.asked.append(f"{request.method} {path}")
        if self.cuts:
            self.cuts -= 1
            raise httpx.ConnectError("cut")
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return self._refusal(401, "desk_key_refused", "Clé refusée.")
        if path == "/dce-desk":
            left = [n for n in self.notices if n["id"] not in {*self.finished, *self.skipped}]
            trades = [
                {"trade": "cleaning", "label": "Nettoyage"},
                {"trade": "works", "label": "BTP"},
            ]
            asked = request.url.params.get("trade", "cleaning")
            here = left if asked == "cleaning" else []
            return httpx.Response(200, json={"trade": asked, "trades": trades, "notices": here})
        if m := re.fullmatch(r"/dce-desk/uploads/([^/]+)/parts/(\d+)", path):
            up = self.uploads[m[1]]
            up["parts"][int(m[2])] = request.content
            self.parts += 1
            return httpx.Response(204)
        if m := re.fullmatch(r"/dce-desk/uploads/([^/]+)/complete", path):
            up = self.uploads[m[1]]
            data = b"".join(up["parts"][n] for n in sorted(up["parts"]))
            if len(data) != up["size"]:
                return self._refusal(409, "missing_parts", "Envoi incomplet.")
            if up["name"] == self.refuse:
                reason = {"id": m[1], "name": up["name"], "reason": "Fichier refusé : virus."}
                self.refused.setdefault(up["notice"], []).append(reason)
            else:
                self.files.setdefault(up["notice"], {})[up["name"]] = data
            return httpx.Response(202)
        if m := re.fullmatch(r"/dce-desk/([^/]+)/uploads", path):
            [file] = json.loads(request.content)["files"]
            same = {"notice": m[1], "name": file["name"], "size": file["size"]}
            key = next((k for k, up in self.uploads.items() if up.items() >= same.items()), "")
            if not key:
                key = str(uuid.uuid4())
                self.uploads[key] = {**same, "parts": {}}
            there = sorted(self.uploads[key]["parts"])
            return httpx.Response(201, json={"id": key, "part_bytes": PART, "received": there})
        if m := re.fullmatch(r"/dce-desk/([^/]+)/finish", path):
            if m[1] == self.broken:
                return httpx.Response(500, text="Internal Server Error")
            if not self.files.get(m[1]):
                return self._refusal(409, "no_file", "Déposez d'abord les fichiers du DCE.")
            self.finished.append(m[1])
            return httpx.Response(204)
        if m := re.fullmatch(r"/dce-desk/([^/]+)/skip", path):
            self.skipped.append(m[1])
            return httpx.Response(204)
        if m := re.fullmatch(r"/dce-desk/([^/]+)", path):
            waiting, self.checks = self.checks, max(0, self.checks - 1)
            status = "done" if m[1] in self.finished else "draft"
            body = {
                "status": status if self.files.get(m[1]) else "none",
                "checking": 1 if waiting else 0,
                "files": sorted(self.files.get(m[1], {})),
                "refused": self.refused.get(m[1], []),
            }
            return httpx.Response(200, json=body)
        return httpx.Response(404)


def a_notice(n: int = 1, **fields: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.UUID(int=n)),
        "title": f"Nettoyage {n}",
        "buyer_name": f"Ville {n}",
        "reference": None,
        "deadline_at": "2027-01-22T11:00:00Z",
        "platform": "aws",
        "site": "AWS (marches-publics.info)",
        "home_only": False,
        "page_url": f"https://www.marches-publics.info/mpiaws/index.cfm?IDM={n}",
        "notice_url": f"https://www.boamp.fr/avis/{n}",
        "guide": ["1. Cliquez sur « retirer le DCE en mode anonyme »."],
        "rank": "proposed",
        **fields,
    }
