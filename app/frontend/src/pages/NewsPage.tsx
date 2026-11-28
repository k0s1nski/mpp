import { useEffect, useState, type FormEvent } from "react";
import { errorMessage, request, type NewsReport, type NewsReports, type Position, type SearchArticle } from "../api";
import ArticleList from "../components/ArticleList";
import { longDay, shiftDay, today } from "../format";
import { routeHref } from "../router";

export default function NewsPage({ positions }: { positions: Position[] }) {
  const [day, setDay] = useState(today());
  const [reports, setReports] = useState<NewsReports | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setReports(null);
    setError("");
    request<NewsReports>(`/api/news/reports/${day}`)
      .then((data) => { if (!cancelled) setReports(data); })
      .catch((failure) => { if (!cancelled) setError(errorMessage(failure, "News reports could not be loaded.")); });
    return () => { cancelled = true; };
  }, [day]);

  const stockIds = new Set(positions.map((position) => String(position.stock_id)));
  const articleTotal = (list: NewsReport[] = []) => list.reduce((sum, report) => sum + report.articles.length, 0);

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>News</h1>
          <p className="subtitle">Articles collected for your holdings and their industries, one day at a time.</p>
        </div>
        <div className="day-picker" role="group" aria-label="Choose a day">
          <button className="icon-button" onClick={() => setDay(shiftDay(day, -1))} aria-label="Previous day">‹</button>
          <label className="sr-only" htmlFor="news-day">Report day</label>
          <input id="news-day" type="date" value={day} max={today()} onChange={(event) => event.target.value && setDay(event.target.value)} />
          <button className="icon-button" onClick={() => setDay(shiftDay(day, 1))} disabled={day >= today()} aria-label="Next day">›</button>
          {day !== today() && <button className="button button-quiet button-small" onClick={() => setDay(today())}>Today</button>}
        </div>
      </section>

      <p className="report-day">{longDay(day)}</p>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}

      <section className="news-columns">
        <ReportColumn
          title="Your holdings"
          titleId="stock-reports-title"
          reports={reports?.stock_reports}
          loading={!reports && !error}
          articleCount={articleTotal(reports?.stock_reports)}
          empty="No holding reports were collected for this day. News is gathered by the collection and stock update runs on the Data page."
          linkFor={(report) => (stockIds.has(report.scope_key) ? routeHref({ page: "holding", stockId: Number(report.scope_key) }) : null)}
        />
        <ReportColumn
          title="Industries"
          titleId="industry-reports-title"
          reports={reports?.industry_reports}
          loading={!reports && !error}
          articleCount={articleTotal(reports?.industry_reports)}
          empty="No industry reports for this day. Assign industries to your stocks to follow their sector news."
          linkFor={() => null}
        />
      </section>

      <NewsSearch />
    </>
  );
}

type ReportColumnProps = {
  title: string;
  titleId: string;
  reports: NewsReport[] | undefined;
  loading: boolean;
  articleCount: number;
  empty: string;
  linkFor: (report: NewsReport) => string | null;
};

function ReportColumn({ title, titleId, reports, loading, articleCount, empty, linkFor }: ReportColumnProps) {
  return (
    <section className="panel" aria-labelledby={titleId}>
      <div className="panel-heading">
        <h2 id={titleId}>{title}</h2>
        {reports && <span className="panel-note">{articleCount} {articleCount === 1 ? "article" : "articles"}</span>}
      </div>
      {loading ? <div className="chart-empty">Loading reports…</div>
        : !reports?.length ? <div className="chart-empty">{empty}</div>
        : reports.map((report) => {
          const link = linkFor(report);
          return (
            <article className="report" key={report.scope_key} aria-label={report.scope_label}>
              <header className="report-heading">
                <h3>{link ? <a href={link}>{report.scope_label}</a> : report.scope_label}</h3>
                {report.status !== "complete" && <span className="status-pill warn">{report.status}</span>}
              </header>
              {report.articles.length ? <ArticleList articles={report.articles} /> : <p className="muted-line">No articles found.</p>}
            </article>
          );
        })}
    </section>
  );
}

function NewsSearch() {
  const [query, setQuery] = useState("");
  const [from, setFrom] = useState(shiftDay(today(), -7));
  const [to, setTo] = useState(today());
  const [results, setResults] = useState<SearchArticle[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError("");
    try {
      const params = new URLSearchParams({ query: query.trim(), published_after: from, published_before: to, limit: "20" });
      const data = await request<{ articles: SearchArticle[] }>(`/api/news/search?${params}`);
      setResults(data.articles);
    } catch (failure) {
      setResults(null);
      setError(errorMessage(failure, "The search failed."));
    } finally {
      setSearching(false);
    }
  }

  return (
    <section className="panel search-panel" aria-labelledby="news-search-title">
      <div className="panel-heading">
        <div>
          <h2 id="news-search-title">Search all news</h2>
          <p className="panel-note">Uses the general news tool assigned in Settings. Results are not saved.</p>
        </div>
      </div>
      <form className="search-form" onSubmit={(event) => void search(event)} role="search">
        <label className="grow">Search for<input type="search" required maxLength={200} placeholder="e.g. ECB interest rates" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <label>From<input type="date" value={from} max={to} onChange={(event) => setFrom(event.target.value)} /></label>
        <label>To<input type="date" value={to} min={from} max={today()} onChange={(event) => setTo(event.target.value)} /></label>
        <button className="button button-primary" disabled={searching}>{searching ? "Searching…" : "Search"}</button>
      </form>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {results && (results.length ? <ArticleList articles={results} /> : <div className="chart-empty">No articles match this search in that period.</div>)}
    </section>
  );
}
