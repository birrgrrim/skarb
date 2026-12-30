/** Where a bar starts and how long it is, in percent, when all of them share one zero. */
export function signedBar(amount: string, all: string[]): { left: number; width: number } {
	const values = all.map(Number);
	const low = Math.min(0, ...values);
	const length = Math.max(0, ...values) - low || 1;
	const value = Number(amount);
	return { left: ((Math.min(0, value) - low) / length) * 100, width: (Math.abs(value) / length) * 100 };
}
