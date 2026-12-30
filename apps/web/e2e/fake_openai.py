"""Minimal OpenAI-compatible server: DCE analysis, chapters, conformity, notice scores."""
import json, re, sys, time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

DEADLINE = (datetime.now(UTC) + timedelta(days=30)).replace(microsecond=0).isoformat()
RC, CCTP = "DCE/RC.pdf", "DCE/CCTP.pdf"
ANSWER = {
    "key_info": {
        "buyer_name": {"value": "Ville de Lyon", "source": {"file": RC, "page": 1}},
        "title": {"value": "Nettoyage des bureaux de la mairie", "source": {"file": RC, "page": 1}},
        "submission_deadline": {"value": DEADLINE, "source": {"file": RC, "page": 1}},
        "estimated_amount_eur_ht": {"value": 120000, "source": {"file": RC, "page": 1}},
        # ADR-107: the company answers one of them, asked before any opinion
        "lots": [{"number": "1", "title": "Peinture", "source": {"file": RC, "page": 1}},
                 {"number": "2", "title": "Nettoyage des bureaux", "source": {"file": RC, "page": 1}}],
    },
    "site_visit": {"mandatory": False, "dates": [], "source": {"file": RC, "page": 1}},
    "award_criteria": [
        {"name": "Valeur technique", "weight_pct": 60, "source": {"file": RC, "page": 2}},
        {"name": "Prix", "weight_pct": 40, "source": {"file": RC, "page": 2}},
    ],
    "memoir_requirements": {"imposed_outline": ["1. Moyens", "2. Méthodologie"], "max_pages": 10, "source": {"file": RC, "page": 2}},
    "required_documents": [
        {"name": "Attestation de vigilance URSSAF", "phase": "candidature", "source": {"file": RC, "page": 2}},
        {"name": "Extrait Kbis", "phase": "candidature", "source": {"file": RC, "page": 2}},
        {"name": "Formulaires DC1 et DC2", "phase": "candidature", "source": {"file": RC, "page": 2}},
        {"name": "Acte d'engagement complété", "phase": "offre", "source": {"file": RC, "page": 2}},
        {"name": "Détail quantitatif estimatif", "phase": "offre", "source": {"file": RC, "page": 2}},
        {"name": "Mémoire technique", "phase": "offre", "source": {"file": RC, "page": 2}},
    ],
    "requirements": [
        {"ref": "CCTP-1", "text": "Nettoyage quotidien des bureaux avant 8h", "category": "schedule", "importance": "mandatory", "source": {"file": CCTP, "page": 1}},
        {"ref": "CCTP-2", "text": "Vitrerie intérieure une fois par trimestre", "category": "frequency", "importance": "mandatory", "source": {"file": CCTP, "page": 2}},
        {"ref": "CCTP-3", "text": "Produits écolabellisés", "category": "product", "importance": "expected", "source": {"file": CCTP, "page": 2}},
    ],
    "watch_points": [{"text": "Pénalités de retard prévues au CCAP", "severity": "warning", "source": {"file": RC, "page": 1}}],
}


def analysis(prompt):
    """The sheet, and one answer per comment of the company (ADR-074): the staff clause is not
    in this DCE, the rest is applied."""
    def said(ref, text):
        if "reprise du personnel" in text:
            return {"ref": ref, "status": "not_found", "item": None, "source": None,
                    "answer": "Le DCE ne parle pas de reprise du personnel."}
        return {"ref": ref, "status": "applied", "item": None, "source": None,
                "answer": "La fiche en tient compte."}
    comments = re.findall(r"^(C\d+) · .+? : « (.+?) »$", prompt, re.M)
    return {**ANSWER, "comment_answers": [said(*c) for c in comments]}


def review(prompt):
    """A commented point (ADR-068): the roofs' visit is not ours; the penalties are written."""
    comment = re.search(r"<commentaire>\n(.*?)\n</commentaire>", prompt, re.S).group(1)
    if "toiture" in comment:
        return {"verdict": "confirmed", "answer": "La visite concerne le lot toiture, pas le vôtre.",
                "source": {"file": RC, "page": 1}, "set_aside": True, "wider": False, "value": None}
    return {"verdict": "contradicted", "answer": "Le RC renvoie aux pénalités du CCAP.",
            "source": {"file": RC, "page": 1}, "set_aside": True, "wider": False, "value": None}


