import { auth } from '#lib/auth.svelte.js';
import { t } from '#lib/i18n.svelte.js';

type Result<T> = { data?: T; error?: unknown; response?: Response };

/** Return the data, or throw an Error with a message fit for the user. */
export async function unwrap<T>(request: Promise<Result<T>>): Promise<T> {
	const { data, error, response } = await request;
	if (response?.ok) return data as T;
	// The layout then shows the login form.
	if (response?.status === 401) auth.loggedIn = false;
	throw new Error(describe(error));
}

function describe(error: unknown): string {
	const detail = (error as { detail?: unknown } | undefined)?.detail;
	if (typeof detail === 'string') return detail;
	if (Array.isArray(detail)) {
		return detail
			.map((item: { loc?: unknown[]; msg?: string }) => `${item.loc?.at(-1)}: ${item.msg}`)
			.join('. ');
	}
	return t('unreachable');
}
