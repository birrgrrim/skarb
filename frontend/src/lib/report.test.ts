import { describe, expect, it } from 'vitest';
import type { CategoryRead, TaxDue, TaxYear } from '#lib/api/index.js';
import { mainChanges, rangeBefore, rangeOf, reportPeriod, savedShare, spendingChanges, taxSummary, taxYears } from '#lib/report.js';

const TODAY = '2030-05-10';
const ask = (query: string) => reportPeriod(new URLSearchParams(query), TODAY);

describe('the period of a report', () => {
	it('is a whole period or any dates', () => {
		expect(rangeOf(ask('period=2030-Q1'))).toEqual({ from: '2030-01-01', to: '2030-03-31' });
		expect(rangeOf(ask('from=2030-01-15&to=2030-02-03'))).toEqual({ from: '2030-01-15', to: '2030-02-03' });
	});

	it('is this month when the address makes no sense', () => {
		for (const query of ['', 'period=soon', 'from=2030-02-03&to=2030-01-15', 'from=2030-02-31&to=2030-03-01', 'from=2030-01-01']) {
			expect(ask(query)).toEqual({ period: '2030-05', dates: null });
		}
	});

	it('is compared with as many days before it', () => {
		expect(rangeBefore(ask('from=2030-03-01&to=2030-03-10'), TODAY)).toEqual({ from: '2030-02-19', to: '2030-02-28' });
		// Only ten days have passed.
		expect(rangeBefore(ask('from=2030-05-01&to=2030-05-31'), TODAY)).toEqual({ from: '2030-04-21', to: '2030-04-30' });
		expect(rangeBefore(ask('period=2030-05'), TODAY)).toEqual({ from: '2030-04-01', to: '2030-04-10' });
	});
});

it('shows what was kept, if anything', () => {
	expect(savedShare('200.00', '150.00')).toBe(0.25);
	expect(savedShare('100.00', '150.00')).toBeNull();
	expect(savedShare('0.00', '0.00')).toBeNull();
});

it('explains the change with the top categories, even if one is gone', () => {
	const category = (id: number, parent_id: number | null = null) => [id, { id, parent_id, type: 'expense' } as CategoryRead] as const;
	const categories = new Map([category(1), category(2, 1), category(3), category(4)]);
	const total = (category_id: number, amount: string) => ({ category_id, amount, transactions: 1 });
	const changes = spendingChanges([total(1, '10.00'), total(2, '30.00'), total(4, '5.00')], [total(2, '15.00'), total(3, '70.00'), total(4, '5.00')], categories);
	expect(changes).toEqual([{ id: 3, change: '-70.00' }, { id: 1, change: '25.00' }]);
	expect(mainChanges(changes)).toEqual({ grew: [{ id: 1, change: '25.00' }], fell: [{ id: 3, change: '-70.00' }] });
});

describe('taxes', () => {
	const due = (kind: TaxDue['kind'], rate: string | null, accrued: string) =>
		({ kind, rate, accrued_uah: accrued, paid_uah: '10.00', remaining_uah: '40.00' }) as TaxDue;
	const quarter = (number: number, end: string, dates: string[]) => ({
		number,
		end,
		incomes: dates.map((date) => ({ date, amount_uah: '1000.00' })),
		dues: [due('single', '0.05', '50.00'), due('social', null, '50.00')]
	});
	const years = [{ quarters: [quarter(1, '2030-03-31', ['2030-01-10', '2030-02-10']), quarter(2, '2030-06-30', ['2030-04-10'])] }] as unknown as TaxYear[];

	it('are added up for whole quarters', () => {
		const summary = taxSummary(years, { from: '2030-01-01', to: '2030-06-30' });
		expect(summary?.income).toBe('3000.00');
		expect(summary?.totals[0]).toEqual({ kind: 'single', accrued: '100.00', paid: '20.00', remaining: '80.00' });
	});

	it('are a share of the income for other dates', () => {
		expect(taxSummary(years, { from: '2030-02-01', to: '2030-02-28' })).toEqual({ income: '1000.00', totals: [], estimate: 50 });
		expect(taxSummary(years, { from: '2030-03-01', to: '2030-03-31' })).toBeNull();
	});

	it('are asked only for years with rules', () => {
		expect(taxYears({ from: '2025-06-01', to: '2027-02-01' }, TODAY)).toEqual([2026, 2027]);
		expect(taxYears({ from: '2031-01-01', to: '2031-12-31' }, TODAY)).toEqual([]);
	});
});
