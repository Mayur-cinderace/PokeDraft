import fs from "node:fs";
import path from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TypeBadge } from "../design-system/components/TypeBadge";
import { POKEMON_TYPE_KEYS, POKEMON_TYPES } from "../design-system/types";

function parseHexRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "").trim();
  const num = Number.parseInt(clean, 16);
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}

function relativeLuminance([r, g, b]: [number, number, number]): number {
  const toLinear = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * toLinear(r) + 0.7152 * toLinear(g) + 0.0722 * toLinear(b);
}

function contrastRatio(hexA: string, hexB: string): number {
  const lumA = relativeLuminance(parseHexRgb(hexA));
  const lumB = relativeLuminance(parseHexRgb(hexB));
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return (lighter + 0.05) / (darker + 0.05);
}

describe("TypeBadge & Centralized 18-Type Design Tokens", () => {
  it("renders all 18 Pokémon types with readable labels and centralized CSS variables", () => {
    expect(POKEMON_TYPE_KEYS).toHaveLength(18);

    render(
      <div>
        {POKEMON_TYPE_KEYS.map((typeKey) => (
          <TypeBadge key={typeKey} type={typeKey} />
        ))}
      </div>,
    );

    for (const typeKey of POKEMON_TYPE_KEYS) {
      const token = POKEMON_TYPES[typeKey];
      const badge = screen.getByText(token.label);
      expect(badge).toBeInTheDocument();
      expect(badge).toHaveAttribute("data-pokemon-type", typeKey);
      expect(badge.style.backgroundColor).toBe(`var(--type-${typeKey}-bg)`);
      expect(badge.style.borderColor).toBe(`var(--type-${typeKey}-border)`);
      expect(badge.style.color).toBe(`var(--type-${typeKey}-text)`);
    }
  });

  it("defines all 18 type CSS variables in tokens.css with WCAG AA (>= 4.5:1) contrast", () => {
    const tokensPath = path.resolve(__dirname, "../styles/tokens.css");
    const css = fs.readFileSync(tokensPath, "utf8");

    for (const typeKey of POKEMON_TYPE_KEYS) {
      const bgMatch = css.match(new RegExp(`--type-${typeKey}-bg:\\s*(#[0-9a-fA-F]{6})`));
      const borderMatch = css.match(new RegExp(`--type-${typeKey}-border:\\s*(#[0-9a-fA-F]{6})`));
      const textMatch = css.match(new RegExp(`--type-${typeKey}-text:\\s*(#[0-9a-fA-F]{6})`));

      expect(bgMatch, `Missing --type-${typeKey}-bg`).not.toBeNull();
      expect(borderMatch, `Missing --type-${typeKey}-border`).not.toBeNull();
      expect(textMatch, `Missing --type-${typeKey}-text`).not.toBeNull();

      const ratio = contrastRatio(textMatch![1], bgMatch![1]);
      expect(
        ratio,
        `Type '${typeKey}' contrast ${ratio.toFixed(2)} is below WCAG AA 4.5:1`,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});