def assistant(talk):
    """The assistant (ADR-069): « un devis pour X : Y à N euros le forfait » and « voir … de X »
    call a tool, « le planning de demain » opens it; an order is done with its tool (ADR-077);
    then it says what Pilao gave."""
    if "<donnees" in talk[-1]["content"]:
        given = json.loads(re.search(r"<donnees[^>]*>\n(.*)\n</donnees>", talk[-1]["content"], re.S)[1])
        if given.get("a_demander"):
            asked = given["a_demander"]
            return {"answer": " ".join(asked) if isinstance(asked, list) else asked}
        if not given["ok"]:
            return {"answer": str(given.get("probleme", "Je n'ai pas trouvé."))}
        if "trouve" in given:  # ADR-088: found on the Internet, told as it is or kept in a client
            asked = talk[1]["content"].split("<question>")[1]
            if new := re.search(r"ajoute (.+?) avec son adresse", asked):
                return {"tool": "create_client", "args": {
                    "name": new[1], "kind": "public", "address": "6 rue de l'Essai",
                    "postal_code": "42000", "city": "Saint-Étienne", "phone": "04 77 00 00 01"}}
            return {"answer": f"{given['trouve']} Trouvé sur {given['sites'][0]}, à vérifier."}
        if "montant_ht" in given:
            return {"answer": f"Le brouillon est prêt, {given['montant_ht']} HT : relisez-le."}
        return {"answer": str(given.get("fait") or "Voici, c'est ouvert à côté."), "open": True}
    said = talk[1]["content"].split("<question>")[1].split("</question>")[0].strip()
    joined = re.findall(r"référence (r-[0-9a-f]+)", re.search(r"<fichiers>.*?</fichiers>", talk[1]["content"], re.S)[0])
    if joined and "devis" not in said.lower():  # ADR-085: placed where Pilao recognizes them
        return {"tool": "place_files", "args": {"files": joined}, "last": True}
    if joined:  # ADR-081: a quote given with the question
        asked = {k: True for k, word in (("save", "enregistre"), ("send", "envoie")) if word in said.lower()}
        return {"tools": [{"tool": "import_quote", "args": {"file": f, **asked}} for f in joined], "last": True}
    if until := re.search(r"^il est valable jusqu'au ([\d-]+)", said):
        return {"tool": "place_files", "args": {"place": "vault", "valid_until": until[1]}, "last": True}
    if off := re.search(r"mets (\d+) % de remise", said):  # ADR-083
        return {"tool": "change_lines", "args": {"what": "ce devis", "discount_percent": int(off[1])}, "last": True}
    if said == "annule la remise":
        return {"tool": "change_lines", "args": {"what": "ce devis", "undo": True}, "last": True}
    if later := re.search(r"^rappelle-moi dans (\d+) minutes? : (.+)", said):  # ADR-087
        return {"tool": "remind", "args": {"text": later[2], "in_minutes": int(later[1])}, "last": True}
    if kept := re.search(r"^retiens que (.+)", said):
        return {"tool": "remember", "args": {"text": kept[1]}, "last": True}
    if day := re.search(r"^il est du ([\d-]+)", said):
        return {"tool": "import_quote", "args": {"issued_on": day[1]}, "last": True}
    if place := re.search(r"^le lieu et la date : (.+)", said):
        answers = [{"missing": "Lieu et date", "answer": place[1]}]
        return {"tools": [{"tool": "fill_missing", "args": {"what": "ce dossier", "answers": answers}}], "last": True}
    if swap := re.search(r"^(dans le mémoire )?mets (« .+ » au lieu de « (.+) »)", said):
        # ADR-106: the passage touched on the screen, when the words do not say where
        shown = re.search(r"Ce que la personne montre : « (.+) »", talk[1]["content"])
        passage = swap[3] if swap[1] or not shown else shown[1]
        return {"tool": "change_memoir", "last": True, "args": {
            "what": "ce dossier", "change": swap[2], "passage": passage, "everywhere": bool(swap[1])}}
    if draft := re.search(r"devis pour (.+?) : (.+?) à (\d+) euros le forfait", said):
        line = {"service": draft[2], "unit": "forfait", "price_euros": int(draft[3])}
        return {"tool": "draft_quote", "args": {"client": draft[1], "lines": [line]}}
    if seen := re.search(r"voir (?:le devis|la fiche|le dossier) (?:de )?(.+)", said):
        kinds = {"le devis": "quote", "la fiche": "client", "le dossier": "bid"}
        kind = next(k for words, k in kinds.items() if words in said)
        return {"tool": "find", "args": {"what": seen[1], "kind": kind}}
    if note := re.search(r"commentaire sur les pénalités : (.+)", said):
        return {"tool": "note_on_tender", "args": {
            "what": "ce dossier", "text": note[1], "point": "watch_points", "item": "pénalités de retard"}}
    if said == "valide-le":
        return {"tool": "settle_comment", "args": {"what": "ce dossier", "do": "validate"}}
    if said == "relance l'analyse":
        return {"tool": "rerun_analysis", "args": {"what": "ce dossier"}}
    if opened := re.search(r"ouvre le (CCTP) à la page (\d+)", said):
        return {"tool": "open_file", "args": {"what": "ce dossier", "kind": "bid", "piece": opened[1], "page": int(opened[2])}, "last": True}
    if signed := re.search(r"^montre-moi le (devis signé \S+)", said):  # ADR-097
        return {"tool": "find", "args": {"what": signed[1], "kind": "quote"}, "last": True}
    if firm := re.search(r"^crée le fournisseur (.+), (\S+@\S+)", said):
        return {"tool": "change_supplier", "args": {"step": "create", "what": firm[1], "email": firm[2]}, "last": True}
    if buy := re.search(r"^commande (\d+) (.+?) à ([\d,]+) euros chez (.+)", said):
        line = {"article": buy[2], "quantity": int(buy[1]), "unit": "boîte", "price_euros": buy[3]}
        return {"tool": "write_order", "args": {"supplier": buy[4], "lines": [line]}, "last": True}
    if pdf := re.search(r"^ouvre le devis (\S+)", said):
        return {"tool": "find", "args": {"what": pdf[1], "kind": "quote"}, "last": True}
    if said == "je veux modifier ce devis":
        return {"tool": "find", "args": {"what": "ce devis", "page": True}, "last": True}
    if new := re.search(r"ajoute le client public (.+)", said):
        return {"tool": "create_client", "args": {"name": new[1], "kind": "public"}, "last": True}
    if sent := re.search(r"envoie le devis (\S+) à (\S+@\S+)", said):
        return {"tool": "send_document", "args": {"what": sent[1], "kind": "quote", "to": sent[2]}}
    if place := re.search(r"adresse du (.+?) \?|^ajoute (.+?) avec son adresse", said):
        # only the address: Pilao says it by itself, without a second turn (ADR-089)
        question = {"question": f"adresse et téléphone : {place[1] or place[2]}"}
        return {"tool": "search_web", "args": question, "last": bool(place[1])}
    if "planning de demain" in said:
        tomorrow = re.search(r'"demain": \[?"([\d-]+)"', talk[1]["content"])[1]
        return {"tool": "planning", "args": {"start": tomorrow, "end": tomorrow}}
    return {"answer": "Que voulez-vous faire ?"}


