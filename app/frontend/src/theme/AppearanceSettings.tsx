import { type ThemeChoice, useTheme } from "./useTheme";

const OPTIONS: { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "Système" },
  { value: "light", label: "Clair" },
  { value: "dark", label: "Sombre" },
];

/** Réglages › Apparence: per-user theme, applied at once (no save button). */
export default function AppearanceSettings() {
  const { choice, choose } = useTheme();
  return (
    <section className="panel settings-group" aria-labelledby="group-appearance">
      <div className="panel-heading">
        <div>
          <h2 id="group-appearance">Apparence</h2>
          <p className="panel-note">« Système » suit le réglage clair ou sombre de votre appareil. Le choix est enregistré sur votre compte.</p>
        </div>
      </div>
      <fieldset className="theme-choice" aria-label="Apparence">
        {OPTIONS.map((option) => (
          <label key={option.value} className={choice === option.value ? "active" : undefined}>
            <input type="radio" name="theme" value={option.value} checked={choice === option.value} onChange={() => choose(option.value)} />
            {option.label}
          </label>
        ))}
      </fieldset>
    </section>
  );
}
