import type { LoanRead, LoanTermsWriteInput } from '#lib/api/index.js';
import { parseAmount } from '#lib/format.js';

/** What is typed into the form. */
export interface LoanFormState {
	payment: string;
	day: string;
	rate: string;
	laterRate: string;
	laterFrom: string;
	yearlyCost: string;
	yearlyFrom: string;
}

export function loanForm(terms: LoanRead['terms'] | LoanTermsWriteInput): LoanFormState {
	return {
		payment: String(terms?.payment ?? ''),
		day: String(terms?.payment_day ?? 1),
		rate: String(terms?.rate ?? ''),
		laterRate: String(terms?.later_rate ?? ''),
		laterFrom: terms?.later_rate_from ?? '',
		yearlyCost: String(terms?.yearly_cost ?? ''),
		yearlyFrom: terms?.yearly_cost_from ?? ''
	};
}

/** Null while something is missing or is not a number. An amount and its date go together. */
export function loanTerms(form: LoanFormState): LoanTermsWriteInput | null {
	const payment = parseAmount(form.payment);
	const day = Number(form.day);
	const rate = parseRate(form.rate);
	const later = pair(form.laterRate, form.laterFrom, parseRate);
	const yearly = pair(form.yearlyCost, form.yearlyFrom, parseAmount);
	if (!payment || !Number.isInteger(day) || day < 1 || day > 28 || rate === null || !later || !yearly) return null;
	return {
		payment,
		payment_day: day,
		rate,
		later_rate: later.value,
		later_rate_from: later.date,
		yearly_cost: yearly.value,
		yearly_cost_from: yearly.date
	};
}

/** Unlike an amount, a rate can be zero. */
const parseRate = (input: string) => (/^0+([.,]0*)?$/.test(input.trim()) ? '0' : parseAmount(input));

function pair(input: string, date: string, parse: (input: string) => string | null) {
	if (!input.trim() && !date) return { value: null, date: null };
	const value = parse(input);
	return value !== null && date ? { value, date } : null;
}

/** How much of a debt is paid off, from 0 to 1. Only for drawing, so floats are fine. */
export function paidShare(debt: { left: string; peak: string }): number {
	const peak = Number(debt.peak);
	return peak > 0 ? Math.min(1, Math.max(0, 1 - Number(debt.left) / peak)) : 0;
}
