import React from "react";
import ReactDOM from "react-dom/client";

import "@fontsource-variable/bricolage-grotesque/opsz.css";

import App from "./App";
import AuthGate from "./auth/AuthGate";
import { registerServiceWorker } from "./pwa";
import "./style.css";
import "./theme/ocean.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AuthGate>{(logout) => <App onLogout={logout} />}</AuthGate>
  </React.StrictMode>,
);

registerServiceWorker();
