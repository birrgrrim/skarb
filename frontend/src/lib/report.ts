import type { CategoryRead, CategoryTotal, TaxDue, TaxYear } from '#lib/api/index.js';
import { addMoney, isNegative, negate, toIsoDate } from '#lib/format.js';
import { comparisonRange, FIRST_YEAR, parsePeriod, periodOf, periodRange } from '#lib/period.js';

export interface Dates {
	from: string;
	to: string;
}

const isDate = (text: string | null): text is string => {
	if (!text || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
	return toIsoDate(dayOf(text)) === text;
};
const dayOf = (date: string) => {
	const [year, month, day] = date.split('-').map(Number);
	return new Date(year, month - 1, day);
};
const shiftDay = (date: string, by: number) => {
	const day = dayOf(date);
	day.setDate(day.getDate() + by);
	return toIsoDate(day);
};

/** What the address asks for: any dates, or a whole period. This month if it is neither. */
export function reportPeriod(params: Pick<URLSearchParams, 'get'>, today: string): { period: string; dates: Dates | null } {
	const [from, to] = [params.get('from'), params.get('to')];
	if (isDate(from) && isDate(to) && from <= to) return { period: periodOf('month', to < today ? to : today), dates: { from, to } };
	const asked = params.get('period') ?? '';
	return { period: parsePeriod(asked) ? asked : periodOf('month', today), dates: null };
}

export function rangeOf({ period, dates }: { period: string; dates: Dates | null }): Dates {
	return dates ?? periodRange(period);
}

/** What to compare with. For any dates it is as many days right before them. */
export function rangeBefore({ period, dates }: { period: string; dates: Dates | null }, today: string): Dates {
	if (!dates) {
		const { from, to } = comparisonRange(period, today);
		return { from, to };
	}
	const last = dates.to > today && dates.from <= today ? today : dates.to;
	const length = Math.round((dayOf(last).getTime() - dayOf(dates.from).getTime()) / 86_400_000) + 1;
	return { from: shiftDay(dates.from, -length), to: shiftDay(dates.from, -1) };
}

/** The part of what was earned that was not spent. Null when nothing is left to be proud of. */
export function savedShare(earned: string, spent: string): number | null {
	const share = 1 - Number(spent) / Number(earned);
	return Number(earned) > 0 && share > 0 ? share : null;
}

/** How spending on the top categories changed, the largest change first. */
export function spendingChanges(
	current: CategoryTotal[],
	previous: CategoryTotal[],
	categories: ReadonlyMap<number, CategoryRead>
): { id: number; change: string }[] {
	const changes = new Map<number, string>();
	const add = (rows: CategoryTotal[], sign: (amount: string) => string) => {
		for (const row of rows) {
			const category = categories.get(row.category_id);
			if (category?.type !== 'expense') continue;
			const id = category.parent_id ?? category.id;
			changes.set(id, addMoney(changes.get(id) ?? '0.00', sign(row.amount)));
		}
	};
	add(current, (amount) => amount);
	add(previous, negate);
	return [...changes]
		.map(([id, change]) => ({ id, change }))
		.filter(({ change }) => /[1-9]/.test(change))
		.sort((a, b) => Math.abs(Number(b.change)) - Math.abs(Number(a.change)));
}

/** Up to three categories that grew the most, and as many that fell. */
export function mainChanges(changes: { id: number; change: string }[]) {
	return {
		grew: changes.filter(({ change }) => !isNegative(change)).slice(0, 3),
		fell: changes.filter(({ change }) => isNegative(change)).slice(0, 3)
	};
}

/** Years with tax rules that the dates touch. */
export function taxYears({ from, to }: Dates, today: string): number[] {
	const first = Math.max(FIRST_YEAR, Number(from.slice(0, 4)));
	const last = Math.min(Number(today.slice(0, 4)), Number(to.slice(0, 4)));
	return Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => first + i);
}

export interface TaxTotal {
	kind: TaxDue['kind'];
	accrued: string;
	paid: string;
	remaining: string;
}

export interface TaxSummary {
	income: string;
	/** Only for whole quarters, as taxes are paid by quarter. */
	totals: TaxTotal[];
	/** Otherwise a rounded share of the income. */
	estimate: number;
}

/** Null without business income in these dates. */
export function taxSummary(years: TaxYear[], range: Dates): TaxSummary | null {
	const inside = (date: string) => date >= range.from && date <= range.to;
	const isWhole = periodRange(periodOf('quarter', range.from)).from === range.from && periodRange(periodOf('quarter', range.to)).to === range.to;
	let income = '0.00';
	let estimate = 0;
	const totals = new Map<TaxDue['kind'], TaxTotal>();
	for (const quarter of years.flatMap((year) => year.quarters)) {
		const own = quarter.incomes.filter((row) => inside(row.date)).reduce((sum, row) => addMoney(sum, row.amount_uah), '0.00');
		income = addMoney(income, own);
		for (const due of quarter.dues) {
			estimate += Number(own) * Number(due.rate ?? 0);
			if (!isWhole || !inside(quarter.end)) continue;
			const sum = totals.get(due.kind) ?? { kind: due.kind, accrued: '0.00', paid: '0.00', remaining: '0.00' };
			totals.set(due.kind, {
				kind: due.kind,
				accrued: addMoney(sum.accrued, due.accrued_uah),
				paid: addMoney(sum.paid, due.paid_uah),
				remaining: addMoney(sum.remaining, due.remaining_uah)
			});
		}
	}
	if (!/[1-9]/.test(income) && !totals.size) return null;
	return { income, totals: [...totals.values()], estimate: Math.round(estimate) };
}
