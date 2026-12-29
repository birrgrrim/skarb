/** Amounts stay decimal strings, as the API sends them. They are never parsed into floats. */

const SYMBOLS: Record<string, string> = { UAH: '₴', USD: '$', EUR: '€', GBP: '£' };

export function isNegative(amount: string): boolean {
	return amount.startsWith('-');
}

export function absolute(amount: string): string {
	return amount.replace(/^-/, '');
}

/** "-1234.50" becomes "−1 234,50 ₴" in Ukrainian and "−1,234.50 ₴" in English. */
export function formatMoney(
	amount: string,
	currency: string,
	language: string,
	options: { plus?: boolean; whole?: boolean } = {}
): string {
	const format = new Intl.NumberFormat(language, {
		maximumFractionDigits: options.whole ? 0 : 20,
		minimumFractionDigits: options.whole ? 0 : (absolute(amount).split('.')[1]?.length ?? 0)
	});
	const number = format.format(absolute(amount) as Intl.StringNumericLiteral);
	const isZero = !/[1-9]/.test(number);
	const sign = isZero ? '' : isNegative(amount) ? '−' : options.plus ? '+' : '';
	return `${sign}${number}\u00a0${SYMBOLS[currency] ?? currency}`;
}

/** Accept "1 234,56" as well as "1234.56". Returns null when it is not a positive amount. */
export function parseAmount(input: string): string | null {
	const cleaned = input.replace(/[\s\u00a0\u202f]/g, '').replace(',', '.');
	return /^(\d+\.?\d*|\.\d+)$/.test(cleaned) && /[1-9]/.test(cleaned) ? cleaned : null;
}

/** Like parseAmount, but a balance can also be zero or negative. */
export function parseBalance(input: string): string | null {
	const trimmed = input.trim();
	const negative = /^[-−]/.test(trimmed);
	const digits = negative ? trimmed.slice(1) : trimmed;
	if (/^0+([.,]0*)?$/.test(digits)) return '0';
	const amount = parseAmount(digits);
	return amount && negative ? negate(amount) : amount;
}

export function negate(amount: string): string {
	return isNegative(amount) || amount === '0' ? absolute(amount) : `-${amount}`;
}

export function toIsoDate(date: Date): string {
	const pad = (n: number) => String(n).padStart(2, '0');
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function fromIsoDate(date: string): Date {
	const [year, month, day] = date.split('-').map(Number);
	return new Date(year, month - 1, day ?? 1);
}

export function formatDay(date: string, language: string): string {
	return new Intl.DateTimeFormat(language, {
		weekday: 'short',
		day: 'numeric',
		month: 'long'
	}).format(fromIsoDate(date));
}

export function formatDayWithYear(date: string, language: string): string {
	return new Intl.DateTimeFormat(language, { dateStyle: 'long' }).format(fromIsoDate(date));
}

export function formatShortDay(date: string, language: string): string {
	return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'short' }).format(
		fromIsoDate(date)
	);
}

export function formatMonth(month: string, language: string): string {
	const text = new Intl.DateTimeFormat(language, { month: 'long', year: 'numeric' }).format(
		fromIsoDate(month)
	);
	return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Months are "2026-12". */
export function shiftMonth(month: string, by: number): string {
	const [year, number] = month.split('-').map(Number);
	return toIsoDate(new Date(year, number - 1 + by, 1)).slice(0, 7);
}

export function monthRange(month: string): { from: string; to: string } {
	const [year, number] = month.split('-').map(Number);
	return { from: `${month}-01`, to: toIsoDate(new Date(year, number, 0)) };
}
