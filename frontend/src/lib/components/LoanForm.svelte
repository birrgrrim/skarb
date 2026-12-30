<script lang="ts">
	import { deleteLoan, setLoan, type LoanRead } from '#lib/api/index.js';
	import Dialog from '#lib/components/Dialog.svelte';
	import { symbolOf } from '#lib/format.js';
	import { t } from '#lib/i18n.svelte.js';
	import { loanForm, loanTerms } from '#lib/loan.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		accountId: number;
		currency: string;
		terms: LoanRead['terms'];
		onclose: () => void;
		onsaved: () => void;
	}
	let { accountId, currency, terms, onclose, onsaved }: Props = $props();

	const initial = () => loanForm(terms);
	let form = $state(initial());
	let body = $derived(loanTerms(form));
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
	const path = () => ({ account_id: accountId });
	function save(event: SubmitEvent) {
		event.preventDefault();
		const ready = body;
		if (ready) run(() => unwrap(setLoan({ path: path(), body: ready })));
	}
</script>

{#snippet number(label: string, key: 'payment' | 'day' | 'rate' | 'laterRate' | 'yearlyCost')}
	<label>
		<span class="label">{label}</span>
		<input class="field" inputmode="decimal" autocomplete="off" bind:value={form[key]} />
	</label>
{/snippet}
{#snippet date(label: string, key: 'laterFrom' | 'yearlyFrom')}
	<label>
		<span class="label">{label}</span>
		<input class="field" type="date" bind:value={form[key]} />
	</label>
{/snippet}

<Dialog title={t('loanTerms')} {onclose}>
	<form onsubmit={save} class="space-y-4">
		<div class="grid gap-3 sm:grid-cols-2">
			{@render number(`${t('monthlyPayment')}, ${symbolOf(currency)}`, 'payment')}
			{@render number(t('paymentDay'), 'day')}
			{@render number(t('loanRate'), 'rate')}
		</div>
		<div class="grid gap-3 sm:grid-cols-2">
			{@render number(t('laterRate'), 'laterRate')}
			{@render date(t('laterRateFrom'), 'laterFrom')}
		</div>
		<div class="grid gap-3 sm:grid-cols-2">
			{@render number(`${t('yearlyCost')}, ${symbolOf(currency)}`, 'yearlyCost')}
			{@render date(t('yearlyCostFrom'), 'yearlyFrom')}
		</div>
		<p class="text-sm text-muted">{t('loanHint')}</p>
		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex gap-2 border-t border-line pt-4">
			{#if terms}
				<button type="button" class="button text-danger!" disabled={busy} onclick={() => run(() => unwrap(deleteLoan({ path: path() })))}>{t('removeCalendar')}</button>
			{/if}
			<button class="button-primary ml-auto min-w-32" disabled={busy || !body}>{t('save')}</button>
		</div>
	</form>
</Dialog>
