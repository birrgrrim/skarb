import { expect, it } from 'vitest';
import { formatIndicator, profitBar } from '#lib/market.js';

it('shows every indicator in its own unit', () => {
	const text = (indicator: Parameters<typeof formatIndicator>[0], value: string) => formatIndicator(indicator, value, 'en').replace(/\s/g, ' ');

	expect(text('usd', '44.969')).toContain('44.97');
	expect(text('gold', '3599.83')).toContain('3,600');
	expect(text('sp500', '7393.40')).toBe('7,393');
	expect(text('key_rate', '16.5')).toBe('16.5%');
	expect(text('deposit', '12.338')).toBe('12.3%');
});

it('draws profits and losses from one zero', () => {
	const all = ['30.00', '-10.00', '0.00'];

	expect(all.map((profit) => profitBar(profit, all))).toEqual([
		{ left: 25, width: 75 },
		{ left: 0, width: 25 },
		{ left: 25, width: 0 }
	]);
	expect(profitBar('0.00', ['0.00'])).toEqual({ left: 0, width: 0 });
});
