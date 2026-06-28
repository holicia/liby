import time
import pytest
import config
from services import yt_cookies

_HEADER = "# Netscape HTTP Cookie File\n"


def _write_cookies(path, expiry: int):
    # 도메인 \t flag \t path \t secure \t expiry \t name \t value
    path.write_text(
        _HEADER + f".youtube.com\tTRUE\t/\tTRUE\t{expiry}\tLOGIN_INFO\tabc123\n",
        encoding="utf-8",
    )


def test_cookies_path_none_when_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    assert yt_cookies.cookies_path() is None


def test_cookies_path_returns_path_when_present(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 99999)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookies_path() == str(p)


def test_cookie_opener_none_without_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    assert yt_cookies.cookie_opener() is None


def test_cookie_opener_built_when_present(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 99999)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_opener() is not None


def test_status_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(tmp_path / "nope.txt"))
    s = yt_cookies.cookie_status()
    assert s["state"] == "missing"
    assert s["exists"] is False


def test_status_ok(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 30 * 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    s = yt_cookies.cookie_status()
    assert s["state"] == "ok"
    assert s["expiry_kst"] is not None
    assert s["mtime_kst"] is not None


def test_status_expiring(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) + 3 * 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "expiring"


def test_status_expired(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    _write_cookies(p, int(time.time()) - 86400)
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "expired"


def test_status_invalid(monkeypatch, tmp_path):
    p = tmp_path / "cookies.txt"
    p.write_text("이건 쿠키 파일이 아님\n", encoding="utf-8")  # 매직 헤더 없음
    monkeypatch.setattr(config, "YOUTUBE_COOKIES_FILE", str(p))
    assert yt_cookies.cookie_status()["state"] == "invalid"
