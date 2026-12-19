import React from "react";
import ReactDOM from "react-dom/client";

import "@fontsource-variable/bricolage-grotesque/opsz.css";

import App from "./App";
import "./style.css";
import "./theme/ocean.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
