import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import company_profile as cp  # noqa: E402


def test_known_companies_have_brands():
    for sym, brand in [("RADICO", "Magic Moments"), ("EMAMILTD", "Zandu"), ("VBL", "Pepsi"),
                       ("REDINGTON", "Apple"), ("BUILDPRO", "tiles")]:
        c = cp.explain(sym)
        assert c["source"] == "known" and brand in c["brands"], sym


def test_known_symbols_are_mostly_listed():
    syms = set(pd.read_csv(Path(cp.__file__).with_name("nse_equity_list.csv")).symbol)
    missing = [s for s in cp.KNOWN if s not in syms]
    assert len(missing) <= 5, missing


def test_every_other_company_gets_a_plain_line():
    c = cp.explain("ABCXYZ", "Abc Chemicals Limited", industry="Specialty Chemicals",
                   brief="Incorporated in 1990, Abc Chemicals Ltd is primarily engaged in the business of "
                         "manufacturing and marketing of APIs. It has two plants.",
                   key_points=["History: Since 1990. [1] Brand Portfolio: Owns the Zap brand of cleaners. [2]"])
    assert c["what"].startswith("Abc Chemicals makes special chemicals")
    assert "making and selling medicine ingredients" in c["note"]
    assert "Zap" in c["brands"]


def test_nothing_known_returns_empty():
    assert cp.explain("NOPE") == {}


def test_industry_map_covers_app_industries():
    res = Path(cp.__file__).with_name("results") / "latest.csv"
    if res.exists():
        inds = set(pd.read_csv(res).industry.dropna())
        assert not (inds - set(cp.INDUSTRY_PLAIN))
