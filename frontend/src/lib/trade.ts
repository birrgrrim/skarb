import type { TradeInput } from '#lib/api/index.js';
import { parseAmount } from '#lib/format.js';

export const TRADE_KINDS = ['buy', 'sell', 'dividend', 'coupon', 'tax', 'gift'] as const;
export type TradeKind = (typeof TRADE_KINDS)[number];

export interface TradeFormState {
	kind: TradeKind;
	date: string;
	accountId: number | null;
	security: string;
	quantity: string;
	amount: string;
}

export const hasQuantity = (kind: TradeKind) => kind === 'buy' || kind === 'sell' || kind === 'gift';

/** Null while something is missing. */
export function tradeFromForm(form: TradeFormState): TradeInput | null {
	const quantity = hasQuantity(form.kind) ? parseAmount(form.quantity) : '0';
	const amount = form.kind === 'gift' ? '0' : parseAmount(form.amount);
	const security = form.security.trim();
	if (!quantity || !amount || !security || !form.date || form.accountId === null) return null;
	return { kind: form.kind, date: form.date, account_id: form.accountId, security, quantity, amount };
}
