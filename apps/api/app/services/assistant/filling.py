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
from app.schemas.to_fill import ToFillRowOut
from app.services import document_answers, missing
from app.services.assistant import arguments as arg
from app.services.assistant import consent
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of
from app.services.assistant.facts import said
from app.services.assistant.gaps import Gap, lines_of, name_of
from app.services.bid_answers import LINE
from app.services.to_fill import Board
from app.services.to_fill_answers import PEOPLE, Desk


def _gaps(ask: Asker, bid: Bid) -> list[Gap]:
    """The rows of the table « À remplir », then the lines of the documents and what the memoir
    asks by itself: each thing once."""
    found = lines_of(missing.made_documents(ask.db, bid), ask.prices)
    if not found:  # no document yet: the answer waits for it
        lines = document_answers.all_lines(ask.db, ask.org, ask.user, bid, ask.means.storage)
        found = {
            k: Gap(k, line.label, line.text, line)
            for k, line in lines.items()
            if ask.prices or not document_answers.is_amount(k)
        }
    items = {item.key: item for item in missing.missing_for_bid(ask.db, bid).items}
    rows = []
    for row in Board(ask.db, bid, ask.prices).rows:
        if row.key.removeprefix(LINE) in found:
            continue  # answered as a line of the documents, for both
        asked = [items.pop(key).text for key in row.markers if key in items]
        said_as = " ; ".join(asked) or row.value or row.label
        rows.append(Gap(row.key, row.label, said_as, row=row))
    for item in items.values():
        found.setdefault(item.key, Gap(item.key, item.text, item.text)).item = item
    return [*rows, *found.values()]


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
        gap.row is not None
        or goes_to_profile(gap.key)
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
    desk = _Rows(ask, bid, done, questions)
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
        if gap.row is not None and not given.remove:
            waits = desk.answer(gap, gap.row, given)
            if waits is not None:
                return waits
            continue
        if given.remove and gap.row is not None:
            for key in gap.row.markers:
                sentences[key] = None
                done[key] = f"« {gap.label} » : phrase retirée du mémoire"
            if not gap.row.markers:
                questions.append(f"« {gap.label} » : que faut-il écrire à la place ?")
            continue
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
    return _write(ask, bid, lines, sentences, desk)


class _Rows:
    """The answers given to rows of the table « À remplir »."""

    def __init__(self, ask: Asker, bid: Bid, done: dict[str, str], questions: list[str]) -> None:
        self.ask, self.bid, self.done, self.questions = ask, bid, done, questions
        self.notes: list[str] = []
        self.kept: list[str] = []
        self.keep: list[str] = []  # answers that may serve the next tenders: to ask

    def answer(self, gap: Gap, row: ToFillRowOut, given: arg.Filled) -> ToolOut | None:
        """A question to put first (a promise needs a « oui »), or None: it is dealt with."""
        ask, label = self.ask, row.label
        if row.form == "vault":
            self.questions.append(f"« {label} » : l'attestation va au coffre-fort. L'avez-vous ?")
            return None
        if row.form != "words":
            self.questions.append(f"« {label} » : quelle ligne ajouter au profil ? (profile_line)")
            return None
        if given.accept and row.state == "ask" and row.value:
            question = f"Vous acceptez de tenir cet engagement : « {row.value} » ?"
            waits = consent.first(ask, question, "accept", self.bid.id, row.key)
            if waits is not None:
                return waits
            self._desk().accept([row.key])
            self.done[row.key] = f"« {row.value} » : accepté"
            return None
        if given.answer is None and given.keep is None:
            words = f" ({gap.text})" if row.markers and gap.text != label else ""
            self.questions.append(f"« {label} »{words} : quelle est la réponse ?")
            return None
        if given.answer is not None:
            if _invented(ask, gap, given.answer):
                self.questions.append(f"« {label} » : quel est le bon chiffre, exactement ?")
                return None
            desk = self._desk()
            try:
                desk.say(row.key, given.answer)
            except ApiError as exc:
                ask.db.rollback()
                self.questions.append(f"« {label} » : {exc.message}")
                return None
            self.done[row.key] = f"« {label} » : {given.answer}"
            if desk.left:
                chapters = ", ".join(f"« {title} »" for title in desk.left)
                self.notes.append(f"L'ancienne réponse est encore dans {chapters} : à relire.")
        self._keep(row, given.keep)
        return None

    def _keep(self, row: ToFillRowOut, keep: bool | None) -> None:
        desk = self._desk()
        said = desk.board.answers.get(row.key)
        if row.keep_in is None or said is None or said.kept is not None and keep is None:
            return
        if keep is None:
            self.keep.append(row.label)
            return
        try:
            desk.keep(row.key, keep, None)
        except ApiError as exc:
            self.ask.db.rollback()
            self.questions.append(f"« {row.label} » : {exc.message}")
            return
        self.done.setdefault(row.key, f"« {row.label} » : {'gardé' if keep else 'ce dossier seul'}")
        if keep:
            self.kept.append(f"« {row.label} » ({row.keep_in})")
        if keep and row.key in PEOPLE:
            self.notes.append(
                "Le nom de cette personne sera écrit dans les prochains mémoires quand elle aura "
                "donné son accord : dites-le, ou cochez la case dans le profil."
            )

    def _desk(self) -> Desk:
        """Read again for each answer: the one before may have changed the table."""
        return Desk(self.ask.db, self.ask.org, self.ask.user, self.bid, self.ask.means.storage)


def _left(in_documents: int, in_table: int) -> str:
    where = ((in_documents, "dans les documents"), (in_table, "dans « À remplir »"))
    return "Reste à compléter : " + " et ".join(f"{n} {place}" for n, place in where if n) + "."


def _write(
    ask: Asker,
    bid: Bid,
    lines: dict[str, document_answers.Said],
    sentences: dict[str, str | None],
    rows: _Rows,
) -> ToolOut:
    done, questions = rows.done, rows.questions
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
    kept = [done[k] for k, s in lines.items() if s.keep and k in done] + rows.kept
    if rows.keep:
        about = " et ".join(f"« {label} »" for label in rows.keep)
        questions.append(f"Garder {about} pour les prochains dossiers ?")
    left = Board(ask.db, bid, ask.prices).count("todo")
    in_documents = missing.documents_missing(ask.db, bid)
    waits = bool(lines and not redone)
    facts = said(
        fait=("Écrit : " + " ; ".join(done.values()) + ".") if done else None,
        documents_mis_a_jour=[name_of(d.kind) for d in redone] or None,
        a_savoir=" ".join(
            (["Ces documents ne sont pas encore générés : la réponse y sera écrite."] * waits)
            + rows.notes
            + ([_left(in_documents, left)] if in_documents or left else [])
        )
        or None,
        garde_dans_le_profil_pour_tous_les_dossiers=kept or None,
        a_demander=" ".join(questions) or None,
        dossier=bid.title,
        reste_dans_les_documents=in_documents,
        reste_a_remplir=left,
    )
    step = "documents" if lines else "remplir"
    return ToolOut(
        ok=bool(done),
        facts=facts,
        open=f"/dossiers/{bid.id}?onglet={step}",
        cards=cards_of(ask, bid),
    )
