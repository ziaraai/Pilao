"""Where the parts of a DCE being sent are kept (ADR-065), apart from what uses them: deleting a
dossier or a company deletes them too."""

import logging
import uuid

from app.db.models import DceUpload
from app.domain.uploads import parts_of
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.dce_upload")
PREFIX = "uploads/"  # like the public DCE, left out of the nightly backup by that folder


def part_key(upload_id: uuid.UUID, number: int) -> str:
    return f"{PREFIX}{uuid.uuid5(upload_id, str(number))}"


def parts(upload: DceUpload) -> list[tuple[int, int]]:
    return parts_of([f["size"] for f in upload.files], upload.part_bytes)


def sent_bytes(upload: DceUpload) -> int:
    sizes = parts(upload)
    return sum(sizes[number][1] for number in upload.received)


def part_keys(upload: DceUpload) -> list[str]:
    return [part_key(upload.id, number) for number in upload.received]


def delete_parts(upload: DceUpload, storage: ObjectStorage) -> None:
    for key in part_keys(upload):
        try:
            storage.delete(key)
        except Exception:  # a part left behind is only disk space
            logger.exception("could not delete %s", key)
