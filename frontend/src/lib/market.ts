import type { Indicator } from '#lib/api/index.js';
import { formatMoney } from '#lib/format.js';

/** Known only for whole months, some time after they end. */
export function isMonthly(indicator: Indicator): boolean {
	return indicator === 'inflation' || indicator === 'deposit';
}

export function formatIndicator(indicator: Indicator, value: string, language: string): string {
	const amount = Number(value);
	const number = (digits: number) => amount.toLocaleString(language, { maximumFractionDigits: digits });
	switch (indicator) {
		case 'usd':
		case 'eur':
			return formatMoney(amount.toFixed(2), 'UAH', language);
		case 'gold':
			return formatMoney(amount.toFixed(2), 'USD', language, { whole: true });
		case 'sp500':
			return number(0);
		default:
			return `${number(1)}%`;
	}
}
