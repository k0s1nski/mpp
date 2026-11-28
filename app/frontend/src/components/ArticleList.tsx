import type { ReportArticle, SearchArticle } from "../api";
import { dateTime } from "../format";

type Article = (ReportArticle | SearchArticle) & { sentiment_score?: number | null };

function sentiment(score: number | null | undefined): { label: string; tone: string } | null {
  if (score === null || score === undefined || !Number.isFinite(score)) return null;
  if (score >= 0.15) return { label: "Positive", tone: "positive" };
  if (score <= -0.15) return { label: "Negative", tone: "negative" };
  return { label: "Neutral", tone: "neutral" };
}

/** Only follow http(s) links coming from providers. */
function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

export default function ArticleList({ articles }: { articles: Article[] }) {
  return (
    <ul className="article-list">
      {articles.map((article, index) => {
        const url = safeUrl(article.url);
        const tone = sentiment(article.sentiment_score);
        const meta = [article.source, dateTime(article.published_at)].filter(Boolean);
        return (
          <li key={`${article.id ?? index}-${article.title}`} className="article">
            <div className="article-meta">
              {meta.map((item) => <span key={item}>{item}</span>)}
              {tone && <span className={`sentiment ${tone.tone}`}>{tone.label}</span>}
            </div>
            {url ? <a className="article-title" href={url} target="_blank" rel="noopener noreferrer">{article.title}</a> : <span className="article-title">{article.title}</span>}
            {article.description && <p>{article.description}</p>}
          </li>
        );
      })}
    </ul>
  );
}
