import type { AccountMonth } from '#lib/api/index.js';
import { addMoney } from '#lib/format.js';

/**
 * An average over whole months, from the first one with anything in it.
 * The month still going on would pull it down, so it counts only when there is nothing else.
 */
export function averageMonth(months: { month: string; amount: string }[], today: string): string {
	const first = months.findIndex((row) => /[1-9]/.test(row.amount));
	if (first < 0) return '0.00';
	const started = months.slice(first);
	const whole = started.filter((row) => row.month.slice(0, 7) < today.slice(0, 7));
	const counted = whole.length ? whole : started;
	// An average is approximate anyway, so floats are fine.
	return (Number(counted.map((row) => row.amount).reduce(addMoney, '0.00')) / counted.length).toFixed(2);
}

/** Several months of an account as one. They must be in order. */
export function accountChanges(months: AccountMonth[]): Omit<AccountMonth, 'month'> {
	const total = (name: 'received' | 'sent' | 'corrections') => months.map((row) => row[name]).reduce(addMoney, '0.00');
	return {
		opening: months[0]?.opening ?? '0.00',
		received: total('received'),
		sent: total('sent'),
		corrections: total('corrections'),
		closing: months.at(-1)?.closing ?? '0.00'
	};
}
