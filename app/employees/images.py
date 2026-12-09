"""Employee photo processing: shrink, fix rotation, drop metadata."""

import base64
import hashlib
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from macs.dialect import is_firebird
from PIL import Image, ImageOps

from employees.models import Employee

MAX_SIDE = 600
JPEG_QUALITY = 85
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
JPEG_SIGNATURE = b"\xff\xd8\xff"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _is_image(data: bytes) -> bool:
    return data.startswith((JPEG_SIGNATURE, PNG_SIGNATURE))


def photo_bytes(raw: bytes | memoryview | None) -> bytes | None:
    """The image bytes stored in emp_photo, or None when there is no usable JPEG/PNG.

    MACS and this program both store raw JPEG bytes. Rows written by older HR versions hold
    base64 text of the image, so those are decoded. Anything else is treated as no photo.
    """
    if not raw:
        return None
    data = bytes(raw)
    if _is_image(data):
        return data
    try:
        decoded = base64.b64decode(data, validate=True)
    except ValueError:
        return None
    return decoded if _is_image(decoded) else None


def shrink_photo(upload: UploadedFile) -> SimpleUploadedFile:
    """Return the photo as a JPEG at most MAX_SIDE px on its longest side.

    The EXIF orientation is applied to the pixels and all metadata (GPS, camera)
    is dropped, since the re-encoded file is written without it.
    """
    upload.seek(0)
    with Image.open(upload) as source:
        image = ImageOps.exif_transpose(source)
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=JPEG_QUALITY, optimize=True)
    name = Path(upload.name or "photo").stem + ".jpg"
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


# Where the square thumbnail is cut from: centred across, and a third of the way down. Staff photos are usually
# taller than wide with the face in the upper part, so a middle crop cut off foreheads; a wide photo is unaffected.
THUMB_CENTERING = (0.5, 0.3)
# A stored photo declaring more pixels than this is treated as no photo: decoding it per request would cost too
# much memory. Pillow's own decompression-bomb guard stays on too. Legacy rows are not shrunk on upload, so the check
# reads the header size before any pixel is decoded.
MAX_PHOTO_PIXELS = 40_000_000


def attach_photo_digests(employees: Iterable[Employee]) -> None:
    """Look up the photo hash of many employees in one query (Postgres hashes; no image bytes travel).

    `thumbnail_url` then finds the cached thumbnail without reading the photo, so a list of 300 people
    costs one query instead of one per person. An employee with no photo gets an empty hash."""
    from django.db.models import CharField, F, Func
    from macs.models import EmployeePhoto

    people = list(employees)
    for person in people:
        person._photo_md5 = ""  # type: ignore[attr-defined]
    by_pk = {p.pk: p for p in people}
    if is_firebird():
        # Firebird 3 has no MD5 function, so the bytes are hashed here; hexdigest matches PostgreSQL's md5() text.
        rows = (
            EmployeePhoto.objects.filter(employee_id__in=list(by_pk), data__isnull=False)
            .order_by("-id")  # lowest id is assigned last and wins, as on PostgreSQL and `.first()` in thumbnail_url
            .values_list("employee_id", "data")
        )
        for employee_id, raw in rows:
            digest = hashlib.md5(bytes(raw), usedforsecurity=False).hexdigest()
            by_pk[employee_id]._photo_md5 = digest  # type: ignore[attr-defined]
        return
    hashed = (
        EmployeePhoto.objects.filter(employee_id__in=[p.pk for p in people], data__isnull=False)
        .annotate(digest=Func(F("data"), function="md5", output_field=CharField()))
        .order_by("-id")  # lowest id is assigned last and wins, as `.first()` does in thumbnail_url
        .values_list("employee_id", "digest")
    )
    for employee_id, digest in hashed:
        by_pk[employee_id]._photo_md5 = digest or ""  # type: ignore[attr-defined]


def photo_digest_of(raw: bytes | memoryview | None) -> str:
    """md5 hex of the stored photo bytes as they are in emp_photo (the value attach_photo_digests looks up)."""
    return hashlib.md5(bytes(raw or b""), usedforsecurity=False).hexdigest()


