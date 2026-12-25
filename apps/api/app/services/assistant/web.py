"""What Pilao does not know, looked for on the Internet (ADR-088): an address, a phone number, a
rule, an opening time. The assistant is told a short text and the names of the sites; the pages
are links under its answer, for the person to check."""

import uuid

from app.ai import llm, web_search
from app.domain.web import Site
from app.schemas.assistant import CardOut, ToolOut
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.records import refused

TOOL = "search_web"
SITE = "web"  # the kind of its cards: a page outside Pilao
NOTHING = "Rien de sûr n'a été trouvé sur Internet."
NOT_THERE = "Je n'ai pas trouvé"  # how the search says so (prompts/recherche_internet.md)
TO_CHECK = "Trouvé sur Internet, pas dans Pilao : à vérifier."


def _card(site: Site) -> CardOut:
    page = uuid.uuid5(uuid.NAMESPACE_URL, site.url)
    return CardOut(kind=SITE, id=page, title=site.title, detail=site.host, href=site.url)


def available(_: Asker) -> bool:
    return web_search.available()


def search_web(ask: Asker, args: arg.WebSearch) -> ToolOut:
    try:
        found = web_search.search(ask.db, ask.org.id, args.question)
    except llm.LlmError as exc:
        return refused(str(exc))
    if not found.text:
        return refused(NOTHING)
    facts = {
        "trouve": found.text,
        "sites": [s.host for s in found.sites],
        "a_savoir": TO_CHECK,
    }
    return ToolOut(ok=True, facts=facts, cards=[_card(s) for s in found.sites])


def told(out: ToolOut) -> str | None:
    """What was found, with the site it comes from; None: nothing sure, the model says it."""
    text = str(out.facts.get("trouve", ""))
    if not out.ok or text.startswith(NOT_THERE):
        return None
    end = "" if text[-1] in ".!?…" else "."
    return f"{text}{end} D'après {out.facts['sites'][0]}, à vérifier."