# The Internet (ADR-088): OpenRouter's own search tool, one page for every question
FOUND = "Consulat d'essai : 6 rue de l'Essai, 42000 Saint-Étienne. Tél. : 04 77 00 00 01."
PAGE = {"url": "https://annuaire.example/consulat", "title": "Consulat d'essai — Annuaire"}


def found(request):
    """The answer of a call whose model may search; None for any other call."""
    if not any(t.get("type") == "openrouter:web_search" for t in request.get("tools", [])):
        return None
    time.sleep(3)  # a real search takes as long: the window says what it is doing
    return {"role": "assistant", "content": f"{FOUND} ([annuaire.example]({PAGE['url']}))",
            "annotations": [{"type": "url_citation", "url_citation": PAGE}]}


# The voice (ADR-071): the trial's sentence is given back as it was said; the microphone of the
# journey (a beep) always asks the same thing. The voice itself is one second of silence.
SAID = ["Bonjour, ici Pilao."]
MP3 = (b"\xff\xfb\x90\xc4" + bytes(413)) * 38


def spoken(path, request):
    if path.endswith("/speech"):
        SAID[0] = request["input"]
        return "audio/mpeg", MP3
    asked = SAID[0] if request["input_audio"]["format"] == "mp3" else "Je veux voir la fiche de Tilleuls"
    return "application/json", json.dumps({"text": asked, "usage": {"cost": 0.0006}}).encode()


