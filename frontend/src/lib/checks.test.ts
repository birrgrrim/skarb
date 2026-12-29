import { describe, expect, it } from 'vitest';
import { checkIsDue } from '#lib/checks.js';

describe('checkIsDue', () => {
	const due = (last_checked: string | null, archived = false) =>
		checkIsDue({ archived, last_checked }, '2026-03-31');

	it('asks for a check about once a month', () => {
		expect(due(null)).toBe(true);
		expect(due('2026-02-27')).toBe(true);
		expect(due('2026-02-28')).toBe(false);
		expect(due('2026-03-31')).toBe(false);
	});

	it('leaves archived accounts alone', () => {
		expect(due(null, true)).toBe(false);
	});
});
