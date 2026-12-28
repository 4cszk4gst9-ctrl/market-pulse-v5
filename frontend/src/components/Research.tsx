import { useState, useEffect } from "react";
import * as api from "../api";
import type {
  ScenarioAnalyzeResponse,
  DiagnosticsResponse,
  FredSeriesDef,
} from "../types";
type Row = Record<string, unknown>;
type Page = "research" | "screen" | "scenario" | "sources" | "macro";
const fields = [
  "symbol",
  "quote_date",
  "price",
  "change_pct",
  "return_1m_pct",
  "market_cap",
  "ttm_revenue",
  "operating_margin_pct",
  "fcf_margin_pct",
  "roe_pct",
  "roic_pct",
  "net_debt_to_ebitda",
  "ev_to_revenue",
  "ev_to_ebitda",
  "pe_trailing",
  "p_to_fcf",
  "fcf_yield_pct",
  "currency",
  "as_of",
  "cap_basis",
  "financial_source",
  "error",
];
const metrics =
  "revenue gross_profit operating_income ebitda net_income diluted_eps operating_cash_flow capex free_cash_flow stock_based_compensation dividends_paid share_repurchases acquisitions cash_and_equivalents total_assets total_debt shareholders_equity".split(
    " ",
  );
const shocks = {
  equity_spy_pct: "SPY %",
  treasury_10y_bps: "10Y yield bp",
  usd_dxy_pct: "Dollar %",
  oil_pct: "WTI %",
  gold_pct: "GLD %",
  vix_pts: "VIX points",
  hyg_return_pct: "HYG %",
};
const label = (k: string) =>
  k.replaceAll("_", " ").replace(" pct", " %").toUpperCase();
const fmt = (v: unknown) =>
  typeof v === "number"
    ? v.toLocaleString("en-US", {
        maximumFractionDigits: 3,
        notation: Math.abs(v) >= 1e6 ? "compact" : "standard",
      })
    : typeof v === "string"
      ? v
      : "—";
