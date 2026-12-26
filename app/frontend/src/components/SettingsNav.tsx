const SECTIONS = [
  { id: "compte", label: "Compte" },
  { id: "donnees", label: "Données" },
  { id: "signaux", label: "Signaux et fiscalité" },
  { id: "ia", label: "Intelligence artificielle" },
  { id: "utilisateurs", label: "Utilisateurs" },
] as const;

export type SettingsSection = (typeof SECTIONS)[number]["id"];

export function settingsHref(section: SettingsSection): string {
  return `#/settings?partie=${section}`;
}

/** The part named in the address ("#/settings?partie=ia"), Compte by default. */
export function askedSection(): SettingsSection {
  const asked = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("partie");
  return SECTIONS.find((section) => section.id === asked)?.id ?? "compte";
}

export default function SettingsNav({ current }: { current: SettingsSection }) {
  return (
    <nav className="section-tabs" aria-label="Parties des réglages">
      {SECTIONS.map(({ id, label }) => (
        <a key={id} href={settingsHref(id)} aria-current={current === id ? "page" : undefined}>{label}</a>
      ))}
    </nav>
  );
}
