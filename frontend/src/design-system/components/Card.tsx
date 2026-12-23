import type { ReactNode } from "react";
import { POKEMON_TYPES, type PokemonType } from "../types";

export interface CardProps {
  children: ReactNode;
  accentType?: PokemonType;
  className?: string;
}

export function Card({ children, accentType, className = "" }: CardProps) {
  const accentStyle = accentType
    ? { borderColor: POKEMON_TYPES[accentType].borderVar }
    : undefined;

  return (
    <section
      style={accentStyle}
      className={`rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 shadow-lg ${className}`}
    >
      {children}
    </section>
  );
}
