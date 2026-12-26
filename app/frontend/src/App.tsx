import { useCallback, useEffect, useState } from "react";
import { errorMessage, request, sortSignals, type Account, type Instrument, type Performance, type Portfolio, type SignalItem, SECURITIES_ACCOUNT_KINDS } from "./api";
import NavDialog from "./components/NavDialog";
import TransactionDialog, { type DialogTarget } from "./components/TransactionDialog";
import AccountsPage from "./pages/AccountsPage";
import AssistantPage from "./pages/AssistantPage";
import CashflowPage from "./pages/CashflowPage";
import HoldingPage from "./pages/HoldingPage";
import ImportPage from "./pages/ImportPage";
import IncomePage from "./pages/IncomePage";
import ReportPage from "./pages/ReportPage";
import NewsPage from "./pages/NewsPage";
import PortfolioPage from "./pages/PortfolioPage";
import TransactionsPage from "./pages/TransactionsPage";
import { routeHref, useRoute, type Route } from "./router";
import SettingsPage from "./SettingsPage";
import { useCanEdit, useCurrentUser } from "./auth/currentUser";
import { useTheme } from "./theme/useTheme";

const tabs: { route: Route; label: string; icon: string }[] = [
  { route: { page: "portfolio" }, label: "Portefeuille", icon: "▦" },
  { route: { page: "assistant" }, label: "Assistant", icon: "✦" },
  { route: { page: "accounts" }, label: "Comptes", icon: "◫" },
  { route: { page: "cashflow" }, label: "Mouvements", icon: "≋" },
  { route: { page: "income" }, label: "Revenus et frais", icon: "€" },
  { route: { page: "report" }, label: "Bilan", icon: "☰" },
  { route: { page: "transactions" }, label: "Opérations", icon: "⇄" },
  { route: { page: "import" }, label: "Importer", icon: "⇪" },
  { route: { page: "news" }, label: "Actualités", icon: "▤" },
  { route: { page: "settings" }, label: "Réglages", icon: "⚙" },
];

export type AppState = {
  portfolio: Portfolio | null;
  performance: Performance | null;
  accounts: Account[];
  instruments: Instrument[];
  signals: SignalItem[];
  loading: boolean;
  /** Bumped after every save so pages refetch what they own. */
  version: number;
  reload: () => Promise<void>;
  openDialog: (target: DialogTarget) => void;
  openNavDialog: (fund: Instrument) => void;
  setError: (message: string) => void;
};

export default function App({ onLogout }: { onLogout: () => Promise<void> }) {
  const route = useRoute();
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [signals, setSignals] = useState<SignalItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<DialogTarget | null>(null);
  const [navFund, setNavFund] = useState<Instrument | null>(null);
  const theme = useTheme();
  const canEdit = useCanEdit();
  const user = useCurrentUser();
  const darkMode = theme.resolved === "dark";

  const reload = useCallback(async () => {
    setError("");
    try {
      const [portfolioData, performanceData, accountData, instrumentData, signalData] = await Promise.all([
        request<Portfolio>("/api/portfolio"),
        request<Performance>("/api/portfolio/performance"),
        request<Account[]>("/api/accounts"),
        request<Instrument[]>("/api/instruments"),
        request<SignalItem[]>("/api/signals"),
      ]);
      setSignals(sortSignals(signalData));
      setPortfolio(portfolioData);
      setPerformance(performanceData);
      // Bank accounts and pockets have no securities ledger: they live in Réglages › Regroupements.
      setAccounts(accountData.filter((account) => SECURITIES_ACCOUNT_KINDS.includes(account.kind)));
      setInstruments(instrumentData);
      setVersion((current) => current + 1);
    } catch (failure) {
      setError(errorMessage(failure, "Le portefeuille n'a pas pu être chargé."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const state: AppState = { portfolio, performance, accounts, instruments, signals, loading, version, reload, openDialog: setDialog, openNavDialog: setNavFund, setError };
  const activeTab = route.page === "holding" ? "portfolio" : route.page;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href={routeHref({ page: "portfolio" })}>
          <img className="brand-mark" src="/favicon.svg" alt="" />
          <span>Mon Pti’Pécule</span>
        </a>
        <nav className="sidebar-nav" aria-label="Principale">
          <span className="sidebar-section-label">Espace</span>
          {tabs.map((tab) => (
            <a key={tab.route.page} href={routeHref(tab.route)} className="sidebar-link" aria-current={activeTab === tab.route.page ? "page" : undefined}>
              <span className="sidebar-icon" aria-hidden="true">{tab.icon}</span>
              {tab.label}
            </a>
          ))}
        </nav>
        <div className="sidebar-foot">Espace personnel · EUR</div>
      </aside>

      <div className="workspace-main">
        <header className="topbar">
          <div className="topbar-context"><span className="topbar-label">TERMINAL</span><span>Portefeuille personnel</span></div>
          <div className="top-actions">
            <button className="icon-button" onClick={() => theme.choose(darkMode ? "light" : "dark")} aria-label={darkMode ? "Passer au thème clair" : "Passer au thème sombre"}>
              {darkMode ? "☼" : "◐"}
            </button>
            {canEdit && <button className="button button-primary" onClick={() => setDialog({ mode: "create" })}>Ajouter une opération</button>}
            <button className="icon-button" onClick={() => void onLogout()} aria-label="Se déconnecter" title={user ? `Se déconnecter (${user.display_name})` : "Se déconnecter"}>⏻</button>
          </div>
        </header>

        <main id="main" className="main-content">
          {error && route.page !== "settings" && (
            <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>
          )}
          {route.page === "portfolio" && <PortfolioPage {...state} />}
          {route.page === "holding" && <HoldingPage {...state} instrumentId={route.instrumentId} />}
          {route.page === "transactions" && <TransactionsPage {...state} />}
          {route.page === "news" && <NewsPage {...state} />}
          {route.page === "import" && <ImportPage {...state} />}
          {route.page === "accounts" && <AccountsPage onChanged={reload} />}
          {route.page === "cashflow" && <CashflowPage />}
          {route.page === "income" && <IncomePage version={version} onChanged={reload} />}
          {route.page === "report" && <ReportPage version={version} />}
          {route.page === "assistant" && <AssistantPage />}
          {route.page === "settings" && <SettingsPage />}
        </main>

        <footer className="disclaimer">
          <span className="disclaimer-mark" aria-hidden="true">i</span>
          <p>Les cours Yahoo Finance peuvent être retardés ou incomplets. Les signaux et les textes générés sont des aides à la décision, pas des conseils en investissement.</p>
        </footer>
      </div>

      {dialog && (
        <TransactionDialog
          target={dialog}
          accounts={accounts}
          instruments={instruments}
          onClose={() => setDialog(null)}
          onSaved={reload}
        />
      )}
      {navFund && <NavDialog fund={navFund} onClose={() => setNavFund(null)} onSaved={reload} />}
    </div>
  );
}
