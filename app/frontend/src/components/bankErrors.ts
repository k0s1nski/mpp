/** What the owner can do when Enable Banking refuses a link, by API error code. */
export const connectErrors: Record<string, string> = {
  not_configured: "Renseignez d'abord l'identifiant et la clé Enable Banking dans Réglages › Banques.",
  public_url_missing: "Renseignez d'abord l'adresse publique (https) dans Réglages › Banques.",
  invalid_private_key: "La clé privée enregistrée dans Réglages › Banques n'est pas lisible.",
  access_refused: "Enable Banking refuse l'application. Vérifiez dans son panneau que l'application est activée (en mode restreint : « Activate by linking accounts », en reliant vos comptes), et que l'identifiant et la clé de Réglages › Banques sont bien les siens.",
  rejected: "Enable Banking a refusé la demande pour cette banque. Essayez un autre pays ou une autre banque.",
};
