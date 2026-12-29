<script lang="ts">
	import '../app.css';
	import { page } from '$app/state';
	import favicon from '#lib/assets/favicon.svg';
	import { books } from '#lib/books.svelte.js';
	import { i18n, t, type Language } from '#lib/i18n.svelte.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const LANGUAGES: [Language, string][] = [
		['uk', 'УКР'],
		['en', 'ENG']
	];
	let loading = $state(books.load());

	$effect(() => {
		document.documentElement.lang = i18n.language;
	});
</script>

<svelte:head>
	<title>Skarb</title>
	<link rel="icon" href={favicon} />
</svelte:head>

<header class="border-b border-line bg-card">
	<div class="mx-auto flex max-w-4xl items-center gap-1 px-4">
		<img src={favicon} alt="Skarb" class="mr-2 size-7" />
		<nav class="flex">
			{#each [['/', 'transactions'], ['/accounts', 'accounts']] as const as [href, key] (href)}
				<a
					{href}
					aria-current={page.url.pathname === href ? 'page' : undefined}
					class="border-b-2 border-transparent px-3 py-4 font-medium text-muted aria-[current=page]:border-accent aria-[current=page]:text-ink"
				>
					{t(key)}
				</a>
			{/each}
		</nav>
		<div class="ml-auto flex text-sm">
			{#each LANGUAGES as [language, label] (language)}
				<button
					type="button"
					aria-pressed={i18n.language === language}
					onclick={() => i18n.set(language)}
					class="min-h-11 cursor-pointer px-2 text-muted aria-pressed:font-semibold aria-pressed:text-ink"
				>
					{label}
				</button>
			{/each}
		</div>
	</div>
</header>

<main class="mx-auto max-w-4xl px-4 py-6">
	{#await loading}
		<p class="text-muted">{t('loading')}</p>
	{:then}
		{@render children()}
	{:catch error}
		<p role="alert" class="mb-4 text-danger">{error.message}</p>
		<button type="button" class="button" onclick={() => (loading = books.load())}>{t('retry')}</button>
	{/await}
</main>
