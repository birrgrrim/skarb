import { expect, it } from 'vitest';
import { signedBar } from '#lib/bars.js';

it('draws profits and losses from one zero', () => {
	const all = ['30.00', '-10.00', '0.00'];

	expect(all.map((amount) => signedBar(amount, all))).toEqual([
		{ left: 25, width: 75 },
		{ left: 0, width: 25 },
		{ left: 25, width: 0 }
	]);
	expect(signedBar('0.00', ['0.00'])).toEqual({ left: 0, width: 0 });
});
