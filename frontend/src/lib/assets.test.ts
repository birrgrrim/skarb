import { expect, it } from 'vitest';
import type { AssetPeriod } from '#lib/api/index.js';
import { BONDS, CASH, gainSoFar, groupAssets } from '#lib/assets.js';

it('puts bonds together and shows cash only when there is some', () => {
	const asset = (security_id: number, kind: 'fund' | 'bond', closing: string, earned: string) => ({ security_id, kind, closing, earned }) as AssetPeriod;
	const assets = [asset(1, 'fund', '50.00', '5.00'), asset(2, 'bond', '40.00', '1.00'), asset(3, 'bond', '30.00', '-3.00')];

	const groups = groupAssets(assets, '0.50');

	expect(groups.map(({ id, amount, earned }) => [id, amount, earned])).toEqual([
		[BONDS, '70.00', '-2.00'],
		[1, '50.00', '5.00'],
		[CASH, '0.50', '0.00']
	]);
	expect(groups[0].children).toHaveLength(2);
	expect(groupAssets([], '0.00')).toEqual([]);
});

it('a gain so far is shown only without a yearly rate', () => {
	expect(gainSoFar({ yearly_return: null, cost: '200.00', profit: '3.00' })).toBeCloseTo(0.015);
	expect(gainSoFar({ yearly_return: 0.1, cost: '200.00', profit: '3.00' })).toBeNull();
	expect(gainSoFar({ yearly_return: null, cost: '0.00', profit: '3.00' })).toBeNull();
});
