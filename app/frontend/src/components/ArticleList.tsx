import type { NewsArticle } from "../api";
import { dateTime } from "../format";

/** Only http(s) links are rendered; anything else (javascript:, data:) shows as plain text. */
function safeUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

export default function ArticleList({ articles, empty }: { articles: NewsArticle[]; empty: string }) {
  if (articles.length === 0) return <p className="muted-line">{empty}</p>;
  return (
    <ul className="article-list">
      {articles.map((article) => {
        const href = safeUrl(article.url);
        return (
          <li className="article" key={article.id}>
            {href ? <a className="article-title" href={href} target="_blank" rel="noopener noreferrer">{article.title}</a>
              : <span className="article-title">{article.title}</span>}
            <small className="article-meta">{[article.symbol, article.source, dateTime(article.published_at)].filter(Boolean).join(" · ")}</small>
          </li>
        );
      })}
    </ul>
  );
}
