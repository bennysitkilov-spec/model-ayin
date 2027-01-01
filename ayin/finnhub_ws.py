"""Finnhub realtime websocket for the Model Ayin portfolio (24 tickers).

Docs: wss://ws.finnhub.io ; subscribe {"type":"subscribe","symbol":...};
trade messages {"type":"trade","data":[{"s","p","t","v"}]}; ping {"type":"ping"}.
The API key is read from FINNHUB_API_KEY and is never printed or logged:
the connection URL (which carries the token) is never emitted, and any
error text is sanitized before it can reach stdout/stderr.

Usage:
  python -m ayin.finnhub_ws --test --seconds 25      # connection test (Actions)
  python -m ayin.finnhub_ws --seconds 300 --out output/realtime.jsonl
  python -m ayin.finnhub_ws                          # run until Ctrl-C, reconnecting
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

WS_URL = "wss://ws.finnhub.io"

# Portfolio holdings tickers only (no quantities), supplied by the owner.
PORTFOLIO_TICKERS = (
    "SGOV", "QBTS", "O", "NU", "MRVL", "NVDA", "ORCL", "SMCI",
    "INTC", "TGT", "CLSK", "CRWV", "MRK", "SOFI", "MU", "GOOGL",
    "UNH", "NOW", "RKLB", "IBM", "ONDS", "MP", "NICE", "RARE",
)


def load_portfolio(path=None):
    """Tickers from data/portfolio.txt when present, else PORTFOLIO_TICKERS."""
    if path is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "portfolio.txt")
    try:
        with open(path, encoding="utf-8") as fh:
            tickers = [ln.strip().upper() for ln in fh
                       if ln.strip() and not ln.lstrip().startswith("#")]
    except OSError:
        tickers = []
    return tickers or list(PORTFOLIO_TICKERS)


def sanitize(text, key=None):
    """Strip any token/key material from text before printing it."""
    out = str(text)
    if key:
        out = out.replace(key, "***")
    return re.sub(r"token=[^&\s\"']+", "token=***", out)


def parse_message(raw):
    """Normalize one Finnhub frame -> (kind, [trade, ...])."""
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return "other", []
    kind = msg.get("type") or "other"
    if kind != "trade":
        return kind, []
    trades = []
    for d in msg.get("data") or []:
        if d.get("s") and d.get("p") is not None:
            trades.append({"ticker": d["s"], "price": d["p"],
                           "volume": d.get("v"), "ts_ms": d.get("t")})
    return "trade", trades


class FinnhubRealtime:
    """Subscribe to portfolio tickers and keep the latest trade per ticker."""

    def __init__(self, tickers=None, api_key=None, on_trade=None):
        self.tickers = [t.strip().upper() for t in (tickers or load_portfolio()) if t.strip()]
        self._key = api_key if api_key is not None else os.environ.get("FINNHUB_API_KEY", "")
        self.on_trade = on_trade
        self.latest = {}
        self.trade_count = 0
        self.ping_count = 0
        self.connected = False
        self.subscribed = 0
        self.error = None

    def _connect_once(self, deadline):
        import websocket  # websocket-client; imported lazily for unit tests
        ws = websocket.create_connection(f"{WS_URL}?token={self._key}", timeout=10)
        try:
            self.connected = True
            for ticker in self.tickers:
                ws.send(json.dumps({"type": "subscribe", "symbol": ticker}))
                self.subscribed += 1
            ws.settimeout(5)
            while deadline is None or time.time() < deadline:
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    break
                kind, trades = parse_message(raw)
                if kind == "ping":
                    self.ping_count += 1
                elif kind == "error":
                    self.error = sanitize(raw, self._key)[:200]
                    break
                for trade in trades:
                    self.trade_count += 1
                    self.latest[trade["ticker"]] = trade
                    if self.on_trade:
                        self.on_trade(trade)
        finally:
            try:
                ws.close()
            except Exception:
                pass

    def run(self, seconds=None):
        """Run for `seconds` (one connection) or forever with reconnect backoff."""
        if not self._key:
            self.error = "FINNHUB_API_KEY is not set"
            return self.summary()
        if seconds is not None:
            try:
                self._connect_once(time.time() + seconds)
            except Exception as exc:  # never leak the token-bearing URL
                self.error = sanitize(f"{type(exc).__name__}: {exc}", self._key)[:200]
            return self.summary()
        backoff = 1
        while True:
            try:
                self._connect_once(None)
                backoff = 1
            except KeyboardInterrupt:
                break
            except Exception as exc:
                self.error = sanitize(f"{type(exc).__name__}: {exc}", self._key)[:200]
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)
        return self.summary()

    def summary(self):
        return {
            "source": "finnhub_ws",
            "at": datetime.now(timezone.utc).isoformat(),
            "connected": self.connected,
            "tickers": self.tickers,
            "subscribed": self.subscribed,
            "trade_count": self.trade_count,
            "ping_count": self.ping_count,
            "tickers_seen": sorted(self.latest),
            "latest": self.latest,
            "error": self.error,
        }


def test_connection(seconds=25, tickers=None):
    """Connection test for Actions. OK = connected + all subscribed + no error.

    trade_count may legitimately be 0 outside market hours (only pings
    arrive then); that is reported, not treated as a failure.
    """
    result = FinnhubRealtime(tickers=tickers).run(seconds=seconds)
    result["ok"] = bool(result["connected"] and not result["error"]
                        and result["subscribed"] == len(result["tickers"]))
    result["note"] = ("trades received" if result["trade_count"] else
                      "no trades in window (market may be closed); pings="
                      f"{result['ping_count']}")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Finnhub realtime websocket (portfolio)")
    ap.add_argument("--test", action="store_true", help="connection test, exit 0/1")
    ap.add_argument("--seconds", type=float, default=None,
                    help="run duration; default 25 with --test, else until Ctrl-C")
    ap.add_argument("--tickers", help="comma-separated override of the portfolio")
    ap.add_argument("--out", help="append each trade as JSONL to this path")
    args = ap.parse_args(argv)
    tickers = ([t.strip().upper() for t in args.tickers.split(",") if t.strip()]
               if args.tickers else None)
    if args.test:
        result = test_connection(seconds=args.seconds or 25, tickers=tickers)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1
    fh = open(args.out, "a", encoding="utf-8") if args.out else None

    def on_trade(trade):
        line = json.dumps(trade, ensure_ascii=False)
        print(line, flush=True)
        if fh:
            fh.write(line + "\n")
            fh.flush()

    try:
        result = FinnhubRealtime(tickers=tickers, on_trade=on_trade).run(seconds=args.seconds)
    finally:
        if fh:
            fh.close()
    print(json.dumps({k: result[k] for k in
                      ("connected", "subscribed", "trade_count", "ping_count", "error")},
                     ensure_ascii=False), file=sys.stderr)
    return 0 if result["connected"] and not result["error"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
