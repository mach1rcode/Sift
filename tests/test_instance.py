"""Check the XBRL instance parser on a small sample."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import sources  # noqa: E402

XML = b"""<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
 xmlns:dei="http://xbrl.sec.gov/dei/2025" xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
 <xbrli:context id="q3"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="ytd"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2026-01-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="bs"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:context id="sub"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier>
  <xbrli:segment><xbrldi:explicitMember dimension="dei:LegalEntityAxis">x:SubMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="clsA"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier>
  <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">us-gaap:CommonClassAMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:context id="clsB"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">1</xbrli:identifier>
  <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">us-gaap:CommonClassBMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity>
  <xbrli:period><xbrli:instant>2026-10-20</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:unit id="sh"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
 <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
 <xbrli:unit id="eps"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unitNumerator>
  <xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
 <dei:DocumentFiscalYearFocus contextRef="ytd">2026</dei:DocumentFiscalYearFocus>
 <dei:DocumentFiscalPeriodFocus contextRef="ytd">Q3</dei:DocumentFiscalPeriodFocus>
 <us-gaap:Revenues contextRef="q3" unitRef="usd" decimals="-6">8000000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="ytd" unitRef="usd" decimals="-6">23000000000</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="sub" unitRef="usd" decimals="-6">5000000000</us-gaap:Revenues>
 <us-gaap:EarningsPerShareDiluted contextRef="q3" unitRef="eps" decimals="2">1.25</us-gaap:EarningsPerShareDiluted>
 <us-gaap:Assets contextRef="bs" unitRef="usd" decimals="-6">190000000000</us-gaap:Assets>
 <us-gaap:NetIncomeLoss contextRef="q3" unitRef="usd" xsi:nil="true"/>
 <dei:EntityCommonStockSharesOutstanding contextRef="clsA" unitRef="sh" decimals="0">540000</dei:EntityCommonStockSharesOutstanding>
 <dei:EntityCommonStockSharesOutstanding contextRef="clsB" unitRef="sh" decimals="0">1340000000</dei:EntityCommonStockSharesOutstanding>
 <us-gaap:SomethingElseEntirely contextRef="q3" unitRef="usd">1</us-gaap:SomethingElseEntirely>
</xbrli:xbrl>"""

cf = sources.parse_instance(XML, dict(accn="0000001-26-000001", form="10-Q", filed="2026-11-05"))
g = cf["facts"]["us-gaap"]
rev = sorted((r.get("start"), r["end"], r["val"]) for r in g["Revenues"]["units"]["USD"])
assert rev == [("2026-01-01", "2026-09-30", 23e9), ("2026-07-01", "2026-09-30", 8e9)], rev
assert g["EarningsPerShareDiluted"]["units"]["USD/shares"][0]["val"] == 1.25
assert g["Assets"]["units"]["USD"][0] == dict(end="2026-09-30", val=190e9, accn="0000001-26-000001", fy=2026, fp="Q3", form="10-Q", filed="2026-11-05")
assert "NetIncomeLoss" not in g and "SomethingElseEntirely" not in g
cs = sorted((c["member"], c["val"]) for c in cf["class_shares"])
assert cs == [("CommonClassAMember", 540000.0), ("CommonClassBMember", 1.34e9)], cs
# BlackRock lists the "fully diluted" sum of its two classes as a third row: do not count it
rows = [dict(member="CommonStockMember", val=154423421.0), dict(member="FullyDilutedSharesMember", val=162030348.0),
        dict(member="ExchangeableUnitsMember", val=7606927.0)]
assert sum(x["val"] for x in sources.drop_totals(rows)) == 162030348
abc = [dict(member=m, val=v) for m, v in (("A", 5.8e9), ("B", 0.85e9), ("C", 5.4e9))]
assert sources.drop_totals(abc) == abc
print("instance parser checks passed")
