/** Amounts stay decimal strings, as the API sends them. They are never parsed into floats. */

const SYMBOLS: Record<string, string> = { UAH: '₴', USD: '$', EUR: '€', GBP: '£' };

export function symbolOf(currency: string): string {
	return SYMBOLS[currency] ?? currency;
}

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
	return `${sign}${number}\u00a0${symbolOf(currency)}`;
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

/** Exact sum of two amounts with two decimal places. */
export function addMoney(a: string, b: string): string {
	const cents = (amount: string) => {
		const [whole, fraction = ''] = absolute(amount).split('.');
		const value = BigInt(whole + fraction.padEnd(2, '0'));
		return isNegative(amount) ? -value : value;
	};
	const sum = cents(a) + cents(b);
	const digits = String(sum < 0n ? -sum : sum).padStart(3, '0');
	return `${sum < 0n ? '-' : ''}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

/** 0.1 becomes "+10 %" in Ukrainian and "+10%" in English. */
export function formatPercent(rate: number, language: string, plus = false): string {
	return new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 1, signDisplay: plus ? 'exceptZero' : 'negative' })
		.format(rate)
		.replace('-', '−');
}

/** A quantity, such as "1 043" or "12.5". */
export function formatQuantity(quantity: string, language: string): string {
	return new Intl.NumberFormat(language, { maximumFractionDigits: 4 }).format(quantity as Intl.StringNumericLiteral);
}
