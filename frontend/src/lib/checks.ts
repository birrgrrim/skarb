import type { AccountRead } from '#lib/api/index.js';

/** Balances are meant to be checked about once a month. */
const DAYS_BETWEEN_CHECKS = 31;

export function checkIsDue(
	account: Pick<AccountRead, 'archived' | 'last_checked' | 'value'>,
	today: string
): boolean {
	// With securities the value is calculated.
	if (account.archived || account.value !== null) return false;
	if (!account.last_checked) return true;
	return (Date.parse(today) - Date.parse(account.last_checked)) / 86_400_000 > DAYS_BETWEEN_CHECKS;
}
