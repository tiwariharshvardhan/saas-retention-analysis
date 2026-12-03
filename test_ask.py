"""Offline checks for ask.py (no GCP needed): python test_ask.py"""
import pandas as pd

from ask import ChartSpec, RateLimiter, make_figure

limiter = RateLimiter(2, 60)
assert limiter.allow("a", now=0) and limiter.allow("a", now=1)
assert not limiter.allow("a", now=2)           # third call inside the window
assert limiter.allow("b", now=2)               # other visitors unaffected
assert limiter.allow("a", now=61)              # first hit has expired

df = pd.DataFrame({"region": ["EMEA", "AMER"], "revenue": [10.0, 20.0]})
spec = dict(sql="", title="t", x="region", y="revenue")
assert make_figure(ChartSpec(chart="bar", **spec), df) is not None
assert make_figure(ChartSpec(chart="pie", **spec), df) is not None
assert make_figure(ChartSpec(chart="table", **spec), df) is None
assert make_figure(ChartSpec(chart="bar", **{**spec, "y": "nope"}), df) is None  # bad column → table
assert make_figure(ChartSpec(chart="line", **spec), df.iloc[:0]) is None        # empty → table
print("ok")
