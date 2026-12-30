<script lang="ts">
	import { i18n, t, type Language } from '#lib/i18n.svelte.js';

	const LANGUAGES: [Language, string][] = [
		['uk', 'УКР'],
		['en', 'ENG']
	];
</script>

<div class="flex" role="group" aria-label={t('language')}>
	{#each LANGUAGES as [language, label] (language)}
		<button
			type="button"
			aria-pressed={i18n.language === language}
			onclick={() => i18n.set(language)}
			class="min-h-11 cursor-pointer px-2 text-sm text-muted aria-pressed:font-semibold aria-pressed:text-ink"
		>
			{label}
		</button>
	{/each}
</div>
