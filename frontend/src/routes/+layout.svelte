<script lang="ts">
	import '../app.css';
	import { page } from '$app/state';
	import favicon from '#lib/assets/favicon.svg';
	import { logout } from '#lib/api/index.js';
	import { auth } from '#lib/auth.svelte.js';
	import { view, type ViewCurrency } from '#lib/currency.svelte.js';
	import { books } from '#lib/books.svelte.js';
	import BackupStatus from '#lib/components/BackupStatus.svelte';
	import LoginForm from '#lib/components/LoginForm.svelte';
	import { i18n, t, type Language } from '#lib/i18n.svelte.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const LANGUAGES: [Language, string][] = [
		['uk', 'УКР'],
		['en', 'ENG']
	];
	const CURRENCIES: [ViewCurrency, string][] = [
		['UAH', '₴'],
		['USD', '$']
	];
	// Taxes are only ever in hryvnias.
	let hasTotals = $derived(auth.loggedIn && ['/', '/transactions', '/accounts', '/investments'].includes(page.url.pathname));
	let loading = $state(books.load());

	function loggedIn() {
		auth.loggedIn = true;
		loading = books.load();
	}

	async function logOut() {
		const { response } = await logout();
		// Reload, so that nothing stays in memory.
		if (response?.ok) location.assign('/');
	}

	$effect(() => {
		document.documentElement.lang = i18n.language;
	});
</script>

<svelte:head>
	<title>Skarb</title>
	<link rel="icon" href={favicon} />
</svelte:head>

<header class="border-b border-line bg-card">
	<div class="mx-auto flex max-w-4xl flex-wrap items-center gap-1 px-4">
		<img src={favicon} alt="Skarb" class="mr-2 size-7" />
		<nav class="flex max-sm:order-last max-sm:w-full max-sm:justify-between">
			{#each auth.loggedIn ? ([['/', 'overview'], ['/transactions', 'transactions'], ['/accounts', 'accounts'], ['/investments', 'investments'], ['/taxes', 'taxes']] as const) : [] as [href, key] (href)}
				<a
					{href}
					aria-current={page.url.pathname === href ? 'page' : undefined}
					class="border-b-2 border-transparent px-1 py-4 max-sm:py-2 sm:px-3 font-medium text-muted aria-[current=page]:border-accent aria-[current=page]:text-ink"
				>
					{t(key)}
				</a>
			{/each}
		</nav>
		<div class="ml-auto flex text-sm">
			{#if hasTotals}
				<div class="mr-3 flex items-center gap-1" role="group" aria-label={t('currency')}>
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
			{#each LANGUAGES as [language, label] (language)}
				<button
					type="button"
					aria-pressed={i18n.language === language}
					onclick={() => i18n.set(language)}
					class="min-h-11 cursor-pointer px-1 text-muted sm:px-2 aria-pressed:font-semibold aria-pressed:text-ink"
				>
					{label}
				</button>
			{/each}
			{#if auth.loggedIn}
				<button type="button" class="min-h-11 cursor-pointer pl-2 text-muted sm:pl-3" onclick={logOut}>{t('logOut')}</button>
			{/if}
		</div>
	</div>
</header>

<main class="mx-auto max-w-4xl px-4 py-6">
	{#if !auth.loggedIn}
		<LoginForm onloggedin={loggedIn} />
	{:else}
		{#await loading}
			<p class="text-muted">{t('loading')}</p>
		{:then}
			{#if books.drafts.length && page.url.pathname !== '/drafts'}
				<a href="/drafts" class="card mb-4 block p-3 font-medium text-accent">{t('draftsWaiting', { count: String(books.drafts.length) })}</a>
			{/if}
			<BackupStatus>{@render children()}</BackupStatus>
		{:catch error}
			<p role="alert" class="mb-4 text-danger">{error.message}</p>
			<button type="button" class="button" onclick={() => (loading = books.load())}>{t('retry')}</button>
		{/await}
	{/if}
</main>
