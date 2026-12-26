import type { AuctionParticipant, AuctionSnapshot } from "../types/auction";

// Form ids carry suffixes that Pokémon Showdown does not use for the default form.
const DROP_SUFFIX =
  /-(breed|male|plumage|shield|disguised|full-belly|zero|family-of-four|phony|unremarkable|red|natural|average|amped|midday|curly|icy-snow|vanilla-cream-strawberry-sweet)$/;

export function showdownName(pokemonId: string): string {
  if (pokemonId === "mr-mime") return "Mr. Mime";
  if (pokemonId === "mr-rime") return "Mr. Rime";
  if (pokemonId === "kommo-o") return "Kommo-o";
  return pokemonId
    .replace("-battle-bond", "-bond")
    .replace(/^squawkabilly-green/, "squawkabilly")
    .replace(DROP_SUFFIX, "")
    .replace(/-female(?=-|$)/, "-f")
    .replace(/-male(?=-mega)/, "-m")
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join("-");
}

export type ExportFormat = "showdown" | "text" | "csv" | "json";

export const EXPORT_FORMATS: { id: ExportFormat; label: string; extension: string }[] = [
  { id: "showdown", label: "Showdown", extension: "txt" },
  { id: "text", label: "Chat summary", extension: "txt" },
  { id: "csv", label: "Spreadsheet (CSV)", extension: "csv" },
  { id: "json", label: "JSON", extension: "json" },
];

// Spreadsheets run cells that start with these characters as formulas.
function csvCell(value: string | number): string {
  const text = String(value);
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function exportTeams(
  snapshot: AuctionSnapshot,
  format: ExportFormat,
  teams: AuctionParticipant[] = snapshot.participants,
): string {
  switch (format) {
    case "showdown":
      return teams
        .map(
          (team) =>
            `=== [gen9] ${team.display_name} (${snapshot.room_code}) ===\n\n` +
            team.roster.map((entry) => `${showdownName(entry.pokemon_id)}\n`).join("\n"),
        )
        .join("\n\n");
    case "text":
      return [
        `PokéDraft room ${snapshot.room_code}`,
        ...teams.map((team) =>
          [
            `${team.display_name}: ${team.roster_count} Pokémon, ${team.spent_credits} spent, ${team.available_credits} left`,
            ...team.roster.map((entry) => `  ${entry.display_name} (${entry.amount})`),
          ].join("\n"),
        ),
      ].join("\n\n");
    case "csv":
      return [
        ["room", "player", "kind", "pokemon", "price"],
        ...teams.flatMap((team) =>
          team.roster.map((entry) => [
            snapshot.room_code,
            team.display_name,
            team.kind,
            entry.display_name,
            entry.amount,
          ]),
        ),
      ]
        .map((row) => row.map(csvCell).join(","))
        .join("\r\n");
    case "json":
      return JSON.stringify(
        {
          room: snapshot.room_code,
          status: snapshot.status,
          teams: teams.map((team) => ({
            player: team.display_name,
            kind: team.kind,
            spent: team.spent_credits,
            remaining: team.available_credits,
            pokemon: team.roster.map((entry) => ({
              id: entry.pokemon_id,
              name: entry.display_name,
              price: entry.amount,
            })),
          })),
        },
        null,
        2,
      );
  }
}