def prepared(prompt):
    """Before the chapters (ADR-108): two pieces that do not agree, one thing for the price."""
    facts = re.findall(r"^\[(F\d+)\] (.+)$", prompt, re.M)
    about = lambda words: [ref for ref, text in facts if words in text][:1]
    return {
        "guiding_line": "Une équipe qui nettoie avant l'arrivée des agents de la mairie.",
        "key_messages": [], "avoid": [], "chapters": [], "tables": {},
        "crossings": [
            {"subject": "Horaires", "kind": "contradiction", "facts": about("avant 8h") + about("trimestre"),
             "consequence": "La vitrerie ne tient pas dans le créneau du matin.", "action": "ask",
             "text": "La vitrerie trimestrielle peut-elle être faite après 8 h ?"},
            {"subject": "Produits", "kind": "absent", "facts": about("écolabellisés"),
             "consequence": "Ils coûtent plus cher.", "action": "price",
             "text": "Comptez les produits écolabellisés dans vos prix."}],
        "commitments": [{"text": "Nous nous engageons à intervenir sous 2 heures.",
                         "check": "l'heure notée au registre", "chapter": 2}],
    }


def reviewed(prompt):
    """The reader who did not write the memoir (ADR-108): a score, and a sentence for any site."""
    general = "Notre organisation pour ce marché :"
    return {"scores": [{"criterion": 1, "score": 6.5, "quote": general,
                        "why": "L'organisation est claire, mais rien ne la relie à la mairie.",
                        "improve": "Dites qui ouvre le bâtiment et à quelle heure."}],
            "findings": [{"kind": "generic", "quotes": [general],
                          "text": "Cette phrase irait dans le mémoire de n'importe quel marché.",
                          "fix": "« Notre organisation pour la mairie » au lieu de "
                                 "« Notre organisation pour ce marché »"}]
            if general in prompt else []}


def chapter(prompt):
    """A careful writer: answers its requirements, never invents a number (CCTP-3 needs asking)."""
    title = re.search(r"Chapitre à rédiger : \*\*(.+?)\*\*", prompt).group(1)
    asked = "Consigne de l'entreprise" in prompt
    refs = [r for r in re.findall(r"^- \[(CCTP-\d+)\]", prompt, re.M) if r != "CCTP-3" or asked]
    excerpts = re.findall(r'<excerpt id="([^"]+)"', prompt)
    lines = [f"## {title}", "", "Notre organisation pour ce marché :", ""]
    lines += [f"- Exigence {r} : nous la traitons dans ce chapitre." for r in refs]
    lines += ["", "| Zone | Fréquence |", "|---|---|", "| Bureaux | **quotidienne** |", "",
              "Nous nous engageons à intervenir sous 2 heures.", "",
              "Équipe dédiée : [À COMPLÉTER : nombre d'agents affectés au site]."]
    return {"markdown": "\n".join(lines), "covered_requirements": refs,
            "sources": [{"excerpt_id": e, "used_for": "matériel"} for e in excerpts[:1]],
            "to_complete": [{"text": "nombre d'agents affectés au site", "kind": "staff"}],
            "commitments": []}


