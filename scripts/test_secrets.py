"""Test presence of the 8 API secrets + one minimal API call per source.
Never prints keys, full URLs, or response bodies.
Exit code 1 if any source fails (all 8 are still checked).
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

TIMEOUT = 20
UA = {"User-Agent": "ModelAyin-secret-check/1.0", "Accept": "application/json"}

def call(url, headers=None):
	req = urllib.request.Request(url, headers={**UA, **(headers or {})})
	try:
		with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
			try:
				return r.status, json.loads(r.read(2000000)), None
			except Exception:
				return r.status, None, "non_json_response"
	except urllib.error.HTTPError as e:
		return e.code, None, None
	except Exception as e:
		return None, None, type(e).__name__

def q(p):
	return urllib.parse.urlencode(p)

CHECKS = [
	("Alpha Vantage", "ALPHAVANTAGE_API_KEY",
	 lambda k: ("https://www.alphavantage.co/query?" + q({"function": "GLOBAL_QUOTE", "symbol": "AAPL", "apikey": k}), None),
	 lambda d: isinstance(d, dict) and bool((d.get("Global Quote") or {}).get("05. price"))),
	("Finnhub", "FINNHUB_API_KEY",
	 lambda k: ("https://finnhub.io/api/v1/quote?symbol=AAPL", {"X-Finnhub-Token": k}),
	 lambda d: isinstance(d, dict) and bool(d.get("c"))),
	("FMP", "FMP_API_KEY",
	 lambda k: ("https://financialmodelingprep.com/stable/quote?" + q({"symbol": "AAPL", "apikey": k}), None),
	 lambda d: isinstance(d, list) and bool(d) and d[0].get("price") is not None),
	("FRED", "FRED_API_KEY",
	 lambda k: ("https://api.stlouisfed.org/fred/series/observations?" + q({"series_id": "DGS10", "api_key": k, "file_type": "json", "sort_order": "desc", "limit": 5}), None),
	 lambda d: isinstance(d, dict) and any(o.get("value") not in (None, ".") for o in d.get("observations") or [])),
	("Massive", "MASSIVE_API_KEY",
	 lambda k: ("https://api.massive.com/v2/aggs/ticker/AAPL/prev?adjusted=true", {"Authorization": "Bearer " + k}),
	 lambda d: isinstance(d, dict) and bool(d.get("results")) and d["results"][0].get("c") is not None),
	("Tiingo", "TIINGO_API_KEY",
	 lambda k: ("https://api.tiingo.com/tiingo/daily/AAPL/prices?startDate=2026-12-01", {"Authorization": "Token " + k}),
	 lambda d: isinstance(d, list) and bool(d) and d[-1].get("close") is not None),
	("Tradytics", "TRADYTICS_API_KEY",
	 lambda k: ("https://tradytics.com/api/public/v1/options/exposure?" + q({"symbol": "SPX", "apiKey": k}), None),
	 lambda d: isinstance(d, (dict, list)) and bool(d) and not (isinstance(d, dict) and d.get("error"))),
	("Twelve Data", "TWELVEDATA_API_KEY",
	 lambda k: ("https://api.twelvedata.com/price?symbol=AAPL", {"Authorization": "apikey " + k}),
	 lambda d: isinstance(d, dict) and d.get("price") is not None and d.get("status") != "error"),
]

def main():
	rows = []
	for source, env, build, valid in CHECKS:
		key = os.environ.get(env, "").strip()
		if not key:
			rows.append((source, env, "no", "-", "FAIL", "secret_missing_or_empty"))
			continue
		url, headers = build(key)
		status, data, err = call(url, headers)
		if err:
			detail = err
		elif status != 200:
			detail = "http_error"
		elif isinstance(data, dict) and (data.get("Note") or data.get("Information")):
			detail = "rate_limited_or_plan_notice"
		elif valid(data):
			rows.append((source, env, "yes", str(status), "PASS", "ok"))
			continue
		else:
			detail = "empty_or_unexpected_payload"
		rows.append((source, env, "yes", str(status or "-"), "FAIL", detail))
	header = ("Source", "Secret", "Present", "HTTP", "Result", "Detail")
	lines = [" | ".join(header), " | ".join(["---"] * len(header))]
	lines += [" | ".join(r) for r in rows]
	passed = sum(1 for r in rows if r[4] == "PASS")
	lines.append("")
	lines.append("%d/%d PASS" % (passed, len(rows)))
	sys.stdout.write("\n".join(lines) + "\n")
	summary = os.environ.get("GITHUB_STEP_SUMMARY")
	if summary:
		with open(summary, "a", encoding="utf-8") as f:
			f.write("## Secret check (8 sources)\n\n| " + " | ".join(header) + " |\n")
			f.write("|" + "---|" * len(header) + "\n")
			for r in rows:
				f.write("| " + " | ".join(r) + " |\n")
			f.write("\n**%d/%d PASS** - keys are never printed.\n" % (passed, len(rows)))
	return 0 if passed == len(rows) else 1

if __name__ == "__main__":
	sys.exit(main())
