/** Format names (Presentation) -> functions. The agent picks a name; only the browser holds the code. */
import type { Format } from './contracts';

const eur = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });
const decimals = (n: number) => new Intl.NumberFormat('fr-FR', { maximumFractionDigits: n });
const compact = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 });

const FORMATS: Record<Format, (value: number) => string> = {
  eur: (v) => eur.format(v),
  keur: (v) => `${decimals(1).format(v / 1e3)} k€`,
  meur: (v) => `${decimals(2).format(v / 1e6)} M€`,
  compact: (v) => `${compact.format(v)} €`,
};

export function format(value: number | null | undefined, name: Format = 'eur'): string {
  return value == null ? '—' : FORMATS[name](value);
}
