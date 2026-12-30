<script lang="ts">
	import { t, type Key } from '#lib/i18n.svelte.js';

	let { title, plan }: { title: Key; plan: Key } = $props();
</script>

<h1 class="mb-4 text-xl font-semibold sm:text-2xl">{t(title)}</h1>
<section class="card p-6">
	<p class="mb-1 font-medium">{t('comingSoon')}</p>
	<p class="text-muted">{t(plan)}</p>
</section>
