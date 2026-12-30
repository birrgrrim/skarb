import { describe, expect, it } from 'vitest';
import { pageOf, SECTIONS, sectionOf } from '#lib/sections.js';

const pages = import.meta.glob('../routes/**/+page.svelte');

describe('sections', () => {
	it('lead only to pages that exist', () => {
		const links = SECTIONS.flatMap((section) => [section.home, ...section.pages.map((page) => page.href)]);
		const missing = links.filter((href) => !(`../routes${href === '/' ? '' : href}/+page.svelte` in pages));
		expect(missing).toEqual([]);
	});

	it('are found by the page', () => {
		expect(sectionOf('/')?.name).toBe('money');
		expect(sectionOf('/investments/market')?.name).toBe('investments');
		expect(sectionOf('/drafts')).toBeUndefined();
		expect(sectionOf('/drafts/5')).toBeUndefined();
		expect(pageOf('/accounts/5')?.href).toBe('/accounts');
	});
});