def fill(prompt):
    """« Ce qu'il manque »: the marker becomes the staff the company added, else unchanged."""
    sentence = re.search(r"<sentence>(.*?)</sentence>", prompt, re.S).group(1)
    data = json.loads(re.search(r"<company_data>\n(.*?)\n</company_data>", prompt, re.S).group(1))
    counts = [h["count"] for h in data.get("human_resources", []) if h.get("count")]
    if not counts:
        return {"sentence": sentence, "filled": False}
    # the line the company just added (a number of its data: a sum would be refused)
    done = re.sub(r"\[\s*À COMPLÉTER\s*:\s*nombre d'agents([^\]]*)\]", rf"{counts[-1]} agents\1", sentence)
    return {"sentence": done, "filled": done != sentence}


def change(system, prompt):
    """A comment on the memoir (ADR-078): a marker is answered, « X » replaces « Y »."""
    shown = {int(n): t for n, t in re.findall(r'<passage n="(\d+)">\n(.*?)\n</passage>', prompt, re.S)}
    said = re.search(r"<comment>\n(.*?)\n</comment>", prompt, re.S).group(1)
    only = re.search(r"Ne change que le passage (\d+)", system)
    words = re.search(r"« ?(.+?) ?» au lieu de « ?(.+?) ?»", said)
    done = []
    for n in [int(only.group(1))] if only else sorted(shown):
        text = re.sub(r"\[\s*À COMPLÉTER[^\]]*\]", said, shown[n]) if only else shown[n]
        if words:
            text = shown[n].replace(words.group(2), words.group(1))
        if text != shown[n]:
            done.append({"passage": n, "action": "replace", "text": text})
    answer = "J'ai écrit ce que vous avez dit." if done else "Dites-moi ce que vous voulez lire à la place."
    return {"changes": done, "answer": answer}


def old_quote(asked):
    """« Importer un devis » (ADR-080): the Excel of the journey, or its paper quote (images)."""
    if isinstance(asked, list):
        assert [p["type"] for p in asked] == ["text", "image_url", "image_url"], asked
        return {"is_quote": True, "client": {"name": "Mme Durand"}, "title": "Remise en état",
                "lines": [{"label": "Remise en état", "quantity": "1", "unit_price": "450,00", "total": "450,00"}],
                "vat_rates": ["20 %"], "total_ht": "450,00"}
    return {"is_quote": True, "issuer_name": None,
            "client": {"name": "Copropriété Bellevue", "address_line": "4 place Bellecour", "postal_code": "69002",
                       "city": "Lyon", "email": "bellevue@example.fr", "phone": "04 72 00 00 00"},
            "title": "Nettoyage des parties communes", "number": "EG-2025-041", "issued_on": "2025-03-12",
            "validity_days": 30, "discount": "30", "vat_rates": ["20 %"], "total_ht": "400", "total_ttc": "480",
            "lines": [{"label": "Nettoyage des halls", "unit": "m2", "quantity": "120", "unit_price": "2.5", "total": "300"},
                      {"label": "Vitrerie des communs", "unit": "h", "quantity": "4", "unit_price": "32.5", "total": "130"}]}


def sheet(asked):
    """« Remplir sans taper » (ADR-101): the photo of a plate, a safety sheet, else a CV."""
    if isinstance(asked, list):
        return {"kind": "equipment", "name": "Autolaveuse", "category": "autolaveuse", "brand": "Nilfisk",
                "model": "SC401", "noise_db": "66 dB(A)"}
    if "SÉCURITÉ" in asked:
        return {"kind": "product", "name": "Sani Plus, détergent désinfectant", "brand": "Hygex", "model": "SP-5",
                "usage": "sanitaires", "standard": "EN 14476", "sheet_date": "2026-03-12"}
    return {"kind": "person", "name": "Ana Silva", "job_title": "Responsable de chantier", "first_year": 2014,
            "diplomas": ["CQP chef d'équipe"], "worksites": ["Écoles de Lyon 3e, depuis 2021"], "shows_private": True}


def client_request(asked):
    """A client's request read (ADR-095): its town not written, a question about what it says."""
    text = asked if isinstance(asked, str) else asked[0]["text"]
    return {"covered": True, "trade": "nettoyage_locaux", "title": "Nettoyage d'une école", "postal_code": None,
            "city": "Saint-Étienne" if "Saint-Étienne" in text else None, "surface": "1 200",
            "details": ["12 classes", "3 blocs sanitaires"], "schedule": "le soir après 18 h, du lundi au vendredi",
            "starts_on": None,
            "services": [{"label": "Entretien des classes et des sanitaires", "times": 5, "per": "week"},
                         {"label": "Nettoyage des vitres", "times": 2, "per": "year"}],
            "question": {"text": "Qui fournit les produits et le papier ?", "choices": ["L'entreprise", "Nous"]}}


