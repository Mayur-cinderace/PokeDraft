import { POKEMON_TYPES, type PokemonType } from "../types";

export interface TypeBadgeProps {
  type: PokemonType;
}

export function TypeBadge({ type }: TypeBadgeProps) {
  const token = POKEMON_TYPES[type];

  return (
    <span
      data-pokemon-type={token.key}
      style={{
        backgroundColor: token.bgVar,
        borderColor: token.borderVar,
        color: token.textVar,
      }}
      className="inline-flex items-center rounded border px-2 py-0.5 text-[10px] font-bold tracking-wider uppercase"
    >
      {token.label}
    </span>
  );
}
