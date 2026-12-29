<script lang="ts">
	import {
		deleteBalanceCheck,
		listBalanceChecks,
		setBalance,
		type AccountRead,
		type BalanceCheckRead
	} from '#lib/api/index.js';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import Dialog from '#lib/components/Dialog.svelte';
	import { formatDayWithYear, formatMoney, negate, parseBalance, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		account: AccountRead;
		onclose: () => void;
		onsaved: () => void;
		/** Something changed, but the dialog stays open. */
		onchanged: () => void;
	}
	let { account, onclose, onsaved, onchanged }: Props = $props();

	const today = toIsoDate(new Date());
	let date = $state(today);
	let categoryId = $state<number | null>(null);
	let busy = $state(false);
	let problem = $state('');
	let checks = $state.raw<BalanceCheckRead[]>([]);

	let isDebt = $derived(account.type === 'liability');
	// Most checks only confirm what is recorded. That is known for today, not for a past day.
	let recorded = $derived(
		date === today ? (isDebt ? negate(account.balance) : account.balance).replace('.', ',') : ''
	);
	let typed = $state<string | null>(null);
	let input = $derived(typed ?? recorded);
	let path = $derived({ account_id: account.id });
	// People type a debt as a positive number. It is stored as a negative balance.
	let balance = $derived.by(() => {
		const parsed = parseBalance(input);
		return parsed !== null && isDebt ? negate(parsed) : parsed;
	});

	async function run(action: () => Promise<unknown>) {
		busy = true;
		problem = '';
		try {
			await action();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}

	const loadChecks = async () => (checks = await unwrap(listBalanceChecks({ path })));
	$effect(() => {
		run(loadChecks);
	});

	function save(event: SubmitEvent) {
		event.preventDefault();
		if (balance === null) return;
		const body = { balance, category_id: categoryId };
		run(async () => {
			await unwrap(setBalance({ path: { ...path, date }, body }));
			onsaved();
		});
	}

	function remove(check: BalanceCheckRead) {
		run(async () => {
			await unwrap(deleteBalanceCheck({ path: { ...path, date: check.date } }));
			onchanged();
			await loadChecks();
		});
	}

	const show = (amount: string, plus = false) =>
		formatMoney(amount, account.currency, i18n.language, { plus });
</script>

<Dialog title={account.name} {onclose}>
	<form onsubmit={save} class="space-y-4">
		<p class="text-sm text-muted">{t('checkHelp')}</p>
		<label class="block">
			<span class="label">{t(isDebt ? 'realDebt' : 'realBalance')}, {account.currency}</span>
			<!-- svelte-ignore a11y_autofocus -->
			<input
				class="field text-2xl! font-semibold tabular-nums"
				inputmode="decimal"
				autocomplete="off"
				placeholder="0,00"
				autofocus
				onfocus={(event) => event.currentTarget.select()}
				bind:value={() => input, (value) => (typed = value)}
			/>
		</label>
		<p class="text-sm text-muted">{t('byRecords')}: {show(account.balance)}</p>
		<div class="grid gap-3 sm:grid-cols-2">
			<label>
				<span class="label">{t('asOf')}</span>
				<input class="field" type="date" required max={today} bind:value={date} />
			</label>
			<div>
				<span class="label">{t('countDifference')}</span>
				<CategorySelect type="expense" label={t('countDifference')} empty={t('doNotCount')} bind:value={categoryId} />
			</div>
		</div>
		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex border-t border-line pt-4">
			<button class="button-primary ml-auto min-w-32" disabled={busy || balance === null || !date}>{t('save')}</button>
		</div>
	</form>

	{#if checks.length}
		<h3 class="mt-5 mb-2 text-sm font-medium text-muted">{t('previousChecks')}</h3>
		<ul class="card divide-y divide-line">
			{#each checks as check (check.date)}
				<li class="flex items-center gap-3 px-4 py-2 tabular-nums">
					<div class="min-w-0 flex-1">
						<p class="font-medium">{show(check.balance)}</p>
						<p class="text-sm text-muted">
							{formatDayWithYear(check.date, i18n.language)} · {t('unexplained')}: {show(check.difference, true)}
						</p>
					</div>
					<button type="button" class="link min-h-11 text-sm" disabled={busy} onclick={() => remove(check)}>{t('delete')}</button>
				</li>
			{/each}
		</ul>
	{/if}
</Dialog>
