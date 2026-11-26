import json

import httpx
import pytest
import respx

from autopost.linkedin_api import LinkedInClient, LinkedInError, TokenExpired, post_url

API = "https://api.linkedin.com"
IMG = "urn:li:image:C4E10AQFoyyAjHPMQuQ"
UPLOAD = "https://www.linkedin.com/dms-uploads/C4E10AQFoyyAjHPMQuQ/uploaded-image/0?x=1"


def client(**kw):
    return LinkedInClient("tok-123", version="202611", person_urn="urn:li:person:abc",
                          http=httpx.Client(), sleep=lambda s: None, poll_timeout=5, **kw)


@pytest.fixture
def png(tmp_path):
    p = tmp_path / "x.png"
    p.write_bytes(b"\x89PNG fake")
    return p


def test_rejects_bad_version():
    with pytest.raises(ValueError):
        LinkedInClient("t", version="YYYYMM")


@respx.mock
def test_userinfo():
    route = respx.get(f"{API}/v2/userinfo").mock(
        return_value=httpx.Response(200, json={"sub": "abc", "name": "S"}))
    assert client().userinfo()["sub"] == "abc"
    assert route.calls.last.request.headers["Authorization"] == "Bearer tok-123"


@respx.mock
def test_upload_image_full_flow(png):
    init = respx.post(f"{API}/rest/images", params={"action": "initializeUpload"}).mock(
        return_value=httpx.Response(200, json={"value": {
            "uploadUrl": UPLOAD, "image": IMG, "uploadUrlExpiresAt": 1}}))
    put = respx.put(UPLOAD).mock(return_value=httpx.Response(201))
    status = respx.get(f"{API}/rest/images/urn%3Ali%3Aimage%3AC4E10AQFoyyAjHPMQuQ").mock(
        side_effect=[httpx.Response(200, json={"status": "PROCESSING"}),
                     httpx.Response(200, json={"status": "AVAILABLE"})])

    assert client().upload_image(png) == IMG

    req = init.calls.last.request
    assert req.headers["LinkedIn-Version"] == "202611"
    assert req.headers["X-Restli-Protocol-Version"] == "2.0.0"
    assert json.loads(req.content) == {"initializeUploadRequest": {"owner": "urn:li:person:abc"}}
    assert put.calls.last.request.content == b"\x89PNG fake"
    assert put.calls.last.request.headers["Authorization"] == "Bearer tok-123"
    assert status.call_count == 2


@respx.mock
def test_upload_image_tolerates_403_on_status(png):
    respx.post(f"{API}/rest/images").mock(return_value=httpx.Response(
        200, json={"value": {"uploadUrl": UPLOAD, "image": IMG}}))
    respx.put(UPLOAD).mock(return_value=httpx.Response(201))
    respx.get(url__startswith=f"{API}/rest/images/").mock(return_value=httpx.Response(403))
    assert client().upload_image(png) == IMG


@respx.mock
def test_upload_image_processing_failed(png):
    respx.post(f"{API}/rest/images").mock(return_value=httpx.Response(
        200, json={"value": {"uploadUrl": UPLOAD, "image": IMG}}))
    respx.put(UPLOAD).mock(return_value=httpx.Response(201))
    respx.get(url__startswith=f"{API}/rest/images/").mock(
        return_value=httpx.Response(200, json={"status": "PROCESSING_FAILED"}))
    with pytest.raises(LinkedInError):
        client().upload_image(png)


@respx.mock
def test_create_post_body_and_urn():
    route = respx.post(f"{API}/rest/posts").mock(return_value=httpx.Response(
        201, headers={"x-restli-id": "urn:li:share:6844785523593134080"}))
    urn = client().create_post("Hello (world) #AI", IMG, "alt", "CONNECTIONS")
    assert urn == "urn:li:share:6844785523593134080"
    body = json.loads(route.calls.last.request.content)
    assert body == {
        "author": "urn:li:person:abc",
        "commentary": "Hello \\(world\\) #AI",
        "visibility": "CONNECTIONS",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                         "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
        "content": {"media": {"id": IMG, "altText": "alt"}},
    }
    headers = route.calls.last.request.headers
    assert headers["LinkedIn-Version"] == "202611"
    assert headers["X-Restli-Protocol-Version"] == "2.0.0"


@respx.mock
def test_create_post_401_raises_token_expired():
    respx.post(f"{API}/rest/posts").mock(return_value=httpx.Response(401, json={}))
    with pytest.raises(TokenExpired):
        client().create_post("x", None, None, "PUBLIC")


@respx.mock
def test_create_post_other_error():
    respx.post(f"{API}/rest/posts").mock(return_value=httpx.Response(422, text="bad"))
    with pytest.raises(LinkedInError) as exc:
        client().create_post("x", None, None, "PUBLIC")
    assert exc.value.status == 422 and not isinstance(exc.value, TokenExpired)


def test_create_post_rejects_bad_visibility():
    with pytest.raises(ValueError):
        client().create_post("x", None, None, "LOGGED_IN")


def test_token_provider_is_called_each_time():
    calls = []

    def provider():
        calls.append(1)
        return ""

    c = LinkedInClient(provider, version="202611", person_urn="urn:li:person:a",
                       http=httpx.Client())
    with pytest.raises(TokenExpired):
        c.create_post("x", None, None, "PUBLIC")
    assert calls


def test_no_delete_capability():
    names = [n.lower() for n in dir(LinkedInClient)]
    assert not any("delete" in n or "remove" in n for n in names)


def test_post_url():
    assert post_url("urn:li:share:1") == "https://www.linkedin.com/feed/update/urn:li:share:1/"