function Table({ rows, keys }: { rows: Row[]; keys: string[] }) {
  return (
    <article>
      <table>
        <thead>
          <tr>
            {keys.map((k) => (
              <th key={k}>{label(k)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {keys.map((k) => (
                <td key={k}>{fmt(r[k])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </article>
  );
}
function Stats({ row }: { row: Row }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
      {Object.entries(row)
        .filter(([, v]) => typeof v === "number")
        .map(([k, v]) => (
          <div key={k}>
            <p className="text-xs">{label(k)}</p>
            <strong className="font-mono">{fmt(v)}</strong>
          </div>
        ))}
    </div>
  );
}
function Peers({ rows }: { rows: Row[] }) {
  const [sort, set] = useState("change_pct"),
    [floor, min] = useState("");
  const filtered = rows
    .filter(
      (r) =>
        !floor ||
        (typeof r[sort] === "number" && Number(r[sort]) >= Number(floor)),
    )
    .sort(
      (a, b) => Number(b[sort] ?? -Infinity) - Number(a[sort] ?? -Infinity),
    );
  return (
    <>
      <div className="flex gap-3 flex-wrap">
        <label>
          Rank high to low
          <select
            value={sort}
            onChange={(e) => {
              set(e.target.value);
              min("");
            }}
          >
            {fields.slice(2, fields.indexOf("currency")).map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Minimum, unscaled
          <input
            type="number"
            value={floor}
            onChange={(e) => min(e.target.value)}
          />
        </label>
      </div>
      <p>
        {filtered.length} of {rows.length} submitted companies · USD financials
        where available · Missing values are excluded when filtering.
      </p>
      <p>
        Prices use listing currency. Market cap estimates use the latest
        available ordinary share count. Provider revenue may be derived from
        gross profit plus cost of revenue.
      </p>
      {filtered.length === 0 ? (
        <p>No matches. Clear the minimum or try another metric.</p>
      ) : (
        <Table
          keys={fields.filter((k) => filtered.some((row) => row[k] != null))}
          rows={filtered}
        />
      )}
    </>
  );
}
export default function Research({
  page,
  series,
  open,
  compare,
}: {
  page: Page;
  series: FredSeriesDef[];
  open: () => void;
  compare: (s: string) => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [diag, setD] = useState<DiagnosticsResponse>(),
    [test, setT] = useState<ScenarioAnalyzeResponse>(),
    [peers, setP] = useState<Row[]>(),
    [company, setC] = useState<{
      overview: Row;
      financials: Row;
      valuation: Row;
      period: string;
    }>();
  useEffect(() => {
    if (page === "sources")
      api
        .fetchDiagnostics()
        .then(setD)
        .catch((e) => fail(e.message));
  }, [page]);
  return (
    <div className="lab">
      <h1>
        {
          {
            research: "Equity research",
            screen: "Peer screener",
            scenario: "Scenario analysis",
            sources: "Data connections",
            macro: "Macroeconomics",
          }[page]
        }
      </h1>
      {page === "sources" ? (
        <>
          <p>
            Server configuration only. Availability depends on each provider.
          </p>
          {diag && (
            <Table
              keys={["name", "status", "notes"]}
              rows={diag.integrations.map((d) => ({ ...d }))}
            />
          )}
        </>
      ) : page === "macro" ? (
        <>
          <div>
            <button onClick={open}>
              Open Treasury curve and economic indicators
            </button>
          </div>
          <History series={series} />
          <p>
            Select a series to compare with SPY. Public FRED files are used when
            the API is unavailable.
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {series.map((s) => (
              <button
                key={s.alias}
                className="text-left"
                onClick={() => compare("FRED:" + s.alias)}
              >
                <p>{s.category}</p>
                {s.name}
              </button>
            ))}
          </div>
        </>
      ) : (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget),
              target = String(f.get("target")).trim().toUpperCase(),
              period = String(f.get("period")) as
                "annual" | "quarterly" | "ttm";
            fail("");
            setBusy(true);
            setP(undefined);
            setC(undefined);
            setT(undefined);
            try {
              if (page === "screen") {
                const list = Array.from(
                  new Set(target.split(/[,\s]+/).filter(Boolean)),
                );
                if (!list.length || list.length > 10)
                  throw Error("Enter 1–10 unique tickers.");
                setP((await api.fetchResearchPeers(list)).peers as Row[]);
              } else if (page === "scenario") {
                setT(
                  await api.analyzeScenario({
                    target,
                    window: String(f.get("window")),
                    initial_capital: Number(f.get("capital")),
                    shocks: Object.fromEntries(
                      Object.keys(shocks).map((k) => [k, Number(f.get(k))]),
                    ),
                  }),
                );
              } else {
                const [overview, financials, valuation] = await Promise.all([
                  api.fetchResearchOverview(target).catch(()=>({symbol:target,name:"Quote unavailable"})),
                  api.fetchResearchFinancials(
                    target,
                    period,
                    String(f.get("cutoff") || ""),
                  ).catch(()=>({rows:[],degraded_reason:"Statement request failed. Retry or check Connections."})),
                  api.fetchResearchValuation(target).catch(()=>({multiples:{},cap_basis:"Valuation unavailable"})),
                ]);
                setC({ overview, financials, valuation, period });
              }
            } catch (e) {
              fail(e instanceof Error ? e.message : "Unable to load data");
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            {page === "screen"
              ? "Up to 10 tickers"
              : page === "scenario"
                ? "USD ticker, theme or basket"
                : "Ticker"}
            <input
              required
              name="target"
              defaultValue={
                page === "screen"
                  ? "CMCSA, DIS, NFLX"
                  : page === "scenario"
                    ? "THEME:SAAS"
                    : "CMCSA"
              }
            />
          </label>
          {page === "research" && (
            <label>
              Period
              <select name="period">
                <option value="annual">Annual</option>
                <option value="quarterly">Quarterly</option>
                <option value="ttm">TTM</option>
              </select>
            </label>
          )}
          {page === "research" && (
            <label>
              Statements filed through
              <input type="date" name="cutoff" />
            </label>
          )}
          {page === "scenario" && (
            <>
              <label>
                Capital USD
                <input
                  name="capital"
                  type="number"
                  required
                  min="1"
                  max="1000000000"
                  defaultValue="10000"
                />
              </label>
              <label>
                History
                <select name="window">
                  <option>3Y</option>
                  <option>1Y</option>
                  <option>5Y</option>
                </select>
              </label>
              {Object.entries(shocks).map(([k, v]) => (
                <label key={k}>
                  {v}
                  <input
                    className="w-28"
                    name={k}
                    type="number"
                    step="any"
                    defaultValue={k === "equity_spy_pct" ? -5 : 0}
                  />
                </label>
              ))}
            </>
          )}
          <button disabled={busy} type="submit">
            {busy
              ? "Loading…"
              : page === "scenario"
                ? "Run stress test"
                : page === "screen"
                  ? "Screen peers"
                  : "Load company"}
          </button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      {peers && <Peers rows={peers} />}
      {company && (
        <>
          <article>
            <h2>
              {fmt(company.overview.name)} · {fmt(company.overview.symbol)} ·{" "}
              {fmt(company.overview.currency)} {fmt(company.overview.price)}
            </h2>
            <p>
              {fmt((company.overview.provenance as Row)?.source)} · Quote date{" "}
              {fmt((company.overview.provenance as Row)?.observation_date)}
            </p>
            <button onClick={() => compare(String(company.overview.symbol))}>
              Compare with SPY
            </button>
          </article>
          <Filings symbol={String(company.overview.symbol)} />
          <h2>
            {company.financials.source === "yahoo_timeseries"
              ? "Yahoo Finance statements"
              : "SEC statements"}{" "}
            · {company.period} · USD except per-share data
          </h2>
          <p>
            {company.financials.source === "yahoo_timeseries"
              ? "Provider fallback. Revenue may be derived from gross profit plus cost of revenue. Data through "
              : "Statements reflect filings through "}
            {String(company.financials.filed_by || "the latest available date")}
            . Quotes, valuation and filing links remain current. A dash
            indicates unavailable data.
          </p>
          {(company.financials.rows as Row[])?.length ? (
            <article>
              <table>
                <thead>
                  <tr>
                    <th>Period ending</th>
                    {[...(company.financials.rows as Row[])]
                      .reverse()
                      .map((r) => (
                        <th key={String(r.period_end)}>{fmt(r.period_end)}</th>
                      ))}
                  </tr>
                </thead>
                <tbody>
                  {["filed", ...metrics].map((k) => (
                    <tr key={k}>
                      <th>{label(k)}</th>
                      {[...(company.financials.rows as Row[])]
                        .reverse()
                        .map((r) => (
                          <td key={String(r.period_end)}>{fmt(r[k])}</td>
                        ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </article>
          ) : (
            <p>
              {String(
                company.financials.degraded_reason ||
                  "No supported USD statements returned. Check SEC configuration and issuer coverage.",
              )}
            </p>
          )}
          {company.financials.ratios != null && (
            <article>
              <h2>Latest period ratios</h2>
              <Stats row={company.financials.ratios as Row} />
            </article>
          )}
          <article>
            <h2>Valuation · trailing 12 months</h2>
            <p>
              Market cap · {fmt(company.valuation.cap_basis)} · TTM source{" "}
              {fmt(company.valuation.origin)}
            </p>
            {(company.valuation.multiples as Row).market_cap == null && (
              <p>
                Valuation requires a verified USD market cap or recent share
                count and quote.
              </p>
            )}
            <Stats row={company.valuation.multiples as Row} />
            <p>
              Financial period ending{" "}
              {fmt((company.valuation.multiples as Row).financials_as_of)}
            </p>
          </article>
        </>
      )}
      {test && (
        <>
          <article>
            <h2>
              {test.target.label} · {test.window}
            </h2>
            <p>{test.reason || "Estimated one-day impact"}</p>
            {test.status === "ok" && (
              <>
                <strong className="text-2xl">
                  {fmt(test.estimated_impact_pct)}% · USD{" "}
                  {fmt(test.estimated_impact_usd)}
                </strong>
                <p>
                  Approximate 95% range{" "}
                  {fmt(test.uncertainty_range_pct?.low_95)}% to{" "}
                  {fmt(test.uncertainty_range_pct?.high_95)}% ·{" "}
                  {test.sample_size} observations · Adjusted R²{" "}
                  {fmt(test.adj_r_squared)}
                </p>
              </>
            )}
            <p>{test.disclosure}</p>
            {test.limitations?.map((l) => (
              <p key={l}>{l}</p>
            ))}
          </article>
          {test.factors.length > 0 && (
            <Table
              rows={test.factors.map((x) => ({ ...x }))}
              keys={[
                "label",
                "unit",
                "shock",
                "beta",
                "t_stat",
                "impact_pct",
                "impact_usd",
              ]}
            />
          )}
        </>
      )}
    </div>
  );
}

function History({ series }: { series: FredSeriesDef[] }) {
  const [data, set] =
    useState<Awaited<ReturnType<typeof api.fetchMacroHistory>>>();
  const [pending, busy] = useState(false);
  return (
    <article>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          busy(true);
          set(undefined);
          try {
            set(
              await api.fetchMacroHistory(
                String(new FormData(e.currentTarget).get("series")),
              ),
            );
          } catch {
            set({ observations: [], degraded_reason: "History unavailable" });
          } finally {
            busy(false);
          }
        }}
      >
        <label>
          Recent observations · latest 12 in the past year
          <select
            name="series"
            disabled={pending}
            onChange={() => set(undefined)}
          >
            {series.map((s) => (
              <option key={s.alias} value={s.alias}>
                {s.name} ({s.display_unit})
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={pending || !series.length}>
          Load history
        </button>
      </form>
      {data?.source && <p>Source · {data.source}</p>}
      {data &&
        (data.observations.length ? (
          <Table
            keys={["date", "value"]}
            rows={data.observations.slice(-12).reverse()}
          />
        ) : (
          <p>{data.degraded_reason || "No observations"}</p>
        ))}
    </article>
  );
}
function Filings({ symbol }: { symbol: string }) {
  const [result, set] =
    useState<Awaited<ReturnType<typeof api.fetchEdgarCompany>>>();
  const [error, fail] = useState(false);
  return (
    <article>
      <button
        onClick={() =>
          api
            .fetchEdgarCompany(symbol)
            .then(set)
            .catch(() => fail(true))
        }
      >
        View SEC filings
      </button>
      {error && <p>Filings unavailable</p>}
      {result &&
        (result.filings?.length ? (
          result.filings.map((f, i) => (
            <p key={i}>
              <a
                className="text-blue-300 underline"
                href={f.link}
                target="_blank"
                rel="noreferrer"
              >
                {f.filing_date} · {f.form} · {f.description}
              </a>
            </p>
          ))
        ) : (
          <p>
            {result.degraded_reason || "No filings returned"}{" "}
            <a
              className="underline"
              href={
                "https://www.sec.gov/edgar/browse/?CIK=" +
                encodeURIComponent(symbol)
              }
              target="_blank"
              rel="noreferrer"
            >
              Find {symbol} on SEC.gov
            </a>
          </p>
        ))}
    </article>
  );
}