def own_prices(prompt):
    """What a company already has for each line of a request: its cadence, its service."""
    listed = lambda tag: re.search(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, re.S).group(1).splitlines()
    first = lambda tag, word: next((ln.split(" ·")[0].strip() for ln in listed(tag) if word in ln), None)
    lines = []
    for ln in listed("lines"):
        windows = "vitres" in ln
        lines.append({"id": ln.split(" ·")[0].strip(), "cadence": None if windows else first("cadences", "classe"),
                      "service": first("services", "Vitrerie") if windows else None, "past": None})
    return {"lines": lines}


def matrix(prompt):
    sections = re.findall(r'<section id="([^"]+)" title="[^"]*">\n(.*?)\n</section>', prompt, re.S)
    items = []
    for ref in re.findall(r"^- \[(CCTP-\d+)\]", prompt, re.M):
        quote = f"Exigence {ref} : nous la traitons dans ce chapitre."
        home = next((sid for sid, text in sections if quote in text), None)
        items.append({"requirement_ref": ref, "status": "covered" if home else "missing",
                      "section_id": home, "excerpt": quote if home else None,
                      "comment": None if home else "Le mémoire n'en parle pas."})
    return {"items": items}


def profile(prompt):
    # US-1.6: lines written in the e2e memoir (fixtures.py); the staff line already in the
    # profile must not be proposed again.
    return {"equipment": [{"name": "Autolaveuse Tennant T5", "category": "Autolaveuses",
                           "quantity": 3, "excerpt": "3 autolaveuses Tennant T5"}],
            "human_resources": [
                {"qualification": "Chef d'équipe", "count": None, "excerpt": "2 chefs d'equipe"},
                {"qualification": "Agent de service", "count": None, "excerpt": "agents de service"}]}


def score(prompt):
    core = "médiathèque" in prompt
    return {"score": 82 if core else 64,
            "explanation": "Cœur de métier dans votre département." if core
            else "Prestation voisine de votre activité.", "relevant_lots": []}


MODEL = {"pricing": {"prompt": "0.0000001", "completion": "0.0000005"}, "context_length": 128000,
         "architecture": {"input_modalities": ["text"]}, "supported_parameters": ["response_format"]}
CATALOGUE = [  # lot 5: OpenRouter's catalogue, as the administration reads it
    {**MODEL, "id": "fake-extraction", "name": "Fake Extraction"},
    {**MODEL, "id": "fake-generation", "name": "Fake Generation"},
    {**MODEL, "id": "fake-scoring", "name": "Fake Scoring"},
    {**MODEL, "id": "fake-scoring-2", "name": "Fake Scoring 2"},
    {**MODEL, "id": "fake-free:free", "name": "Fake Free"},
]


# Chiffrage (ADR-049): the cells to price in the journey's DQE (fixtures.py)
PRICES = {
    "lines": [
        {"sheet": "DQE", "section": "prestation quotidienne", "label": "Hôtel de ville",
         "unit": "jour", "quantity_cell": "I5", "price_cell": "B5", "hours_cell": "C5",
         "rate_cell": "D5", "hourly": False, "surcharge": "none"},
        {"sheet": "DQE", "section": "interventions", "label": "Nuit (21h-6h)", "unit": "heure",
         "quantity_cell": "I6", "price_cell": "B6", "hours_cell": None, "rate_cell": None,
         "hourly": True, "surcharge": "night"},
        {"sheet": "DQE", "section": "options", "label_cell": "A7", "unit": "m²",
         "quantity_cell": "I7", "price_cell": "B7", "option": True},
        # ADR-107: a lump sum whose quantity the buyer left empty
        {"sheet": "DQE", "section": "options", "label_cell": "A9", "unit": "forfait",
         "quantity_cell": "I9", "price_cell": "B9", "option": True},
    ],
    "notes": ["Prix en euros HT"],
}


