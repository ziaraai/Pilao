"""Two sites with a captcha, shaped like the real pages seen on 2026-12-28 up to the code. What
comes after the code on the real ones is not known: several shapes are played here."""

import io
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

CODE = "HWSYSI"
PDF = b"%PDF-1.4 fake\n"


def dce_zip() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("RC.pdf", PDF)
        z.writestr("CCTP.pdf", PDF + b"cctp")
    return out.getvalue()


PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001080600000 01f15c4890000000d49444154789c63f8"
    "cfc0f01f0005000 1ff89993d1d0000000049454e44ae426082".replace(" ", "")
)

AWS_FIRST = """<h1>Consultation</h1><a href="/doc/depots.pdf">Documentation sur les dépôts</a>
<form method="post" action="/mpiaws/index.cfm?fuseaction=dematEnt.connect&IDM={n}">
<input type="text" name="login"><input type="password" name="pass">
<img src="/captcha/Captcha_1.png" alt="Image Captcha" width="120" height="40">
<input type="text" name="captchaVal"><input type="submit" value="S'IDENTIFIER"></form>
<p>Conformément à l'arrêté du 14/12/2009, vous avez la possibilité de
<a href="/mpiaws/index.cfm?fuseaction=dce.avertissement&IDM={n}">
retirer le DCE en mode anonyme</a>.</p>"""

AWS_CODE = """<h1>RETRAIT DE DOSSIER DE CONSULTATION DES ENTREPRISES</h1>{wrong}
<form name="CFForm_1" method="post" action="/mpiaws/index.cfm?fuseaction=dce.cnxAnonyme&IDM={n}">
<img src="/captcha/Captcha_2.png" alt="Image Captcha" width="120" height="40">
<input type="text" name="captchaVal" id="texteCaptcha"><a href="javascript:void(0)">Rafraîchir</a>
<input type="submit" name="anonyme" value="RETRAIT ANONYME">
<input type="submit" name="identifie" value="RETRAIT IDENTIFIE"></form>"""

F = "/mpiaws/index.cfm?fuseaction=dce.fichier&id="
AVIS = "/mpiaws/index.cfm?fuseaction=dce.avertissement"
AFTER = {
    # three files, one under a wrong name, and links that must stay untouched
    1: f"""<table><tr><td><a href="{F}rc">RC.pdf</a></td></tr>
<tr><td>CCTP lot 1</td><td><a href="{F}noname">Télécharger</a></td></tr>
<tr><td><a href="{F}zip" target="_blank">Pièces communes.zip</a></td></tr></table>
<a href="/trap">Déposer un pli</a> <a href="/trap">Poser une question</a>
<a href="/doc/depots.pdf">Documentation sur les dépôts</a>""",
    # one ZIP with everything beside each file
    2: f"""<a href="{F}zip">Tout télécharger (ZIP)</a><a href="{F}rc">RC.pdf</a>""",
    # one of the two does not come: the site answers with a page
    3: f"""<a href="{F}rc">RC.pdf</a> <a href="{F}expired">CCTP.pdf</a>""",
    # nothing our rules know
    4: f"""<p>Vos documents</p><a href="{F}rc">cliquez ici</a>""",
    # one more page before the files
    5: """<a href="/mpiaws/index.cfm?fuseaction=dce.liste">Télécharger le DCE</a>""",
    # a contract in lots: the person chooses them first
    7: """<form action="/mpiaws/index.cfm"><input type="hidden" name="fuseaction" value="dce.liste">
<label><input type="checkbox" name="lot" value="1">Lot 1</label>
<label><input type="checkbox" name="lot" value="2">Lot 2</label>
<input type="submit" value="Valider"></form>""",
    # one does not come, and there are more files on the next page
    8: f"""<a href="{F}rc">RC.pdf</a> <a href="{F}expired">CCTP.pdf</a>
<a href="/mpiaws/index.cfm?fuseaction=dce.liste">Page suivante</a>""",
    # what a page of the site may list of other contracts
    9: f"""<a href="{AVIS}&IDM=77">DCE</a> <a href="{F}rc&IDM=77">Télécharger</a>""",
    # every file comes, and there is no CCTP among them
    11: f"""<a href="{F}rc">RC.pdf</a> <a href="{F}annexe">Annexe 1.pdf</a>""",
    # a ZIP cut on its way
    12: f"""<a href="{F}cut">Tout télécharger (ZIP)</a>""",
    # a file that takes its time, then another
    13: f"""<a href="{F}slow">RC.pdf</a> <a href="{F}noname">CCTP.pdf</a>""",
    # the ZIP of everything does not hold everything the page lists
    14: f"""<a href="{F}zip">Tout télécharger (ZIP)</a><a href="{F}rc">RC.pdf</a>
<a href="{F}annexe">Annexe 1.pdf</a>""",
    # a file that is written on the page, and that nothing opens
    15: f"""<a href="{F}zip">DCE.zip</a><p>BPU lot 3.xlsx</p><p>Formats : .pdf, .zip</p>""",
    # the same button for each file, its script is not written on it
    16: f"""<ul><li>RC.pdf <button data-f="rc">Télécharger</button></li>
<li>CCTP.pdf <button data-f="noname">Télécharger</button></li></ul><script>
for (const b of document.querySelectorAll("button"))
  b.addEventListener("click", () => {{ location.href = "{F}" + b.dataset.f; }});</script>""",
    # boxes to tick, for the files themselves
    17: """<form action="/mpiaws/index.cfm">
<input type="hidden" name="fuseaction" value="dce.fichier">
<label><input type="checkbox" name="id" value="zip">Lot 1 : DCE.zip</label>
<label><input type="checkbox" name="ok" value="1">J'accepte de recevoir la lettre du site</label>
<input type="submit" value="Télécharger la sélection"></form>""",
    # an empty file in place of the DCE
    10: "",
    # the ZIP of everything fails, the files are there
    6: f"""<a href="{F}expired">Tout télécharger (ZIP)</a><a href="{F}rc">RC.pdf</a>
<a href="{F}noname">CCTP.pdf</a>""",
}