def _within_pixel_cap(jpeg: bytes) -> bool:
    """True when the image header declares at most MAX_PHOTO_PIXELS pixels. Only the header is read (Image.open is
    lazy); a broken header, or Pillow's own decompression-bomb guard, answers False."""
    try:
        with Image.open(BytesIO(jpeg)) as source:
            width, height = source.size
    except Exception:  # broken header, or DecompressionBombError
        return False
    return width * height <= MAX_PHOTO_PIXELS


_UNREAD = object()


def stored_photo(employee: Employee) -> tuple[bytes, str] | None:
    """(JPEG bytes, photo digest) of the employee's stored photo; None when there is no usable photo.

    One query per employee object. The result is kept on the instance, so the three thumb() calls of one header, and
    the bytes and the ETag of one 200 response, all come from one read. The digest is md5 of the stored bytes.
    """
    from macs.models import EmployeePhoto

    cached = getattr(employee, "_stored_photo", _UNREAD)
    if cached is not _UNREAD:
        return cached  # type: ignore[return-value]
    raw = EmployeePhoto.objects.filter(employee=employee).values_list("data", flat=True).first()
    jpeg = photo_bytes(raw)
    result = (jpeg, photo_digest_of(raw)) if jpeg is not None and _within_pixel_cap(jpeg) else None
    employee._stored_photo = result  # type: ignore[attr-defined]
    return result


def forget_stored_photo(employee: Employee) -> None:
    """Drop the photo memo of this object after its photo was written (macs_writes.save_photo calls this)."""
    employee.__dict__.pop("_stored_photo", None)
    employee.__dict__.pop("_photo_md5", None)


def photo_bytes_for(employee: Employee, side: int) -> tuple[bytes, str] | None:
    """The side x side JPEG of the employee's photo and the photo digest; None when there is no usable photo.

    The crop is made in memory on every call and never written to storage. The digest and the bytes come from the same
    stored read (`stored_photo`). The caller checks the employee's rights first.
    """
    stored = stored_photo(employee)
    if stored is None:
        return None
    cut = _cut_square(stored[0], side)
    if cut is None:
        return None
    return cut, stored[1]


def _cut_square(jpeg: bytes, side: int) -> bytes | None:
    """The JPEG cut to a side x side square with THUMB_CENTERING, full colour; None for broken image data."""
    try:
        with Image.open(BytesIO(jpeg)) as source:
            image = ImageOps.fit(
                ImageOps.exif_transpose(source).convert("RGB"),
                (side, side),
                Image.Resampling.LANCZOS,
                centering=THUMB_CENTERING,
            )
            buffer = BytesIO()
            # Full-colour (4:4:4) JPEG keeps edges around eyes and hair crisp at small sizes.
            image.save(buffer, "JPEG", quality=95, subsampling=0)
    except Exception:  # Pillow raises several types for broken data
        return None
    return buffer.getvalue()


def nearest_side(side: int) -> int:
    """The allowed photo side closest to `side` (a tie goes to the smaller side). Keeps a stray size from failing."""
    from employees.services.photo_file import ALLOWED_SIDES

    return min(ALLOWED_SIDES, key=lambda allowed: (abs(allowed - side), allowed))


def photo_digest(employee: Employee) -> str:
    """The photo digest (md5 hex) of the employee's stored photo; "" when there is none.

    A list that ran attach_photo_digests uses the digest it pre-attached: no row is read and the bytes are not checked
    (accepted: a corrupt or over-cap row on a list gets a URL that the endpoint then refuses with 404). Anywhere else
    the digest comes from `stored_photo`, which validates the photo (one read per employee object).
    """
    known = getattr(employee, "_photo_md5", None)  # set only by attach_photo_digests
    if known is not None:
        return known
    stored = stored_photo(employee)
    return stored[1] if stored else ""


def thumbnail_url(employee: Employee, side: int) -> str:
    """URL of the employee's side x side photo, served by GET /api/v1/employees/{pk}/photo; "" when there is no photo.

    `side` is mapped to the nearest allowed side. `v` is the first 8 hex digits of the photo digest: a replaced photo
    gets a new URL, so the browser refetches it, and the same photo keeps the same URL. No file is written here.
    """
    digest = photo_digest(employee)
    if not digest:
        return ""
    return f"/api/v1/employees/{employee.pk}/photo?side={nearest_side(side)}&v={digest[:8]}"
