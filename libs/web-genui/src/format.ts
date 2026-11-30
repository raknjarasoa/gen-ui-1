const eur = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat('fr-FR', { notation: 'compact', maximumFractionDigits: 1 });

export function formatEur(value: number | null | undefined): string {
  return value == null ? '—' : eur.format(value);
}

export function formatCompactEur(value: number | null | undefined): string {
  return value == null ? '—' : `${compact.format(value)} €`;
}
