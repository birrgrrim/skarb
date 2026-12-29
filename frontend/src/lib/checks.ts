import type { AccountRead } from '#lib/api/index.js';

/** Balances are meant to be checked about once a month. */
const DAYS_BETWEEN_CHECKS = 31;

export function checkIsDue(
	account: Pick<AccountRead, 'archived' | 'last_checked'>,
	today: string
): boolean {
	if (account.archived) return false;
	if (!account.last_checked) return true;
	return (Date.parse(today) - Date.parse(account.last_checked)) / 86_400_000 > DAYS_BETWEEN_CHECKS;
}
