import { useEffect, useState } from "react";
import type { AppState } from "../App";
import { errorMessage, request, type NewsArticle } from "../api";
import ArticleList from "../components/ArticleList";

export default function NewsPage({ instruments, portfolio, version, setError }: AppState) {
  const [instrumentId, setInstrumentId] = useState("");
  const [articles, setArticles] = useState<NewsArticle[] | null>(null);
  const held = new Set((portfolio?.positions ?? []).map((position) => position.instrument_id));
  const choices = instruments.filter((item) => held.has(item.id));

  useEffect(() => {
    setArticles(null);
    request<NewsArticle[]>(`/api/news${instrumentId ? `?instrument_id=${instrumentId}` : ""}`)
      .then(setArticles)
      .catch((failure) => { setArticles([]); setError(errorMessage(failure, "Les actualités n'ont pas pu être chargées.")); });
  }, [instrumentId, version, setError]);

  // Newest first, so a holding's place is that of its latest article.
  const symbols = [...new Set((articles ?? []).map((article) => article.symbol))];
  const grouped = !instrumentId && symbols.length > 1;

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Actualités</h1>
          <p className="subtitle">Articles des 7 derniers jours sur vos valeurs, du plus récent au plus ancien.</p>
        </div>
        <div className="inline-filter">
          <label htmlFor="news-instrument">Valeur</label>
          <select id="news-instrument" value={instrumentId} onChange={(event) => setInstrumentId(event.target.value)}>
            <option value="">Toutes</option>
            {choices.map((item) => <option key={item.id} value={item.id}>{item.symbol} · {item.name}</option>)}
          </select>
        </div>
      </section>
      <section className="panel" aria-labelledby="articles-title">
        <div className="panel-heading"><h2 id="articles-title">Articles</h2></div>
        {articles === null ? <p className="muted-line">Chargement…</p> : grouped ? symbols.map((symbol) => (
          <div className="news-group" key={symbol}>
            <h3>{instruments.find((item) => item.symbol === symbol)?.name ?? symbol}</h3>
            <ArticleList articles={articles.filter((article) => article.symbol === symbol)} empty="" />
          </div>
        )) : <ArticleList articles={articles} empty="Aucun article pertinent cette semaine." />}
      </section>
    </>
  );
}
