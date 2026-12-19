// Apply the saved theme before the first paint (src/theme/useTheme.ts keeps it in sync).
// A file, not an inline script, so the Content-Security-Policy can stay script-src 'self'.
try {
  var choice = localStorage.getItem("mpp-theme") || localStorage.getItem("portfolio-theme") || "system";
  var dark = choice === "dark" || (choice === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
} catch (error) {
  // Storage unavailable: the app applies the system theme once loaded.
}
