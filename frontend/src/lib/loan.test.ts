import { describe, expect, it } from 'vitest';
import { loanForm, loanTerms, paidShare } from '#lib/loan.js';

const FORM = { ...loanForm(null), payment: '1 000,50', rate: '0' };

describe('loan form', () => {
	it('becomes the terms of a loan', () => {
		const terms = loanTerms({ ...FORM, laterRate: '10,9', laterFrom: '2028-10-01' });
		expect(terms).toMatchObject({ payment: '1000.50', payment_day: 1, rate: '0', later_rate: '10.9', yearly_cost: null });
		expect(loanTerms(loanForm(terms))).toEqual(terms);
	});

	it('is not complete without both a value and its date', () => {
		expect(loanTerms({ ...FORM, laterRate: '10' })).toBeNull();
		expect(loanTerms({ ...FORM, yearlyFrom: '2027-10-01' })).toBeNull();
		expect(loanTerms({ ...FORM, day: '31' })).toBeNull();
		expect(loanTerms({ ...FORM, rate: '' })).toBeNull();
	});
});

it('shows how much is paid off', () => {
	expect(paidShare({ left: '75.00', peak: '100.00' })).toBe(0.25);
	expect(paidShare({ left: '0.00', peak: '0.00' })).toBe(0);
});
