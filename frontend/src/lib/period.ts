/** Periods are written as "2026-12", "2026-Q4" or "2026". */

import { toIsoDate } from '#lib/format.js';

export type PeriodKind = 'month' | 'quarter' | 'year';

interface Period {
	kind: PeriodKind;
	year: number;
	/** First month, from 0. */
	month: number;
}

const LENGTH: Record<PeriodKind, number> = { month: 1, quarter: 3, year: 12 };

export function periodOf(kind: PeriodKind, date: string): string {
	const [year, month] = date.split('-');
	if (kind === 'year') return year;
	return kind === 'month' ? `${year}-${month}` : `${year}-Q${Math.ceil(Number(month) / 3)}`;
}

/** Null when the text is not a period, for example in a mistyped address. */
export function parsePeriod(key: string): Period | null {
	const match = /^(\d{4})(?:-(?:Q([1-4])|(0[1-9]|1[0-2])))?$/.exec(key);
	if (!match) return null;
	const year = Number(match[1]);
	if (match[2]) return { kind: 'quarter', year, month: (Number(match[2]) - 1) * 3 };
	if (match[3]) return { kind: 'month', year, month: Number(match[3]) - 1 };
	return { kind: 'year', year, month: 0 };
}

function parse(key: string): Period {
	const period = parsePeriod(key);
	if (!period) throw new Error(`Not a period: ${key}`);
	return period;
}

export function periodRange(key: string): { from: string; to: string } {
	const { kind, year, month } = parse(key);
	return {
		from: toIsoDate(new Date(year, month, 1)),
		to: toIsoDate(new Date(year, month + LENGTH[kind], 0))
	};
}

export function shiftPeriod(key: string, by: number): string {
	const { kind, year, month } = parse(key);
	return periodOf(kind, toIsoDate(new Date(year, month + by * LENGTH[kind], 1)));
}

export function formatPeriod(key: string, language: string): string {
	const { kind, year, month } = parse(key);
	if (kind === 'year') return String(year);
	if (kind === 'quarter') {
		const quarter = month / 3 + 1;
		return language === 'uk' ? `${quarter} квартал ${year}` : `Q${quarter} ${year}`;
	}
	const text = new Intl.DateTimeFormat(language, { month: 'long' }).format(new Date(year, month, 1));
	return `${text.charAt(0).toUpperCase()}${text.slice(1)} ${year}`;
}

/**
 * The previous period. For a period still going on, only as many days of it as have passed,
 * so that half a month is not compared with a whole one.
 */
export function comparisonRange(
	key: string,
	today: string
): { from: string; to: string; partial: boolean } {
	const current = periodRange(key);
	const previous = periodRange(shiftPeriod(key, -1));
	if (today < current.from || today >= current.to) return { ...previous, partial: false };
	const day = (date: string) => {
		const [y, m, d] = date.split('-').map(Number);
		return new Date(y, m - 1, d);
	};
	const start = day(previous.from);
	const now = day(today);
	const months =
		(now.getFullYear() - day(current.from).getFullYear()) * 12 +
		now.getMonth() -
		day(current.from).getMonth();
	const lastDay = new Date(start.getFullYear(), start.getMonth() + months + 1, 0).getDate();
	const end = new Date(
		start.getFullYear(),
		start.getMonth() + months,
		Math.min(now.getDate(), lastDay)
	);
	return { from: previous.from, to: toIsoDate(end), partial: true };
}

/** The first year with tax rules. */
export const FIRST_YEAR = 2026;

/** The year asked for in the address, or this one. */
export function yearOf(url: { searchParams: Pick<URLSearchParams, 'get'> }): number {
	const asked = Number(url.searchParams.get('year'));
	const thisYear = new Date().getFullYear();
	return asked >= FIRST_YEAR && asked <= thisYear ? asked : thisYear;
}

/** What a page with the history of one thing shows: the chosen period, and a year around it. */
export function historyPeriod(url: { searchParams: Pick<URLSearchParams, 'get'> }, today: string) {
	const asked = url.searchParams.get('month') ?? '';
	const period = parsePeriod(asked) ? asked : periodOf('month', today);
	const range = periodRange(period);
	const yearAgo = periodRange(shiftPeriod(periodOf('month', today), -11)).from;
	// The chart ends today unless the period is outside of it.
	const last = range.from < yearAgo || range.from > today ? range.to : today;
	return { period, range, last };
}
