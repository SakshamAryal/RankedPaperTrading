from types import SimpleNamespace

import pytest
from curl_cffi.requests.exceptions import HTTPError
from fastapi import HTTPException
from yfinance.exceptions import YFRateLimitError, YFTickerMissingError

from app.utils import market_data
from app.utils.market_data import get_market_state, get_symbol_info


def fake_ticker_with_info(info: dict):
    """Stands in for yf.Ticker: returns an object whose .info is the given dict."""
    return lambda symbol: SimpleNamespace(info=info)


def fake_ticker_raising(error: Exception):
    """Stands in for yf.Ticker: raises the given error when called."""
    def ticker(symbol):
        raise error
    return ticker


def yahoo_http_error(status_code: int) -> HTTPError:
    """An HTTPError like the one yfinance raises when Yahoo answers with this status."""
    return HTTPError(f"HTTP Error {status_code}", response=SimpleNamespace(status_code=status_code))


def test_get_market_state_open():
    assert get_market_state({"marketState": "REGULAR"}) == "REGULAR"


def test_get_market_state_missing():
    assert get_market_state({}) is None


def test_get_symbol_info_success(monkeypatch):
    info = {"quoteType": "EQUITY", "marketState": "REGULAR"}
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_with_info(info))
    assert get_symbol_info("AAPL") == info


def test_get_symbol_info_rate_limited(monkeypatch):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(YFRateLimitError()))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("AAPL")
    assert exc.value.status_code == 503


def test_get_symbol_info_ticker_missing(monkeypatch):
    error = YFTickerMissingError("FAKE", "no data")
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(error))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("FAKE")
    assert exc.value.status_code == 404


def test_get_symbol_info_yahoo_404_is_not_found(monkeypatch):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(yahoo_http_error(404)))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("FAKE")
    assert exc.value.status_code == 404


@pytest.mark.parametrize("status_code", [401, 403])
def test_get_symbol_info_yahoo_blocked_is_503(monkeypatch, status_code):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(yahoo_http_error(status_code)))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("AAPL")
    assert exc.value.status_code == 503
    assert "blocking" in exc.value.detail


def test_get_symbol_info_yahoo_server_error_is_503(monkeypatch):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(yahoo_http_error(500)))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("AAPL")
    assert exc.value.status_code == 503


def test_get_symbol_info_unexpected_error(monkeypatch):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_raising(ConnectionError()))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("AAPL")
    assert exc.value.status_code == 503


def test_get_symbol_info_no_quote_type(monkeypatch):
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_with_info({}))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("FAKE")
    assert exc.value.status_code == 404


def test_get_symbol_info_unsupported_quote_type(monkeypatch):
    info = {"quoteType": "CRYPTOCURRENCY"}
    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker_with_info(info))
    with pytest.raises(HTTPException) as exc:
        get_symbol_info("BTC-USD")
    assert exc.value.status_code == 400
