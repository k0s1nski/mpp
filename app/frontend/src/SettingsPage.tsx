import AppearanceSettings from "./theme/AppearanceSettings";
import { useIsAdmin } from "./auth/currentUser";
import AdminSettingsPage from "./pages/AdminSettingsPage";
import NotificationSettings from "./pages/NotificationSettings";
import SecuritySettings from "./pages/SecuritySettings";

export default function SettingsPage() {
  const isAdmin = useIsAdmin();
  if (isAdmin) return <AdminSettingsPage />;
  return (
    <section className="settings-page">
      <div className="page-heading"><div><h1>Réglages</h1><p className="subtitle">Apparence, notifications et sécurité de votre compte.</p></div></div>
      <AppearanceSettings />
      <NotificationSettings />
      <SecuritySettings />
    </section>
  );
}
