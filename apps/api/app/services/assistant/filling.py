"""What is missing in the documents (DC1, DC2…) and in the memoir, explained then written with
the person's answers (ADR-078). A figure of the company is written only when the person said it;
a box is ticked only with the words of the person."""

from app.core.errors import ApiError
from app.db.models import Bid, GeneratedDocument
from app.domain.assistant import digits_said, said_words
from app.domain.crm import matches, normalize_name
from app.domain.form_lines import goes_to_profile, profile_change
from app.domain.missing import classify
from app.schemas.assistant import ToolOut
from app.services import document_answers, missing
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of
from app.services.assistant.facts import said
from app.services.assistant.gaps import Gap, lines_of, name_of


def _gaps(ask: Asker, bid: Bid) -> list[Gap]:
    found = lines_of(missing.made_documents(ask.db, bid), ask.prices)
    if not found:  # no document yet: the answer waits for it
        lines = document_answers.all_lines(ask.db, ask.org, ask.user, bid, ask.means.storage)
        found = {k: Gap(k, line.label, line.text, line) for k, line in lines.items()}
    for item in missing.missing_for_bid(ask.db, bid).items:
        found.setdefault(item.key, Gap(item.key, item.text, item.text)).item = item
    return list(found.values())


def _named(words: str, gaps: list[Gap]) -> list[Gap]:
    """The gaps these words name: what is still asked first, then a line to correct."""
    wanted = normalize_name(words)
    for among in ([g for g in gaps if g.open], gaps):
        exact = [g for g in among if wanted in (normalize_name(g.label), normalize_name(g.text))]
        found = exact or [g for g in among if matches(said_words(words), [g.label, g.text])]
        if found:
            return found
    return []


def _invented(ask: Asker, gap: Gap, answer: str) -> bool:
    ours = (
        goes_to_profile(gap.key)
        or gap.key == document_answers.AMOUNT_KEY
        or classify(gap.text) != "tender"
    )
    return ours and bool(ask.said) and not digits_said(answer, ask.said)


def fill_missing(ask: Asker, args: arg.MissingFilled) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    gaps = _gaps(ask, bid)
    lines: dict[str, document_answers.Said] = {}
    sentences: dict[str, str | None] = {}  # in the memoir only; None: taken out
    done: dict[str, str] = {}
    questions: list[str] = []
    for given in args.answers:
        found = _named(given.missing, gaps)
        if len(found) != 1:
            among = " ; ".join(
                f"« {g.label} »" for g in (found or [g for g in gaps if g.open])[:12]
            )
            questions.append(
                f"« {given.missing} » : lequel, parmi {among} ?" if among else "Rien ne manque."
            )
            continue
        gap = found[0]
        if given.remove:
            if gap.item is not None:
                sentences[gap.key] = None
                done[gap.key] = f"« {gap.label} » : phrase retirée du mémoire"
            elif gap.line is not None and gap.line.answered:
                lines[gap.key] = document_answers.Said(gap.key, None)
                done[gap.key] = f"« {gap.label} » : réponse reprise"
            else:
                questions.append(f"« {gap.label} » : que faut-il écrire ? (« Sans objet » ?)")
            continue
        if given.answer is None:
            questions.append(f"« {gap.label} » : quelle est la réponse ?")
            continue
        if _invented(ask, gap, given.answer):
            questions.append(f"« {gap.label} » : quel est le bon chiffre, exactement ?")
            continue
        text = given.answer
        if gap.line is not None:
            try:
                text = document_answers.checked(gap.line, text)
            except ApiError as exc:
                questions.append(exc.message)
                continue
            # as on the screen: the company's own data serves every dossier, a correction this one
            keep = (
                gap.line.value is None
                and goes_to_profile(gap.key)
                and profile_change(gap.key, text) is not None
            )
            lines[gap.key] = document_answers.Said(gap.key, text, keep)
        else:
            sentences[gap.key] = text
        done[gap.key] = f"« {gap.label} » : {text}"
    return _write(ask, bid, lines, sentences, done, questions)


def _left(in_documents: int, in_memoir: int) -> str:
    where = ((in_documents, "dans les documents"), (in_memoir, "dans le mémoire"))
    return "Reste à compléter : " + " et ".join(f"{n} {place}" for n, place in where if n) + "."


def _write(
    ask: Asker,
    bid: Bid,
    lines: dict[str, document_answers.Said],
    sentences: dict[str, str | None],
    done: dict[str, str],
    questions: list[str],
) -> ToolOut:
    redone: list[GeneratedDocument] = []
    if lines:
        redone = document_answers.answer(
            ask.db, ask.org, ask.user, bid, list(lines.values()), ask.means.storage
        )
    for key, text in sentences.items():
        try:
            if text is None:
                missing.remove_marker(ask.db, ask.user, bid, key)
            else:
                missing.answer_marker(ask.db, ask.user, bid, key, text)
        except ApiError as exc:  # the memoir is being drafted: the documents are done already
            ask.db.rollback()
            questions.append(f"{done.pop(key)} : pas encore écrit. {exc.message}")
    kept = [done[k] for k, s in lines.items() if s.keep and k in done]
    left = len(missing.missing_for_bid(ask.db, bid).items)
    in_documents = missing.documents_missing(ask.db, bid)
    waits = bool(lines and not redone)
    facts = said(
        fait=("Écrit : " + " ; ".join(done.values()) + ".") if done else None,
        documents_mis_a_jour=[name_of(d.kind) for d in redone] or None,
        a_savoir=" ".join(
            (["Ces documents ne sont pas encore générés : la réponse y sera écrite."] * waits)
            + ([_left(in_documents, left)] if in_documents or left else [])
        )
        or None,
        garde_dans_le_profil_pour_tous_les_dossiers=kept or None,
        a_demander=" ".join(questions) or None,
        dossier=bid.title,
        reste_dans_les_documents=in_documents,
        reste_dans_le_memoire=left,
    )
    step = "documents" if lines or not sentences else "memoire"
    return ToolOut(
        ok=bool(done),
        facts=facts,
        open=f"/dossiers/{bid.id}?onglet={step}",
        cards=cards_of(ask, bid),
    )
