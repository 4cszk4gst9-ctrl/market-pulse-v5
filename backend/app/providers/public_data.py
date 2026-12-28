"""Optional public feeds. Never send application credentials to these URLs."""
import csv
import io
import math
from datetime import date, datetime, timezone
from .edgar_client import _build_ttm_row

def parse_csv(text, meta):
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    header = next(rows, [])
    if len(header)!=2 or header[1]!=meta["fred_id"]:
        return []
    points = {}
    for row in rows:
        if len(row)!=2:
            continue
        try:
            dt, value = date.fromisoformat(row[0]), float(row[1])
        except ValueError:
            continue
        if math.isfinite(value):
            points[dt]=value
    result=[]
    prev=None
    for dt, value in sorted(points.items()):
        base=prev
        prev=value
        if meta["units"]=="pc1":
            try:
                base=points.get(dt.replace(year=dt.year-1))
            except ValueError:
                continue
        if meta["units"] in ("pc1","pch"):
            if not base:
                continue
            value=(value/base-1)*100
        elif meta["units"]=="chg":
            if base is None:
                continue
            value-=base
        result.append({"date":dt.isoformat(),"value":str(value)})
    return result

FIELDS = dict(OrdinarySharesNumber="ordinary_shares",CostOfRevenue="cost_of_revenue",OperatingRevenue="operating_revenue",TotalRevenue="revenue",GrossProfit="gross_profit",OperatingIncome="operating_income",
    EBITDA="ebitda",NetIncome="net_income",DilutedEPS="diluted_eps",OperatingCashFlow="operating_cash_flow",
    CapitalExpenditure="capex",FreeCashFlow="free_cash_flow",TotalDebt="total_debt",
    CashAndCashEquivalents="cash_and_equivalents",StockholdersEquity="shareholders_equity",
    TotalAssets="total_assets",StockBasedCompensation="stock_based_compensation")

def parse_statements(payload):
    result={}
    for period in ("annual","quarterly"):
        rows={}
        for block in ((payload.get("timeseries") or {}).get("result") or []):
            for tag,key in FIELDS.items():
                for item in block.get(period+tag) or []:
                    if not item or item.get("currencyCode")!="USD":
                        continue
                    try:
                        end=date.fromisoformat(item["asOfDate"]).isoformat()
                        value=float(item["reportedValue"]["raw"])
                    except (ValueError,TypeError,KeyError):
                        continue
                    if math.isfinite(value):
                        rows.setdefault(end,{"period_end":end})[key]=abs(value) if key=="capex" else value
        for row in rows.values():
            if "revenue" not in row and "gross_profit" in row and "cost_of_revenue" in row:
                implied=row["gross_profit"]+row["cost_of_revenue"]
                if math.isclose(implied,row.get("operating_revenue",implied),rel_tol=1e-5):
                    row["revenue"]=implied
                    row["revenue_basis"]="gross profit plus cost of revenue"
        result[period]=[r for _,r in sorted(rows.items()) if "revenue" in r or "net_income" in r]
    q=result["quarterly"]
    ends=[date.fromisoformat(r["period_end"]) for r in q[-4:]]
    result["ttm"]=_build_ttm_row(q) if len(ends)==4 and all(70<=(b-a).days<=110 for a,b in zip(ends,ends[1:])) else None
    return result

async def statements(http,symbol):
    names=",".join(p+k for p in ("annual","quarterly") for k in FIELDS)
    now=int(datetime.now(timezone.utc).timestamp())
    url="https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"+symbol
    status,data=await http.get_json(url,params=dict(symbol=symbol,type=names,period1=now-6*366*86400,period2=now),timeout=6)
    return parse_statements(data) if status==200 and isinstance(data,dict) else {}
