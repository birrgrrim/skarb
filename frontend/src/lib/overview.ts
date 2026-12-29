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
	const before = new Map(previous.map((row) => [row.category_id, row.amount]));
	const groupOf = (id: number) => categories.get(id)?.parent_id ?? id;
	const groups = new Map<number, SpendingGroup>();

	for (const row of current) {
		if (categories.get(row.category_id)?.type !== 'expense') continue;
		const id = groupOf(row.category_id);
		const group = groups.get(id) ?? { id, amount: '0.00', previous: '0.00', transactions: 0, children: [] };
		groups.set(id, group);
		group.amount = addMoney(group.amount, row.amount);
		group.transactions += row.transactions;
		group.children.push({
			id: row.category_id,
			amount: row.amount,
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

/** Slots of the chart palette. The rest shares one neutral colour. */
export const CHART_COLORS = 7;

export interface Slice {
	/** Null: everything that got no colour of its own. */
	id: number | null;
	amount: string;
	/** Percent of the whole ring. */
	share: number;
	start: number;
	color: string;
}

export const OTHER_COLOR = 'var(--color-chart-other)';

/**
 * The largest groups as slices of a ring. A category keeps its colour from month to month
 * unless two large ones want the same. Slices go in palette order: neighbours in the
 * palette are the ones that are easy to tell apart.
 */
export function ringSlices(groups: Spending[], categoryIds: number[]): Slice[] {
	// Refunds can make a category negative. A ring cannot show that.
	const positive = groups.filter((group) => Number(group.amount) > 0);
	const total = positive.reduce((sum, group) => sum + Number(group.amount), 0);
	const taken = new Map<number, Spending>();
	const place = (group: Spending) => Math.max(0, categoryIds.indexOf(group.id));
	// Earlier categories choose first, so that their colour does not depend on the amounts.
	for (const group of positive.slice(0, CHART_COLORS).sort((a, b) => place(a) - place(b))) {
		let slot = place(group) % CHART_COLORS;
		while (taken.has(slot)) slot = (slot + 1) % CHART_COLORS;
		taken.set(slot, group);
	}
	const parts = [...taken]
		.sort(([a], [b]) => a - b)
		.map(([slot, { id, amount }]) => ({ id: id as number | null, amount, color: `var(--color-chart-${slot + 1})` }));
	const rest = positive.slice(CHART_COLORS);
	if (rest.length) {
		const amount = rest.reduce((sum, group) => addMoney(sum, group.amount), '0.00');
		parts.push({ id: null, amount, color: OTHER_COLOR });
	}
	let start = 0;
	return parts.map((part) => {
		const slice = { ...part, share: (Number(part.amount) / total) * 100, start };
		start += slice.share;
		return slice;
	});
}
