import type { Indicator } from '#lib/api/index.js';
import { formatMoney } from '#lib/format.js';

/** Where a bar of profit starts and how long it is, in percent, when all of them share one zero. */
export function profitBar(profit: string, all: string[]): { left: number; width: number } {
	const values = all.map(Number);
	const low = Math.min(0, ...values);
	const length = Math.max(0, ...values) - low || 1;
	const value = Number(profit);
	return { left: ((Math.min(0, value) - low) / length) * 100, width: (Math.abs(value) / length) * 100 };
}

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
