<script lang="ts">
	import '../app.css';
	import { page } from '$app/state';
	import favicon from '#lib/assets/favicon.svg';
	import { auth } from '#lib/auth.svelte.js';
	import { view, type ViewCurrency } from '#lib/currency.svelte.js';
	import { books } from '#lib/books.svelte.js';
	import PageFrame from '#lib/components/PageFrame.svelte';
	import LanguageSwitch from '#lib/components/LanguageSwitch.svelte';
	import LoginForm from '#lib/components/LoginForm.svelte';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { pageOf, sectionOf, SECTIONS } from '#lib/sections.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const CURRENCIES: [ViewCurrency, string][] = [
		['UAH', '₴'],
		['USD', '$']
	];
	let listed = $derived(pageOf(page.url.pathname));
	let section = $derived(sectionOf(page.url.pathname));
	// Taxes are only ever in hryvnias, and an account keeps its own currency.
	let hasTotals = $derived(auth.loggedIn && ['/', '/transactions', '/accounts', '/debts', '/investments', '/investments/assets', '/investments/market', '/report'].includes(page.url.pathname) || ['/categories/[id]', '/investments/assets/[id]'].includes(page.route.id ?? ''));
	let loading = $state(books.load());

	function loggedIn() {
		auth.loggedIn = true;
		loading = books.load();
	}

	$effect(() => {
		document.documentElement.lang = i18n.language;
	});
</script>

<svelte:head>
	<title>Skarb</title>
	<link rel="icon" href={favicon} />
</svelte:head>

<header class="border-b border-line bg-card print:hidden">
	<div class="mx-auto flex min-h-14 max-w-4xl items-center gap-1 px-4">
		<img src={favicon} alt="Skarb" class="mr-1 size-7 sm:mr-2" />
		{#if auth.loggedIn}
			<nav class="flex" aria-label={t('sections')}>
				{#each SECTIONS as { name, home } (name)}
					<a
						href={home}
						aria-current={section?.name === name ? 'true' : undefined}
						class="border-b-2 border-transparent px-2 py-4 font-medium text-muted aria-[current=true]:border-accent aria-[current=true]:text-ink sm:px-3"
					>
						{t(name)}
					</a>
				{/each}
			</nav>
		{/if}
		<div class="ml-auto flex text-sm">
			{#if hasTotals}
				<div class="flex items-center gap-1" role="group" aria-label={t('currency')}>
					{#each CURRENCIES as [currency, symbol] (currency)}
						<button
							type="button"
							aria-label={currency}
							aria-pressed={view.currency === currency}
							onclick={() => view.set(currency)}
							class="size-9 cursor-pointer rounded-md text-base text-muted aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-accent-ink"
						>
							{symbol}
						</button>
					{/each}
				</div>
			{/if}
			{#if !auth.loggedIn}<LanguageSwitch />{/if}
		</div>
	</div>
	{#if auth.loggedIn && section && section.pages.length > 1}
		<nav class="border-t border-line" aria-label={t('pages')}>
			<div class="mx-auto flex max-w-4xl gap-1 overflow-x-auto px-3">
				{#each section.pages as { href, name } (href)}
					<a
						{href}
						aria-current={listed?.href === href ? 'page' : undefined}
						class="flex min-h-11 items-center rounded-md px-1.5 text-sm whitespace-nowrap text-muted aria-[current=page]:font-semibold aria-[current=page]:text-accent sm:px-3"
					>
						{t(name)}
					</a>
				{/each}
			</div>
		</nav>
	{/if}
</header>

<main class="mx-auto max-w-4xl px-4 py-6 print:max-w-none print:p-0">
	{#if !auth.loggedIn}
		<LoginForm onloggedin={loggedIn} />
	{:else}
		{#await loading}
			<p class="text-muted">{t('loading')}</p>
		{:then}
			{#if books.drafts.length && page.url.pathname !== '/drafts'}
				<a href="/drafts" class="card mb-4 block p-3 font-medium text-accent print:hidden">{t('draftsWaiting', { count: String(books.drafts.length) })}</a>
			{/if}
			<PageFrame>{@render children()}</PageFrame>
		{:catch error}
			<p role="alert" class="mb-4 text-danger">{error.message}</p>
			<button type="button" class="button" onclick={() => (loading = books.load())}>{t('retry')}</button>
		{/await}
	{/if}
</main>
