import { expect, test } from 'vitest';
import { tradeFromForm, type TradeFormState } from './trade.js';

const form: TradeFormState = {
	kind: 'buy',
	date: '2026-01-05',
	accountId: 1,
	security: ' Some fund ',
	quantity: '1 000',
	amount: '11 670,50'
};

test('a purchase needs a quantity and an amount', () => {
	expect(tradeFromForm(form)).toEqual({
		kind: 'buy',
		date: '2026-01-05',
		account_id: 1,
		security: 'Some fund',
		quantity: '1000',
		amount: '11670.50'
	});
	expect(tradeFromForm({ ...form, quantity: '' })).toBeNull();
	expect(tradeFromForm({ ...form, amount: '' })).toBeNull();
	expect(tradeFromForm({ ...form, security: ' ' })).toBeNull();
});

test('what the kind does not have is left out', () => {
	expect(tradeFromForm({ ...form, kind: 'dividend' })).toMatchObject({ quantity: '0', amount: '11670.50' });
	expect(tradeFromForm({ ...form, kind: 'gift', amount: '' })).toMatchObject({ quantity: '1000', amount: '0' });
});