# Heures estimées (ADR-062): two zones of the CCTP's page 3, and one it does not have
SURFACES = {
    "zones": [
        {"room": room, "kind": room, "surface": surface, "frequency": "5 fois par semaine",
         "times": 5, "per": "week", "line": "L1", "file": "DCE/CCTP.pdf", "page": 3}
        for room, surface in (("Bureaux", "500 m2"), ("Sanitaires", "40"), ("Archives", "999"))
    ],
}


# Consultations (ADR-052): the general contractor's DPGF, the price list matched, the quote
LOT = {
    "lines": [
        {"sheet": "DPGF", "section": "4 Plâtrerie", "label": "Cloisons", "unit": "m²",
         "quantity_cell": "E5", "price_cell": "F5"},
        {"sheet": "DPGF", "section": "12 Nettoyages", "label": "Nettoyage avant OPR",
         "unit": "m²", "quantity_cell": "E8", "price_cell": "F8"},
        {"sheet": "DPGF", "section": "12 Nettoyages", "label": "Nettoyage avant réception",
         "unit": "m²", "quantity_cell": "E9", "price_cell": "F9"},
    ],
    "notes": [],
}


def matches(prompt):
    sid = next((ln.split(" · ")[0].strip() for ln in prompt.splitlines()
                if "Nettoyage de fin de chantier" in ln), None)
    if sid is None:
        return {"matches": []}
    return {"matches": [{"line": "DPGF!F8", "service": sid}, {"line": "DPGF!F9", "service": sid}]}


# 25/11: the consultation's card read in « Demande de prix.pdf »; the phone number given is
# not the one written there: the server drops it, the field stays to fill
DEMANDE = {"file": "Demande de prix.pdf", "page": 1}
CONSULTATION = {
    "facts": {
        "title": {"value": "Annexe du lycée — nettoyage", **DEMANDE},
        "client_name": {"value": "Entreprise générale Exemple", **DEMANDE},
        "client_address": {"value": "12 rue des Lilas, 69003 Lyon", **DEMANDE},
        "site_address": {"value": "Lycée du Parc, 1 boulevard Anatole France, 69006 Lyon", **DEMANDE},
        "contact_name": {"value": "Mme Exemple", **DEMANDE},
        "contact_email": {"value": "contact@eg-exemple.fr", **DEMANDE},
        "contact_phone": {"value": "04 72 99 99 99", **DEMANDE},
        "reference": {"value": "EG-26-016", **DEMANDE},
    },
    "price_files": [{"file": "DPGF lot 16.xlsx", "reason": "quantités par rubrique"}],
}


INCLUSIONS = {"inclusions": [
    {"text": "Nettoyage des sols, des menuiseries et des vitrages deux faces avant les OPR.",
     "file": "CCTP lot 16.pdf", "page": 2},
    {"text": "Peinture des plafonds.", "file": "CCTP lot 16.pdf", "page": 3},  # not sent
]}


# ---------- « Qui a gagné avant » (ADR-096): the two public lists, companies fictitious
BUYER = "21690123100011"


def past_awards(path, where):
    """What the BOAMP and the ministry reply about « Ville de Lyon »; else None (an import)."""
    if path.startswith("/decp/"):
        row = {"id": "2023-NET", "nature": "Marché", "objet": "Nettoyage des locaux de la médiathèque",
               "codecpv": "90911200-8", "titulaire_id_1": "55210055400013", "acheteur_id": BUYER,
               "dureemois": 48, "datenotification": (datetime.now(UTC) - timedelta(days=1300)).date().isoformat(),
               "montant": 400000.0, "offresrecues": "7"}
        return [row] if "decp-2022" in path else []
    if "nature =" in where:
        won = {"FNSimple": {"organisme": {"nomOrganisme": "Ville de Lyon", "cp": "69001"},
                            "attribution": {"attributionMarche": "Lot 1 : VITRES ET CIE pour 61 000 euros HT"}}}
        return [{"idweb": "24-1", "objet": "Vitrerie des écoles", "nomacheteur": "Ville de Lyon",
                 "dateparution": "2024-03-01", "url_avis": "https://www.boamp.fr/pages/avis/?q=idweb:24-1",
                 "code_departement": ["69"], "donnees": json.dumps(won)}]
    if "nomacheteur" in where or "idweb" in where:
        asked = {"IDENTITE": {"DENOMINATION": "Ville de Lyon", "CODE_IDENT_NATIONAL": BUYER, "CP": "69001"}}
        return [{"idweb": "26-1", "objet": "Nettoyage", "nomacheteur": "Ville de Lyon",
                 "dateparution": "2026-12-01", "code_departement": ["69"], "donnees": json.dumps(asked)}]
    return None


