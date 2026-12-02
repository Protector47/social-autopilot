import pytest
import requests

from conftest import FakeResponse, FakeSession
from social_autopilot.publishers import PublisherError, PublisherUnavailable, get_publisher
from social_autopilot.publishers.linkedin import LinkedInPublisher, ugc_payload
from social_autopilot.publishers.stubs import StubPublisher
from social_autopilot.publishers.x import XPublisher

URN = "urn:li:person:abc123"


def test_x_requires_token():
    with pytest.raises(PublisherUnavailable, match="X_USER_ACCESS_TOKEN"):
        XPublisher()


def test_x_publish_success():
    session = FakeSession(FakeResponse(201, {"data": {"id": "1799", "text": "hi"}}))
    result = XPublisher(token="tok", session=session).publish("hi")
    assert result.remote_id == "1799"
    assert result.url == "https://x.com/i/web/status/1799"
    call = session.calls[0]
    assert call["url"] == "https://api.x.com/2/tweets"
    assert call["json"] == {"text": "hi"}
    assert call["headers"]["Authorization"] == "Bearer tok"


def test_x_error_message_does_not_leak_token():
    session = FakeSession(FakeResponse(403, {"detail": "You are not permitted"}))
    with pytest.raises(PublisherError) as info:
        XPublisher(token="secret-token", session=session).publish("hi")
    assert "403" in str(info.value) and "not permitted" in str(info.value)
    assert "secret-token" not in str(info.value)


def test_x_network_error():
    session = FakeSession(exc=requests.ConnectionError("dns secret-token"))
    with pytest.raises(PublisherError) as info:
        XPublisher(token="secret-token", session=session).publish("hi")
    assert "secret-token" not in str(info.value)


def test_x_missing_id():
    session = FakeSession(FakeResponse(201, {"data": {}}))
    with pytest.raises(PublisherError, match="post id"):
        XPublisher(token="t", session=session).publish("hi")


def test_linkedin_requires_token_and_urn(monkeypatch):
    with pytest.raises(PublisherUnavailable, match="LINKEDIN_ACCESS_TOKEN"):
        LinkedInPublisher()
    monkeypatch.setenv("LINKEDIN_ACCESS_TOKEN", "t")
    with pytest.raises(PublisherUnavailable, match="urn:li"):
        LinkedInPublisher(author_urn="abc")


def test_linkedin_payload_shape():
    payload = ugc_payload(URN, "hello")
    content = payload["specificContent"]["com.linkedin.ugc.ShareContent"]
    assert payload["author"] == URN
    assert payload["lifecycleState"] == "PUBLISHED"
    assert content["shareCommentary"]["text"] == "hello"
    assert content["shareMediaCategory"] == "NONE"
    assert payload["visibility"]["com.linkedin.ugc.MemberNetworkVisibility"] == "PUBLIC"


def test_linkedin_publish_reads_header_id():
    session = FakeSession(FakeResponse(201, {}, headers={"x-restli-id": "urn:li:share:9"}))
    result = LinkedInPublisher(token="t", author_urn=URN, session=session).publish("hi")
    assert result.remote_id == "urn:li:share:9"
    assert result.url == "https://www.linkedin.com/feed/update/urn:li:share:9/"
    call = session.calls[0]
    assert call["url"] == "https://api.linkedin.com/v2/ugcPosts"
    assert call["headers"]["X-Restli-Protocol-Version"] == "2.0.0"


def test_linkedin_publish_falls_back_to_body_id():
    session = FakeSession(FakeResponse(201, {"id": "urn:li:share:7"}))
    result = LinkedInPublisher(token="t", author_urn=URN, session=session).publish("hi")
    assert result.remote_id == "urn:li:share:7"


def test_linkedin_error():
    session = FakeSession(FakeResponse(422, {"message": "Duplicate post"}))
    with pytest.raises(PublisherError, match="Duplicate post"):
        LinkedInPublisher(token="t", author_urn=URN, session=session).publish("hi")


def test_linkedin_error_with_non_json_body():
    session = FakeSession(FakeResponse(502, None, text="Bad gateway"))
    with pytest.raises(PublisherError, match="Bad gateway"):
        LinkedInPublisher(token="t", author_urn=URN, session=session).publish("hi")


@pytest.mark.parametrize("platform", ["instagram", "facebook", "threads", "bluesky"])
def test_stubs_explain_what_is_needed(platform):
    pub = get_publisher(platform)
    assert isinstance(pub, StubPublisher)
    with pytest.raises(PublisherUnavailable, match="not implemented"):
        pub.publish("hi")


def test_factory_returns_real_adapters(monkeypatch):
    monkeypatch.setenv("X_USER_ACCESS_TOKEN", "t")
    monkeypatch.setenv("LINKEDIN_ACCESS_TOKEN", "t")
    monkeypatch.setenv("LINKEDIN_AUTHOR_URN", URN)
    assert isinstance(get_publisher("twitter"), XPublisher)
    assert isinstance(get_publisher("linkedin"), LinkedInPublisher)
