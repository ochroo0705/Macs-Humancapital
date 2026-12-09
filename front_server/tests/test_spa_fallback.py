from __future__ import annotations

import httpx2
import pytest

from front_server.tests.conftest import STACK_INDEX, Stack


def test_unknown_get_path_serves_index(stack: Stack, http: httpx2.Client) -> None:
    response = http.get(stack.front_url + "/nope/")
    assert response.status_code == 200
    assert response.text == STACK_INDEX
    assert response.headers["cache-control"] == "no-cache"
    assert stack.requests == []


def test_deep_link_with_query_serves_index(stack: Stack, http: httpx2.Client) -> None:
    response = http.get(stack.front_url + "/employees/12/?tab=work")
    assert response.status_code == 200
    assert response.text == STACK_INDEX
    assert stack.requests == []


def test_head_serves_index_headers(stack: Stack, http: httpx2.Client) -> None:
    response = http.head(stack.front_url + "/employees/12/")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    assert stack.requests == []


def test_post_to_a_page_path_is_404_json_and_not_proxied(stack: Stack, http: httpx2.Client) -> None:
    response = http.post(stack.front_url + "/employees/", content=b"a=1")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}
    assert stack.requests == []


def test_api_get_and_post_are_proxied(stack: Stack, http: httpx2.Client) -> None:
    get = http.get(stack.front_url + "/api/v1/meta")
    assert get.status_code == 200
    assert get.json()["method"] == "GET"
    post = http.post(stack.front_url + "/api/v1/meta", content=b"a=1")
    assert post.status_code == 200
    assert post.json()["method"] == "POST"
    assert ("GET", "/api/v1/meta") in stack.requests
    assert ("POST", "/api/v1/meta") in stack.requests


def test_api_path_is_never_index(stack: Stack, http: httpx2.Client) -> None:
    response = http.get(stack.front_url + "/api/v1/x")
    assert response.status_code == 200
    assert response.json()["path"] == "/api/v1/x"
    assert response.text != STACK_INDEX
    assert ("GET", "/api/v1/x") in stack.requests


def test_apply_post_is_not_proxied_any_more(stack: Stack, http: httpx2.Client) -> None:
    response = http.post(stack.front_url + "/apply/abcdefghijklmnopqrstuvwx/", content=b"a=1")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}
    assert stack.requests == []
    # The React self-form posts to the API path, which is still proxied.
    api = http.post(stack.front_url + "/api/v1/apply/", content=b"a=1")
    assert api.status_code == 200
    assert ("POST", "/api/v1/apply/") in stack.requests


@pytest.mark.parametrize("method", ["OPTIONS", "PUT", "DELETE"])
def test_other_methods_on_a_page_path_are_404_json_and_not_proxied(
    stack: Stack, http: httpx2.Client, method: str
) -> None:
    response = http.request(method, stack.front_url + "/employees/")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}
    assert stack.requests == []


def test_api_without_slash_is_index_on_get(stack: Stack, http: httpx2.Client) -> None:
    response = http.get(stack.front_url + "/api")
    assert response.status_code == 200
    assert response.text == STACK_INDEX
    assert stack.requests == []


def test_api_without_slash_post_is_404_json(stack: Stack, http: httpx2.Client) -> None:
    response = http.post(stack.front_url + "/api", content=b"a=1")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}
    assert stack.requests == []


def test_assets_without_slash_is_index_on_get(stack: Stack, http: httpx2.Client) -> None:
    response = http.get(stack.front_url + "/assets")
    assert response.status_code == 200
    assert response.text == STACK_INDEX
    assert stack.requests == []
