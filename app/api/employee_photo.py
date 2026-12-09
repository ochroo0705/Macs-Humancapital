"""GET /api/v1/employees/{pk}/photo?side=<int>: one employee's photo, cut square, as image/jpeg.

Who may see it is employees.services.photo_file (the employee page's own rule): outside the user's data scope, or
no such employee, or no photo answers 404; a side outside the allowed set answers 422; anonymous answers 401 from
django_auth. A photo view is not a data export, so no export-log row is written. The image is private to the
signed-in user (Cache-Control private), with an ETag of the photo digest and side, and 304 when the browser has it.
"""

from django.http import HttpRequest, HttpResponse
from employees.images import photo_bytes_for, stored_photo
from employees.services import photo_file
from ninja import Router
from ninja.errors import HttpError
from ninja.security import django_auth

from api.popups import request_user

employee_photo_router = Router(tags=["employees"])

_NOT_FOUND = "Хуудас олдсонгүй"
_BAD_SIDE = "Зургийн хэмжээ буруу байна."


@employee_photo_router.get("/{pk}/photo", auth=django_auth)
def employee_photo(request: HttpRequest, pk: int, side: int) -> HttpResponse:
    if side not in photo_file.ALLOWED_SIDES:
        raise HttpError(422, _BAD_SIDE)
    # Rights first: a hidden employee and a missing photo both answer the same 404, even with a matching ETag.
    employee = photo_file.can_view_employee_photo(request_user(request), pk)
    stored = stored_photo(employee) if employee is not None else None  # one read; the ETag and the body share it
    if stored is None:
        raise HttpError(404, _NOT_FOUND)
    etag = f'"{stored[1]}-{side}"'  # the photo digest (the URL's v) and the side: one representation per URL
    if photo_file.etag_matches(request.headers.get("If-None-Match", ""), etag):
        response = HttpResponse(status=304, content_type="image/jpeg")  # no crop is made for a 304
    else:
        found = photo_bytes_for(employee, side)  # the crop, from the same stored read
        if found is None:
            raise HttpError(404, _NOT_FOUND)
        response = HttpResponse(found[0], content_type="image/jpeg")
    response["ETag"] = etag
    response["Cache-Control"] = photo_file.CACHE_CONTROL
    response["X-Content-Type-Options"] = "nosniff"
    return response
