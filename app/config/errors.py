"""Error responses of the project. The Django error pages are gone: React shows the screens, and the API
answers with JSON, so a Django-side error is always JSON too (P5 Task 12)."""

from django.http import HttpRequest, JsonResponse


def json_403(request: HttpRequest, exception: BaseException | None = None) -> JsonResponse:
    return JsonResponse({"detail": "Forbidden"}, status=403)


def json_404(request: HttpRequest, exception: BaseException | None = None) -> JsonResponse:
    return JsonResponse({"detail": "Not found"}, status=404)


def json_500(request: HttpRequest) -> JsonResponse:
    # Django calls handler500 with the request only; the exception is not passed in.
    return JsonResponse({"detail": "Server error"}, status=500)