EMP = """<ul><li><a href="#tabs-1" onclick="tab(1)">AVIS</a></li>
<li><a href="#tabs-3" onclick="tab(3)">DOSSIER</a></li></ul>
<div id="tabs-1" role="tabpanel">L'avis</div>
<div id="tabs-3" role="tabpanel" style="display:none">
<a href="https://private.example/dce.html">Je me connecte</a>
<a href="" class="dce-anonymous" onclick="event.preventDefault();
document.querySelector('.captcha-container').style.display='block'">
retirer le DCE en mode anonyme</a>
<div class="captcha-container" style="display:none"><form method="post" action="/dce/captcha">
<input type="hidden" name="dce" value="1"><div class="g-recaptcha" style="width:300px;height:70px">
<input type="submit" id="human" value="Je ne suis pas un robot"></div></form></div></div>
<script>function tab(n){{event.preventDefault();for(const i of [1,3])
document.getElementById('tabs-'+i).style.display = i==n ? 'block' : 'none'}}</script>"""

OTHER = """<h1>Une plateforme</h1><a href="/download/rc.pdf">Règlement de consultation</a>
<a href="/download/cctp.pdf">CCTP</a> <a href="/trap">S'inscrire</a>"""


class Handler(BaseHTTPRequestHandler):
    server: "Site"

    def log_message(self, *args: Any) -> None:
        pass

    def _page(self, body: str, status: int = 200, strict: bool = True) -> None:
        """``strict``: no inline style, as on some sites."""
        csp = "default-src 'self' 'unsafe-inline'" + ("; style-src 'self'" if strict else "")
        data = f"<!doctype html><meta charset=utf-8><title>x</title>{body}".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        self.wfile.write(data)

    def _file(self, name: str, data: bytes, kind: str = "application/octet-stream") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self.server.asked.append(self.path)
        self.server.when.append((time.monotonic(), self.path))
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        n, action = query.get("IDM", "1"), query.get("fuseaction", "")
        if parts.path == "/robots.txt":
            if self.server.robots is None:
                return self._page("no", 404)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.server.robots.encode())
        elif parts.path == "/entreprises-comptebloque.htm":
            self._page("<h1>PAGE D'OPPOSITION AWS</h1>")
        elif self.server.closed == 302 and parts.path.startswith("/mpiaws/"):
            self.send_response(302)
            self.send_header("Location", "/entreprises-comptebloque.htm")
            self.end_headers()
        elif self.server.closed and parts.path.startswith("/mpiaws/"):
            self._page("Trop de demandes", self.server.closed)
        elif parts.path.startswith("/captcha/"):
            self._file("c.png", PNG, "image/png")
        elif action == "dematEnt.login":
            self._page(AWS_FIRST.format(n=n))
        elif action == "dce.avertissement":
            self._page(AWS_CODE.format(n=n, wrong=""))
        elif action == "dce.liste":
            self._page(AFTER[1])
        elif action == "dce.fichier":
            what = query["id"]
            if what == "rc":
                self._file("RC.pdf", PDF)
            elif what == "noname":
                self._file("unknown", PDF + b"cctp")
            elif what == "annexe":
                self._file("Annexe 1.pdf", PDF + b"annexe")
            elif what == "cut":
                self._file("DCE.zip", dce_zip()[:-40])
            elif what == "slow":  # it begins to come, and is not all there yet
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="RC.pdf"')
                self.send_header("Content-Length", str(len(PDF) + 5000))
                self.end_headers()
                self.wfile.write(PDF + b" " * 3000)
                self.wfile.flush()
                self.server.ready.wait(10)
                self.wfile.write(b" " * 2000)
            elif what == "zip":
                self._file("DCE.zip", dce_zip())
            else:
                self._page("<h1>Session expirée</h1>")
        elif parts.path == "/home":  # the site's search, with a file that is not ours
            self._page(f"""<a href="{F}rc&IDM=77">Télécharger</a>
<a href="/mpiaws/index.cfm?fuseaction=dematEnt.login&type=DCE&IDM=1">Nettoyage</a>""")
        elif parts.path == "/emp":
            self._page(EMP, strict=False)
        elif parts.path == "/other":
            self._page(OTHER)
        elif parts.path == "/framed":
            self._page("""<h1>Conditions</h1><iframe src="/download/cgu.pdf"></iframe>""")
        elif parts.path.startswith("/download/"):  # a PDF the browser would open, not save
            self.server.ready.wait(10)
            self.send_response(200)
            word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            kind = word if parts.path.endswith("docx") else "application/pdf"
            self.send_header("Content-Type", kind)
            if parts.path.endswith("inline.pdf"):
                name = "R%C3%A8glement%20du%20lot%2015.pdf"
                self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{name}")
            self.end_headers()
            self.wfile.write(PDF + parts.path.encode())
        else:
            self._page("?", 404)

    def do_POST(self) -> None:
        self.server.asked.append(f"POST {self.path}")
        length = int(self.headers.get("Content-Length", 0))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
        self.server.forms.append(form)
        parts = urlsplit(self.path)
        n = parse_qs(parts.query).get("IDM", ["1"])[0]
        if parts.path == "/dce/captcha":
            self._file("DCE_1.zip", dce_zip())
        elif form.get("captchaVal", "").upper() == CODE and n == "10":
            self._file("DCE.zip", b"")
        elif form.get("captchaVal", "").upper() == CODE:
            self._page(AFTER[int(n)])
        else:
            self._page(AWS_CODE.format(n=n, wrong="<p>Code incorrect</p>"))


class Site(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.asked: list[str] = []
        self.when: list[tuple[float, str]] = []
        self.closed = 0  # 302: sent to the page of AWS that says no; 429: too many requests
        self.forms: list[dict[str, str]] = []
        self.robots: str | None = None
        self.ready = threading.Event()  # cleared: a file takes its time
        self.ready.set()
        self.url = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def aws(self, n: int = 1) -> str:
        return f"{self.url}/mpiaws/index.cfm?fuseaction=dematEnt.login&type=DCE&IDM={n}"