class H(BaseHTTPRequestHandler):
    def _json(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(data))); self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # lot 5: OpenRouter's catalogue, key check and credit
        url = urlsplit(self.path)
        if url.path.startswith(("/boamp/", "/decp/")):
            rows = past_awards(url.path, parse_qs(url.query).get("where", [""])[0])
            return self._json(400 if rows is None else 200, {"results": rows or []})
        good = self.headers.get("authorization", "").startswith("Bearer sk-or-v1-e2e")
        if self.path.endswith("/transcriptions/models"):
            return self._json(200, {"data": [{"id": "openai/fake-listen"}]})
        if self.path.endswith("/speech/models"):
            voice = {"voice": {"type": "enum", "values": ["en_paul_neutral", "fr_marie_neutral"]}}
            speech = {"type": "speech", "supported_parameters": voice}
            return self._json(200, {"data": [{"id": "openai/fake-voice", "endpoints": [{"output_modalities": [speech]}]}]})
        if self.path.endswith("/models"):
            return self._json(200, {"data": CATALOGUE})
        if self.path.endswith("/key"):
            return self._json(200 if good else 401, {"data": {"usage": 0.1}} if good else {"error": "no"})
        if self.path.endswith("/credits"):
            return self._json(200, {"data": {"total_credits": 5, "total_usage": 1.32}})
        return self._json(404, {})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if "/audio/" in self.path:
            kind, data = spoken(self.path, request)
            self.send_response(200); self.send_header("content-type", kind); self.send_header("content-length", str(len(data))); self.end_headers()
            return self.wfile.write(data)
        if message := found(request):
            return self.told({"choices": [{"index": 0, "message": message}],
                              "usage": {"prompt_tokens": 6000, "completion_tokens": 100, "cost": 0.008}})
        prompt = request["messages"][1]["content"] if len(request.get("messages", [])) > 1 else ""
        system = request["messages"][0]["content"] if request.get("messages") else ""
        talk = request.get("messages", [])
        answer = (assistant(talk) if len(talk) > 1 and "<question>" in str(talk[1]["content"])
                  else old_quote(prompt) if "devis qu'elle a fait avant" in system
                  else sheet(prompt) if "la liste de ses moyens" in system
                  else client_request(prompt) if "sur le site de Pilao" in system
                  else own_prices(prompt) if "<past>" in prompt
                  else ["illisible"] if "document administratif français" in system  # typed by hand
                  else {"ok": True} if '{"ok": true}' in system  # lot 5: a model's trial
                  else review(prompt) if "<commentaire>" in prompt
                  else change(system, prompt) if "<comment>" in prompt
                  else SURFACES if "<lignes>" in prompt
                  else CONSULTATION if "<files>" in prompt
                  else profile(prompt) if "<profile_document" in prompt
                  else chapter(prompt) if "Chapitre à rédiger" in prompt
                  else prepared(prompt) if "<facts>" in prompt
                  else reviewed(prompt) if "<criteria>" in prompt
                  else matrix(prompt) if "<memoir>" in prompt
                  else fill(prompt) if "<sentence>" in prompt
                  else matches(prompt) if "<services>" in prompt
                  else INCLUSIONS if "<passages>" in prompt
                  else (LOT if "Plâtrerie" in prompt else PRICES) if "<grid>" in prompt
                  else score(prompt) if "<tender>" in prompt else analysis(prompt))
        body = {"id": "x", "object": "chat.completion", "created": 0, "model": "fake",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}}
        self.told(body)
    def told(self, body):
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def log_message(self, *a): pass

ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
