# QuantConnect LEAN port of Model Ayin breakout rule (ayin/backtest.py).
# Same rule: score>=80 (breakout>prior20high*1.005:35, vol>=1.5x:25/1.2x:10,
# price>SMA20>SMA50:20, RSI55-75:20), price>=5, $-vol>=20M, risk=max(2*ATR,2%),
# risk/price<=8% rechecked at entry, entry next session, stop=entry-risk,
# target=entry+2R, horizon 20 sessions, 1% risk, sector cap 30% (notional
# capped, risk scaled), max 10 positions, 15% drawdown kill, ~0.1% cost/side.
# Differences vs local backtest: LEAN point-in-time universe/fundamentals and
# fills/fees; daily bars => stop/target are resting orders (gap fills at open),
# ambiguous same-day stop+target resolved by LEAN order sequence, not stop-first.
# NOT run yet: no QuantConnect signup/payment made. Paste into a QC project
# (Free plan: limited backtests) or run locally with LEAN CLI/Docker.
from AlgorithmImports import *

TICKERS = ["AAPL", "MSFT", "NVDA"]  # edit / replace with universe selection
SECTORS = {"AAPL": "Technology", "MSFT": "Technology", "NVDA": "Technology"}

class ModelAyinBreakout(QCAlgorithm):
    def Initialize(self):
        self.SetStartDate(2021, 1, 1); self.SetEndDate(2026, 12, 31)
        self.SetCash(100000)
        self.pending, self.pos, self.peak, self.killed = {}, {}, 100000.0, False
        self.symbols = {}
        for t in TICKERS:
            s = self.AddEquity(t, Resolution.Daily).Symbol
            self.symbols[t] = s
            self.SetSecurityInitializer(lambda sec: sec.SetFeeModel(
                ConstantFeeModel(0)))
        self.SetWarmUp(260, Resolution.Daily)

    def _history(self, symbol):
        h = self.History(symbol, 260, Resolution.Daily)
        if h.empty: return None
        h = h.reset_index(level=0, drop=True)
        return h

    def _signal(self, h):
        c, v = h["close"], h["volume"]
        price = float(c.iloc[-1])
        if price < 5 or float((c.tail(20) * v.tail(20)).mean()) < 20e6: return None
        prior_high = float(h["high"].iloc[-21:-1].max())
        vr = float(v.iloc[-1] / v.iloc[-21:-1].mean())
        sma20, sma50 = float(c.tail(20).mean()), float(c.tail(50).mean())
        d = c.diff(); gain = d.clip(lower=0).tail(14).mean()
        loss = (-d.clip(upper=0)).tail(14).mean()
        rsi = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
        tr = (h["high"] - h["low"]).combine(
            (h["high"] - c.shift()).abs(), max).combine(
            (h["low"] - c.shift()).abs(), max)
        atr = float(tr.tail(14).mean())
        score = ((35 if price > prior_high * 1.005 else 0)
                 + (25 if vr >= 1.5 else 10 if vr >= 1.2 else 0)
                 + (20 if price > sma20 > sma50 else 0)
                 + (20 if 55 <= rsi <= 75 else 0))
        risk = max(2 * atr, 0.02 * price)
        if score < 80 or atr <= 0 or risk / price > 0.08: return None
        return risk

    def OnData(self, data):
        if self.IsWarmingUp: return
        equity = float(self.Portfolio.TotalPortfolioValue)
        self.peak = max(self.peak, equity)
        if self.peak and (self.peak - equity) / self.peak >= 0.15:
            self.killed = True
        # Execute yesterday's signals at today's session (next-open intent).
        for t, risk in list(self.pending.items()):
            del self.pending[t]
            s = self.symbols[t]
            if self.killed or self.Portfolio[s].Invested: continue
            if len([p for p in self.pos.values()]) >= 10: continue
            entry = float(self.Securities[s].Open or self.Securities[s].Price)
            if entry <= 0 or risk / entry > 0.08: continue
            sector = SECTORS.get(t, f"UNKNOWN:{t}")
            sector_used = sum(p["notional"] for p in self.pos.values()
                              if p["sector"] == sector)
            desired = 0.01 * equity / (risk / entry)
            notional = min(desired, 0.30 * equity - sector_used,
                           float(self.Portfolio.Cash))
            if notional < 0.01 * equity: continue
            qty = int(notional // entry)
            if qty <= 0: continue
            self.MarketOrder(s, qty)
            self.StopMarketOrder(s, -qty, entry - risk)
            self.LimitOrder(s, -qty, entry + 2 * risk)
            self.pos[t] = {"sector": sector, "notional": qty * entry,
                           "entry": entry, "risk": risk, "days": 0}
        # Horizon exit + new signals at close.
        for t, s in self.symbols.items():
            if t in self.pos:
                if not self.Portfolio[s].Invested:
                    del self.pos[t]; continue
                self.pos[t]["days"] += 1
                if self.pos[t]["days"] >= 20:
                    self.Transactions.CancelOpenOrders(s)
                    self.Liquidate(s); del self.pos[t]
                continue
            if t in self.pending or self.killed: continue
            h = self._history(s)
            if h is None or len(h) < 220: continue
            risk = self._signal(h)
            if risk: self.pending[t] = risk
