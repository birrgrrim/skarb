import type { CategoryRead, CategoryTotal } from '#lib/api/index.js';
import { addMoney } from '#lib/format.js';

export interface Spending {
	id: number;
	amount: string;
	/** The same category in the previous period. */
	previous: string;
	transactions: number;
}

export interface SpendingGroup extends Spending {
	children: Spending[];
}

/** Expense totals as a tree, largest first. Only categories with spending in this period. */
export function groupSpending(
	current: CategoryTotal[],
	previous: CategoryTotal[],
	categories: ReadonlyMap<number, CategoryRead>
): SpendingGroup[] {
	const before = new Map(previous.map((row) => [row.category_id, row.amount_uah]));
	const groupOf = (id: number) => categories.get(id)?.parent_id ?? id;
	const groups = new Map<number, SpendingGroup>();

	for (const row of current) {
		if (categories.get(row.category_id)?.type !== 'expense') continue;
		const id = groupOf(row.category_id);
		const group = groups.get(id) ?? { id, amount: '0.00', previous: '0.00', transactions: 0, children: [] };
		groups.set(id, group);
		group.amount = addMoney(group.amount, row.amount_uah);
		group.transactions += row.transactions;
		group.children.push({
			id: row.category_id,
			amount: row.amount_uah,
			previous: before.get(row.category_id) ?? '0.00',
			transactions: row.transactions
		});
	}
	for (const [id, amount] of before) {
		const group = groups.get(groupOf(id));
		if (group) group.previous = addMoney(group.previous, amount);
	}
	for (const group of groups.values()) {
		// Nothing to unfold when everything was recorded on the group itself.
		if (group.children.every((child) => child.id === group.id)) group.children = [];
	}
	return [...groups.values()].sort((a, b) => Number(b.amount) - Number(a.amount));
}

/** Width of a bar in percent. Only for drawing, so floats are fine. */
export function shareOf(amount: string, total: string): number {
	const share = (Number(amount) / Number(total)) * 100;
	return Number.isFinite(share) ? Math.min(100, Math.max(0, share)) : 0;
}
