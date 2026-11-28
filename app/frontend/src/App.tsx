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

  const deleteLot = useCallback(async (lot: Lot) => {
    if (!window.confirm(`Delete the purchase of ${lot.quantity} shares on ${lot.purchase_date}?`)) return;
    try {
      await request(`/api/positions/${lot.id}`, { method: "DELETE" });
      await reload();
    } catch (failure) {
      setError(errorMessage(failure, "The purchase could not be deleted."));
    }
  }, [reload]);

  const state: PortfolioState = { portfolio, performance, loading, error, reload, openDialog: setDialog, deleteLot };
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

      {dialog && <PositionDialog target={dialog} onClose={() => setDialog(null)} onSaved={reload} />}
    </div>
  );
}
