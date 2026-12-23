export const POKEMON_TYPE_KEYS = [
  "normal",
  "fire",
  "water",
  "electric",
  "grass",
  "ice",
  "fighting",
  "poison",
  "ground",
  "flying",
  "psychic",
  "bug",
  "rock",
  "ghost",
  "dragon",
  "dark",
  "steel",
  "fairy",
] as const;

export type PokemonType = (typeof POKEMON_TYPE_KEYS)[number];

export interface PokemonTypeToken {
  key: PokemonType;
  label: string;
  bgVar: string;
  borderVar: string;
  textVar: string;
}

export const POKEMON_TYPES: Record<PokemonType, PokemonTypeToken> = Object.fromEntries(
  POKEMON_TYPE_KEYS.map((key) => [
    key,
    {
      key,
      label: key.charAt(0).toUpperCase() + key.slice(1),
      bgVar: `var(--type-${key}-bg)`,
      borderVar: `var(--type-${key}-border)`,
      textVar: `var(--type-${key}-text)`,
    },
  ]),
) as Record<PokemonType, PokemonTypeToken>;
