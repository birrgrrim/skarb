import { describe, expect, it } from 'vitest';
import { groupSpending, shareOf } from '#lib/overview.js';
import {
	comparisonRange,
	formatPeriod,
	parsePeriod,
	periodOf,
	periodRange,
	shiftPeriod
} from '#lib/period.js';
import type { CategoryRead } from '#lib/api/index.js';

describe('periods', () => {
	it('finds the period of a day', () => {
		expect(periodOf('month', '2026-12-29')).toBe('2026-12');
		expect(periodOf('quarter', '2026-03-31')).toBe('2026-Q1');
		expect(periodOf('quarter', '2026-04-01')).toBe('2026-Q2');
		expect(periodOf('year', '2026-04-01')).toBe('2026');
	});

	it('rejects other text', () => {
		expect(['', 'all', '2026-13', '2026-Q5', '26'].map(parsePeriod)).toEqual(Array(5).fill(null));
	});

	it('knows the first and last day', () => {
		expect(periodRange('2028-02')).toEqual({ from: '2028-02-01', to: '2028-02-29' });
		expect(periodRange('2026-Q4')).toEqual({ from: '2026-10-01', to: '2026-12-31' });
		expect(periodRange('2026')).toEqual({ from: '2026-01-01', to: '2026-12-31' });
	});

	it('moves across years', () => {
		expect(shiftPeriod('2026-12', 1)).toBe('2027-01');
		expect(shiftPeriod('2026-Q1', -1)).toBe('2025-Q4');
		expect(shiftPeriod('2026', -1)).toBe('2025');
	});

	it('has names', () => {
		expect(formatPeriod('2026-12', 'en')).toBe('December 2026');
		expect(formatPeriod('2026-Q4', 'uk')).toBe('4 квартал 2026');
	});

	it('compares a finished period with the whole previous one', () => {
		const expected = { from: '2026-10-01', to: '2026-10-31', partial: false };
		expect(comparisonRange('2026-11', '2026-12-29')).toEqual(expected);
		expect(comparisonRange('2026-11', '2026-11-30')).toEqual(expected);
	});

	it('compares an unfinished period with the same part of the previous one', () => {
		const to = (key: string, today: string) => comparisonRange(key, today).to;
		expect(to('2026-12', '2026-12-10')).toBe('2026-11-10');
		expect(to('2027-03', '2027-03-30')).toBe('2027-02-28');
		expect(to('2026-Q4', '2026-11-15')).toBe('2026-08-15');
		expect(to('2026', '2026-05-15')).toBe('2025-05-15');
	});
});

describe('spending groups', () => {
	const categories = new Map(
		(
			[
				[1, null, 'expense'],
				[2, 1, 'expense'],
				[3, 1, 'expense'],
				[4, null, 'expense'],
				[5, null, 'income']
			] as const
		).map(([id, parent_id, type]) => [id, { id, parent_id, type } as CategoryRead])
	);
	const row = (category_id: number, amount_uah: string) => ({
		category_id,
		amount_uah,
		transactions: 1
	});

	it('adds subcategories and compares with the previous period', () => {
		const now = [row(5, '900.00'), row(4, '40.00'), row(2, '30.10'), row(3, '20.20'), row(1, '1.00')];
		const groups = groupSpending(now, [row(2, '10.00'), row(3, '5.00')], categories);
		expect(groups).toMatchObject([
			{ id: 1, amount: '51.30', previous: '15.00', transactions: 3 },
			{ id: 4, amount: '40.00', previous: '0.00', children: [] }
		]);
		expect(groups[0].children.map((c) => [c.id, c.amount, c.previous])).toEqual([
			[2, '30.10', '10.00'],
			[3, '20.20', '5.00'],
			[1, '1.00', '0.00']
		]);
	});

	it('keeps bars inside the chart', () => {
		expect(shareOf('50.00', '200.00')).toBe(25);
		expect(shareOf('-5.00', '200.00')).toBe(0);
		expect(shareOf('5.00', '0.00')).toBe(0);
	});
});
