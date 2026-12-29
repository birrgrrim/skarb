/** Translates between stored postings and what the screens show and edit. */

import type {
	AccountRead,
	CategoryRead,
	CreateTransactionData,
	PostingRead,
	TransactionRead
} from '#lib/api/index.js';
import { absolute, isNegative, negate, parseAmount, parseBalance } from '#lib/format.js';

export type Operation = CreateTransactionData['body'];
export type Kind = Operation['kind'];
type Accounts = ReadonlyMap<number, AccountRead>;
type Categories = ReadonlyMap<number, CategoryRead>;

/** Written by a balance check, not by the user. */
export const CORRECTION_SOURCE = 'balance-check';

/** Anything with postings: a recorded transaction or a draft of one. */
export type Entry = Pick<TransactionRead, 'date' | 'counterparty_id' | 'note' | 'tag_ids' | 'postings'>;

export type Summary =
	| { kind: 'expense' | 'income'; money: PostingRead; lines: PostingRead[] }
	| { kind: 'transfer'; from: PostingRead; to: PostingRead; fee?: PostingRead }
	| { kind: 'other'; money?: PostingRead };

export function summarize(
	transaction: Pick<Entry, 'postings'>,
	accounts: Accounts,
	categories: Categories
): Summary {
	const money = transaction.postings.filter((p) => accounts.has(p.account_id));
	const lines = transaction.postings.filter((p) => categories.has(p.account_id));
	const known = money.length + lines.length === transaction.postings.length;

	if (known && money.length === 1) {
		const types = new Set(lines.map((line) => categories.get(line.account_id)?.type));
		const [type] = types;
		if (types.size === 1 && (type === 'expense' || type === 'income')) {
			return { kind: type, money: money[0], lines };
		}
	}
	if (known && money.length === 2 && lines.length <= 1) {
		const from = money.find((p) => isNegative(p.amount));
		const to = money.find((p) => !isNegative(p.amount));
		if (from && to) return { kind: 'transfer', from, to, fee: lines[0] };
	}
	return { kind: 'other', money: money[0] };
}

export interface FormLine {
	categoryId: number | null;
	amount: string;
	personId: number | null;
}

/** Everything the form edits, as typed by the user. */
export interface FormState {
	kind: Kind;
	date: string;
	accountId: number | null;
	toAccountId: number | null;
	currency: string;
	lines: FormLine[];
	/** The amount in the other currency: charged, credited or received. */
	otherAmount: string;
	rate: string;
	feeAmount: string;
	feeCategoryId: number | null;
	counterparty: string;
	note: string;
	tagIds: number[];
}

export function emptyLine(): FormLine {
	return { categoryId: null, amount: '', personId: null };
}

export function emptyForm(date: string, account: AccountRead | undefined): FormState {
	return {
		kind: 'expense',
		date,
		accountId: account?.id ?? null,
		toAccountId: null,
		currency: account?.currency ?? 'UAH',
		lines: [emptyLine()],
		otherAmount: '',
		rate: '',
		feeAmount: '',
		feeCategoryId: null,
		counterparty: '',
		note: '',
		tagIds: []
	};
}

/** Null when the transaction has a shape the form cannot represent. */
export function formFromTransaction(
	transaction: Entry,
	summary: Summary,
	counterparty: string
): FormState | null {
	if (summary.kind === 'other') return null;
	const shared = {
		...emptyForm(transaction.date, undefined),
		kind: summary.kind,
		counterparty,
		note: transaction.note,
		tagIds: [...transaction.tag_ids]
	};
	if (summary.kind === 'transfer') {
		const { from, to, fee } = summary;
		return {
			...shared,
			accountId: from.account_id,
			toAccountId: to.account_id,
			currency: from.currency,
			lines: [
				{ ...emptyLine(), amount: subtract(absolute(from.amount), fee ? fee.amount : '0') }
			],
			otherAmount: from.currency === to.currency ? '' : to.amount,
			rate: from.currency === to.currency ? impliedRate(to) : '',
			feeAmount: fee?.amount ?? '',
			feeCategoryId: fee?.account_id ?? null
		};
	}
	const { money, lines } = summary;
	const sameCurrency = lines[0].currency === money.currency;
	return {
		...shared,
		accountId: money.account_id,
		currency: lines[0].currency,
		lines: lines.map((line) => ({
			categoryId: line.account_id,
			// One part can be deducted from the others.
			amount: summary.kind === 'income' ? negate(line.amount) : line.amount,
			personId: line.person_id
		})),
		otherAmount: sameCurrency ? '' : absolute(money.amount),
		rate: sameCurrency ? impliedRate(money) : ''
	};
}

/** The rate a foreign amount was valued at. Rates have four decimal places. */
function impliedRate(posting: PostingRead): string {
	if (posting.currency === 'UAH') return '';
	return (Number(posting.amount_uah) / Number(posting.amount)).toFixed(4);
}

/** Exact subtraction of decimal strings. */
export function subtract(a: string, b: string): string {
	const places = Math.max(a.split('.')[1]?.length ?? 0, b.split('.')[1]?.length ?? 0);
	const units = (value: string) => {
		const [whole, fraction = ''] = value.split('.');
		return BigInt(whole + fraction.padEnd(places, '0'));
	};
	const digits = String(units(a) - units(b)).padStart(places + 1, '0');
	return places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits;
}

/** Null when something required is missing or malformed. */
export function operationFromForm(
	form: FormState,
	accounts: Accounts,
	counterpartyId: number | null
): Operation | null {
	const account = accounts.get(form.accountId ?? -1);
	if (!account || !form.date) return null;

	const invalid = [form.otherAmount, form.rate, form.feeAmount].some(
		(value) => value.trim() !== '' && parseAmount(value) === null
	);
	if (invalid) return null;
	const other = parseAmount(form.otherAmount);
	const rate = parseAmount(form.rate);
	const shared = {
		date: form.date,
		counterparty_id: counterpartyId,
		note: form.note,
		tag_ids: form.tagIds
	};

	if (form.kind === 'transfer') {
		const target = accounts.get(form.toAccountId ?? -1);
		const amount = parseAmount(form.lines[0].amount);
		const fee = parseAmount(form.feeAmount);
		if (!target || target.id === account.id || !amount) return null;
		if (fee && form.feeCategoryId === null) return null;
		const exchange = target.currency !== account.currency;
		if (exchange && !other && !rate) return null;
		return {
			...shared,
			kind: 'transfer',
			from_account_id: account.id,
			to_account_id: target.id,
			amount,
			received_amount: exchange ? other : null,
			rate: rateFor(exchange, other, rate, account.currency),
			fee: fee ? { category_id: form.feeCategoryId!, amount: fee } : null
		};
	}

	const lines = [];
	for (const line of form.lines) {
		const amount = parseBalance(line.amount);
		if (line.categoryId === null || !amount || amount === '0') return null;
		lines.push({ category_id: line.categoryId, amount, person_id: line.personId });
	}
	const exchange = form.currency !== account.currency;
	if (exchange && !other && !rate) return null;
	return {
		...shared,
		kind: form.kind,
		account_id: account.id,
		lines,
		currency: form.currency,
		account_amount: exchange ? other : null,
		rate: rateFor(exchange, other, rate, account.currency)
	};
}

/** The API takes the exact amount or a rate, never both, and no rate for plain UAH. */
function rateFor(
	exchange: boolean,
	other: string | null,
	rate: string | null,
	accountCurrency: string
): string | null {
	if (exchange) return other ? null : rate;
	return accountCurrency === 'UAH' ? null : rate;
}
