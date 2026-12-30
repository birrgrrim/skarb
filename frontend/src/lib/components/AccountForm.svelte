<script lang="ts">
	import {
		archiveAccount,
		createAccount,
		updateAccount,
		type AccountRead
	} from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import Dialog from '#lib/components/Dialog.svelte';
	import { t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		account: AccountRead | null;
		onclose: () => void;
		onsaved: () => void;
	}
	let { account, onclose, onsaved }: Props = $props();

	const CURRENCIES = ['UAH', 'USD', 'EUR', 'GBP', 'PLN', 'CHF', 'CZK', 'JPY'];

	const initial = () => ({
		type: (account?.type ?? 'asset') as 'asset' | 'liability',
		currency: account?.currency ?? 'UAH',
		name: account?.name ?? '',
		institution: account?.institution ?? '',
		holder_id: account?.holder_id ?? null,
		is_business: account?.is_business ?? false,
		purpose: account?.purpose ?? 'everyday',
		holds_securities: account?.holds_securities ?? false
	});
	let form = $state(initial());
	let canHoldSecurities = $derived(form.type === 'asset' && form.currency === 'UAH' && (form.purpose === 'investment' || !!account?.holds_securities));
	let busy = $state(false);
	let problem = $state('');

	async function run(action: () => Promise<unknown>) {
		busy = true;
		problem = '';
		try {
			await action();
			onsaved();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}

	function save(event: SubmitEvent) {
		event.preventDefault();
		const { type, currency, ...rest } = form;
		const fields = {
			...rest,
			institution: rest.institution.trim() || null,
			holds_securities: canHoldSecurities && rest.holds_securities
		};
		run(() =>
			account
				? unwrap(updateAccount({ path: { account_id: account.id }, body: fields }))
				: unwrap(createAccount({ body: { type, currency, ...fields } }))
		);
	}
</script>

<Dialog title={account ? account.name : t('addAccount')} {onclose}>
	<form onsubmit={save} class="space-y-4">
		<label class="block">
			<span class="label">{t('name')}</span>
			<input class="field" required bind:value={form.name} />
		</label>
		{#if !account}
			<div class="grid gap-3 sm:grid-cols-2">
				<label>
					<span class="label">{t('accountType')}</span>
					<select class="field" bind:value={form.type}>
						<option value="asset">{t('assetType')}</option>
						<option value="liability">{t('liabilityType')}</option>
					</select>
				</label>
				<label>
					<span class="label">{t('currency')}</span>
					<select class="field" bind:value={form.currency}>
						{#each CURRENCIES as currency (currency)}<option>{currency}</option>{/each}
					</select>
				</label>
			</div>
		{/if}
		<div class="grid gap-3 sm:grid-cols-2">
			<label>
				<span class="label">{t('bank')}</span>
				<input class="field" bind:value={form.institution} />
			</label>
			<label>
				<span class="label">{t('holder')}</span>
				<select class="field" bind:value={form.holder_id}>
					<option value={null}>{t('nobody')}</option>
					{#each books.people as person (person.id)}<option value={person.id}>{person.name}</option>{/each}
				</select>
			</label>
		</div>
		<label class="block">
			<span class="label">{t('purpose')}</span>
			<select class="field" bind:value={form.purpose}>
				{#each ['everyday', 'investment', 'debt'] as const as purpose (purpose)}
					<option value={purpose}>{t(`purpose_${purpose}`)}</option>
				{/each}
			</select>
		</label>
		{#if canHoldSecurities}
			<label class="flex min-h-11 items-center gap-3">
				<input type="checkbox" class="size-5 accent-accent" bind:checked={form.holds_securities} />
				{t('holdsSecurities')}
			</label>
		{/if}
		<label class="flex min-h-11 items-center gap-3">
			<input type="checkbox" class="size-5 accent-accent" bind:checked={form.is_business} />
			{t('businessAccount')}
		</label>
		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex gap-2 border-t border-line pt-4">
			{#if account}
				<button type="button" class="button" disabled={busy} onclick={() => run(() => unwrap(archiveAccount({ path: { account_id: account.id } })))}>
					{t('archive')}
				</button>
			{/if}
			<button class="button-primary ml-auto min-w-32" disabled={busy || !form.name.trim()}>{t('save')}</button>
		</div>
	</form>
</Dialog>
