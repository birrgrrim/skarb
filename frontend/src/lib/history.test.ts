import { describe, expect, it } from 'vitest';
import { accountChanges, averageMonth } from '#lib/history.js';

describe('averageMonth', () => {
	const rows = (...amounts: string[]) => amounts.map((amount, i) => ({ month: `2026-0${i + 1}-01`, amount }));

	it('starts with the first month that has something and skips the current one', () => {
		expect(averageMonth(rows('0.00', '10.00', '0.00', '20.00', '3.00'), '2026-05-10')).toBe('10.00');
	});
	it('uses the current month when there is no other', () => {
		expect(averageMonth(rows('0.00', '5.00'), '2026-02-10')).toBe('5.00');
		expect(averageMonth(rows('0.00'), '2026-02-10')).toBe('0.00');
	});
});

it('adds up the months of an account', () => {
	const month = (opening: string, received: string, sent: string, closing: string) => ({ month: '', opening, received, sent, corrections: '0.00', closing });
	expect(accountChanges([month('5.00', '10.00', '-3.00', '12.00'), month('12.00', '0.00', '-20.00', '-8.00')])).toEqual({
		opening: '5.00',
		received: '10.00',
		sent: '-23.00',
		corrections: '0.00',
		closing: '-8.00'
	});
});
