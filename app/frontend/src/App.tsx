import { useCallback, useEffect, useState } from "react";
import { errorMessage, request, type Lot, type Performance, type Portfolio } from "./api";
import PositionDialog, { type DialogTarget } from "./components/PositionDialog";
import DataPage from "./pages/DataPage";
import HoldingPage from "./pages/HoldingPage";
import NewsPage from "./pages/NewsPage";
import PortfolioPage from "./pages/PortfolioPage";
import { routeHref, useRoute, type Route } from "./router";
import SettingsPage from "./SettingsPage";

const tabs: { route: Route; label: string }[] = [
  { route: { page: "portfolio" }, label: "Portfolio" },
  { route: { page: "news" }, label: "News" },
  { route: { page: "data" }, label: "Data" },
  { route: { page: "settings" }, label: "Settings" },
];

export type PortfolioState = {
  portfolio: Portfolio | null;
  performance: Performance | null;
  loading: boolean;
  error: string;
  reload: () => Promise<void>;
  /** Tickers whose prices the backend is fetching after a purchase was saved. */
  fetchingPrices: string[];
  openDialog: (target: DialogTarget) => void;
  deleteLot: (lot: Lot) => Promise<void>;
};

function readTheme(): boolean {
  try {
    return localStorage.getItem("portfolio-theme") === "dark";
  } catch {
    return false;
  }
}

export default function App() {
  const route = useRoute();
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<DialogTarget | null>(null);
  const [darkMode, setDarkMode] = useState(readTheme);
  const [fetchingPrices, setFetchingPrices] = useState<{ tickers: string[]; attempts: number }>({ tickers: [], attempts: 0 });

  const reload = useCallback(async () => {
    setError("");
    try {
      const [portfolioData, performanceData] = await Promise.all([
        request<Portfolio>("/api/portfolio"),
        request<Performance>("/api/portfolio/performance"),
      ]);
      setPortfolio(portfolioData);
      setPerformance(performanceData);
    } catch (failure) {
      setError(errorMessage(failure, "The portfolio could not be loaded."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    document.documentElement.dataset.theme = darkMode ? "dark" : "light";
    try {
      localStorage.setItem("portfolio-theme", darkMode ? "dark" : "light");
    } catch {
      // Storage can be unavailable (private mode); the theme still applies for this visit.
    }
  }, [darkMode]);

  // After a purchase is saved the backend fetches that stock's prices in the background;
  // refresh until they arrive (about 45 s at most).
  useEffect(() => {
    if (!fetchingPrices.tickers.length) return;
    const priced = new Set((portfolio?.positions ?? []).filter((position) => position.current_price_date).map((position) => position.ticker));
    const waiting = fetchingPrices.tickers.filter((ticker) => !priced.has(ticker));
    if (waiting.length !== fetchingPrices.tickers.length || fetchingPrices.attempts >= 15) {
      setFetchingPrices({ tickers: fetchingPrices.attempts >= 15 ? [] : waiting, attempts: fetchingPrices.attempts });
      return;
    }
    const timer = window.setTimeout(() => {
      void reload().then(() => setFetchingPrices((current) => ({ ...current, attempts: current.attempts + 1 })));
    }, 3000);
    return () => window.clearTimeout(timer);
  }, [fetchingPrices, portfolio, reload]);

  const purchaseSaved = useCallback(async (ticker: string, datesChanged: boolean) => {
    await reload();
    if (datesChanged) setFetchingPrices((current) => ({ tickers: [...new Set([...current.tickers, ticker])], attempts: 0 }));
  }, [reload]);

  const deleteLot = useCallback(async (lot: Lot) => {
    if (!window.confirm(`Delete the purchase of ${lot.quantity} shares on ${lot.purchase_date}?`)) return;
    try {
      await request(`/api/positions/${lot.id}`, { method: "DELETE" });
      await reload();
    } catch (failure) {
      setError(errorMessage(failure, "The purchase could not be deleted."));
    }
  }, [reload]);

  const state: PortfolioState = { portfolio, performance, loading, error, reload, fetchingPrices: fetchingPrices.tickers, openDialog: setDialog, deleteLot };
  const activeTab = route.page === "holding" ? "portfolio" : route.page;

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href={routeHref({ page: "portfolio" })}>
          <img className="brand-mark" src="/favicon.svg" alt="" />
          <span>Mon Pti’Pécule</span>
        </a>
        <nav className="main-nav" aria-label="Main">
          {tabs.map((tab) => (
            <a key={tab.route.page} href={routeHref(tab.route)} className="nav-link" aria-current={activeTab === tab.route.page ? "page" : undefined}>
              {tab.label}
            </a>
          ))}
        </nav>
        <div className="top-actions">
          <button className="icon-button" onClick={() => setDarkMode((mode) => !mode)} aria-label={darkMode ? "Switch to light theme" : "Switch to dark theme"}>
            {darkMode ? "☼" : "◐"}
          </button>
          <button className="button button-primary" onClick={() => setDialog({ mode: "create" })}>Add purchase</button>
        </div>
      </header>

      <main id="main">
        {error && route.page !== "settings" && (
          <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>
        )}
        {route.page === "portfolio" && <PortfolioPage {...state} />}
        {route.page === "holding" && <HoldingPage {...state} stockId={route.stockId} />}
        {route.page === "news" && <NewsPage positions={portfolio?.positions ?? []} />}
        {route.page === "data" && <DataPage {...state} />}
        {route.page === "settings" && <SettingsPage />}
      </main>

      <footer className="disclaimer">
        <span className="disclaimer-mark" aria-hidden="true">i</span>
        <p>Market data can be delayed or incomplete, and generated summaries are estimates, not financial advice.</p>
      </footer>

      {dialog && <PositionDialog target={dialog} onClose={() => setDialog(null)} onSaved={purchaseSaved} />}
    </div>
  );
}
