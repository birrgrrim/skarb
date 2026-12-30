import type { Key } from '#lib/i18n.svelte.js';

export interface Page {
	href: string;
	name: Key;
}

export interface Section {
	name: Key;
	/** Where a click on the section leads. */
	home: string;
	pages: Page[];
}

export const SECTIONS: Section[] = [
	{
		name: 'money',
		home: '/',
		pages: [
			{ href: '/', name: 'overview' },
			{ href: '/transactions', name: 'transactions' },
			{ href: '/accounts', name: 'accounts' },
			{ href: '/debts', name: 'debts' },
			{ href: '/categories', name: 'categories' }
		]
	},
	{
		name: 'businessSection',
		home: '/business/income',
		pages: [
			{ href: '/business/income', name: 'receipts' },
			{ href: '/business/taxes', name: 'taxes' }
		]
	},
	{
		name: 'investments',
		home: '/investments',
		pages: [
			{ href: '/investments', name: 'overview' },
			{ href: '/investments/transactions', name: 'transactions' },
			{ href: '/investments/assets', name: 'assets' },
			{ href: '/investments/market', name: 'market' },
			{ href: '/investments/declaration', name: 'declaration' }
		]
	},
	{ name: 'report', home: '/report', pages: [{ href: '/report', name: 'report' }] }
];

/** The page itself, or the list that a page such as /accounts/5 belongs to. */
export function pageOf(path: string): Page | undefined {
	const pages = SECTIONS.flatMap((section) => section.pages);
	return pages.find((page) => page.href === path) ?? pages.find((page) => /^\/\d+$/.test(path.replace(page.href, '')));
}

/** Pages outside the sections, such as drafts, have none. */
export function sectionOf(path: string): Section | undefined {
	const page = pageOf(path);
	return SECTIONS.find((section) => page && section.pages.includes(page));
}
