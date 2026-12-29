<script lang="ts">
	import type { CategoryRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import CategoryForm from '#lib/components/CategoryForm.svelte';
	import { t } from '#lib/i18n.svelte.js';

	const TYPES = [
		['expense', 'expenseCategories'],
		['income', 'incomeCategories']
	] as const;
	let editing = $state.raw<{ type: 'income' | 'expense'; category: CategoryRead | null } | null>(null);
	let active = $derived(books.categories.filter((c) => !c.archived));
	const groupsOf = (type: string) => active.filter((c) => c.type === type && c.parent_id === null);
	const childrenOf = (id: number) => active.filter((c) => c.parent_id === id);
</script>

{#snippet entry(type: 'income' | 'expense', category: CategoryRead)}
	<button type="button" class="min-h-9 cursor-pointer text-left hover:underline" aria-label="{t('edit')}: {category.name}" onclick={() => (editing = { type, category })}>{category.name}</button>
{/snippet}

<h1 class="mb-4 text-2xl font-semibold">{t('categories')}</h1>
{#each TYPES as [type, title] (type)}
	<section class="mb-6">
		<div class="mb-2 flex items-center justify-between gap-4">
			<h2 class="font-semibold">{t(title)}</h2>
			<button type="button" class="button" aria-label="{t('addCategory')}: {t(title)}" onclick={() => (editing = { type, category: null })}>+ {t('addCategory')}</button>
		</div>
		<ul class="card divide-y divide-line">
			{#each groupsOf(type) as group (group.id)}
				<li class="px-4 py-2">
					<span class="font-medium">{@render entry(type, group)}</span>
					<div class="flex flex-wrap gap-x-5 text-muted">
						{#each childrenOf(group.id) as child (child.id)}{@render entry(type, child)}{/each}
					</div>
				</li>
			{/each}
		</ul>
	</section>
{/each}

{#if editing}
	<CategoryForm {...editing} onclose={() => (editing = null)} onsaved={() => { editing = null; books.load(); }} />
{/if}
