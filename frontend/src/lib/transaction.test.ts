import { describe, expect, it } from 'vitest';
import type { AccountRead, CategoryRead, PostingRead, TransactionRead } from '#lib/api/index.js';
import { addMoney, formatMoney, negate, parseAmount, parseBalance } from '#lib/format.js';
import {
	emptyForm,
	formFromTransaction,
	operationFromForm,
	subtract,
	summarize
} from '#lib/transaction.js';

const accounts = new Map(
	(
		[
			[1, 'UAH'],
			[2, 'USD'],
			[3, 'UAH']
		] as const
	).map(([id, currency]) => [id, { id, currency } as AccountRead])
);
const categories = new Map(
	(
		[
			[10, 'expense'],
			[11, 'expense'],
			[12, 'income']
		] as const
	).map(([id, type]) => [id, { id, type } as CategoryRead])
);

function posting(account_id: number, amount: string, currency = 'UAH', uah = amount): PostingRead {
	return { account_id, amount, currency, amount_uah: uah, person_id: null };
}

function transaction(...postings: PostingRead[]): TransactionRead {
	return {
		id: 1,
		date: '2026-01-15',
		counterparty_id: null,
		note: 'note',
		tag_ids: [5],
		source: 'manual',
		postings
	};
}

/** What the form would send back if the user saved without changes. */
function roundTrip(...postings: PostingRead[]) {
	const row = transaction(...postings);
	const form = formFromTransaction(row, summarize(row, accounts, categories), '');
	return form && operationFromForm(form, accounts, null);
}

describe('saving an unchanged transaction', () => {
	it('keeps a deducted part', () => {
		const expense = roundTrip(posting(1, '-90.00'), posting(10, '120.00'), posting(11, '-30.00'));
		expect(expense).toMatchObject({ lines: [{ amount: '120.00' }, { amount: '-30.00' }] });
		const income = roundTrip(posting(1, '90.00'), posting(12, '-120.00'), posting(12, '30.00'));
		expect(income).toMatchObject({ lines: [{ amount: '120.00' }, { amount: '-30.00' }] });
	});

	it('keeps a split expense', () => {
		const result = roundTrip(posting(1, '-30.50'), posting(10, '20.50'), posting(11, '10.00'));
		expect(result).toMatchObject({
			kind: 'expense',
			account_id: 1,
			note: 'note',
			tag_ids: [5],
			rate: null,
			account_amount: null,
			lines: [
				{ category_id: 10, amount: '20.50' },
				{ category_id: 11, amount: '10.00' }
			]
		});
	});

	it('keeps the exact charge of a foreign purchase', () => {
		const result = roundTrip(posting(1, '-881.32'), posting(10, '19.33', 'USD', '881.32'));
		expect(result).toMatchObject({ currency: 'USD', account_amount: '881.32', rate: null });
	});

	it('keeps the rate of foreign income', () => {
		const result = roundTrip(
			posting(2, '1000.00', 'USD', '45074.40'),
			posting(12, '-1000.00', 'USD', '-45074.40')
		);
		expect(result).toMatchObject({ kind: 'income', rate: '45.0744', account_amount: null });
	});

	it('keeps an exchange with a fee', () => {
		const result = roundTrip(
			posting(2, '-1002.00', 'USD', '-44589.00'),
			posting(1, '44500.00'),
			posting(10, '2.00', 'USD', '89.00')
		);
		expect(result).toMatchObject({
			kind: 'transfer',
			from_account_id: 2,
			to_account_id: 1,
			amount: '1000.00',
			received_amount: '44500.00',
			rate: null,
			fee: { category_id: 10, amount: '2.00' }
		});
	});

	it('refuses postings outside accounts and categories', () => {
		expect(roundTrip(posting(1, '5.00'), posting(99, '-5.00'))).toBeNull();
	});
});

describe('incomplete form', () => {
	const form = { ...emptyForm('2026-01-15', accounts.get(1)) };
	const line = { categoryId: 10, amount: '5', personId: null };

	it.each([
		['no category', { lines: [{ ...line, categoryId: null }] }],
		['bad amount', { lines: [{ ...line, amount: 'abc' }] }],
		['zero amount', { lines: [{ ...line, amount: '0,00' }] }],
		['bad rate', { lines: [line], rate: 'x' }],
		['foreign currency without amount or rate', { lines: [line], currency: 'USD' }],
		['transfer to itself', { kind: 'transfer' as const, lines: [line], toAccountId: 1 }],
		['no date', { lines: [line], date: '' }]
	])('is not sent: %s', (_, change) => {
		expect(operationFromForm({ ...form, ...change }, accounts, null)).toBeNull();
	});

	it('is sent once complete', () => {
		expect(operationFromForm({ ...form, lines: [line] }, accounts, 7)).toMatchObject({
			counterparty_id: 7,
			lines: [{ amount: '5' }]
		});
	});
});

describe('formatting', () => {
	it('parses what people type', () => {
		expect(['1 234,56', '12.5', ',5', '7'].map(parseAmount)).toEqual(['1234.56', '12.5', '.5', '7']);
		expect(['', '0', '-5', '1,2,3', '1e5'].map(parseAmount)).toEqual(Array(5).fill(null));
	});

	it('parses balances', () => {
		expect(['1 234,56', '-5', '−0,5', '0', '0,00'].map(parseBalance)).toEqual([
			'1234.56',
			'-5',
			'-0.5',
			'0',
			'0'
		]);
		expect(['', '-', '--5', 'abc'].map(parseBalance)).toEqual(Array(4).fill(null));
		expect(['5', '-5', '0'].map(negate)).toEqual(['-5', '5', '0']);
	});

	it('formats without losing digits', () => {
		const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, ' ');
		expect(plain(formatMoney('-90071992547409.93', 'UAH', 'en'))).toBe('−90,071,992,547,409.93 ₴');
		expect(plain(formatMoney('1234.50', 'USD', 'uk', { plus: true }))).toBe('+1 234,50 $');
		expect(plain(formatMoney('-0.40', 'UAH', 'en', { whole: true }))).toBe('0 ₴');
	});

	it('subtracts exactly', () => {
		expect(subtract('1002.00', '2')).toBe('1000.00');
		expect(subtract('0.30', '0.1')).toBe('0.20');
	});

	it('adds exactly', () => {
		expect(addMoney('0.10', '0.20')).toBe('0.30');
		expect(addMoney('5.00', '-7.05')).toBe('-2.05');
		expect(addMoney('-0.05', '0.05')).toBe('0.00');
	});
});
