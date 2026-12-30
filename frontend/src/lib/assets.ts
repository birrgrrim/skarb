import type { AssetPeriod, Position } from '#lib/api/index.js';
import { addMoney } from '#lib/format.js';
import type { Spending } from '#lib/overview.js';

/** Rows that are not a single asset. Real ids are positive. */
export const BONDS = -1;
export const CASH = -2;

export interface AssetGroup extends Spending {
	earned: string;
	/** Empty for a single asset. */
	children: AssetPeriod[];
}

/** Funds one by one, all bonds together, and the cash that waits at the broker. Largest first. */
export function groupAssets(assets: AssetPeriod[], cash: string): AssetGroup[] {
	const row = (id: number, amount: string, earned: string, children: AssetPeriod[] = []) => ({ id, amount, earned, children, previous: '0.00', transactions: 0 });
	const sum = (rows: AssetPeriod[], name: 'closing' | 'earned') => rows.map((asset) => asset[name]).reduce(addMoney, '0.00');
	const bonds = assets.filter((asset) => asset.kind === 'bond');
	const groups = assets.filter((asset) => asset.kind !== 'bond').map((asset) => row(asset.security_id, asset.closing, asset.earned));
	if (bonds.length) groups.push(row(BONDS, sum(bonds, 'closing'), sum(bonds, 'earned'), bonds));
	if (/[1-9]/.test(cash)) groups.push(row(CASH, cash, '0.00'));
	return groups.sort((a, b) => Number(b.amount) - Number(a.amount));
}

/** What was gained on something held too briefly for a yearly rate. 0.01 is 1%. */
export function gainSoFar(position: Pick<Position, 'yearly_return' | 'cost' | 'profit'>): number | null {
	const cost = Number(position.cost);
	return position.yearly_return === null && cost > 0 ? Number(position.profit) / cost : null;
}
