import {
	listAccounts,
	listCategories,
	listCounterparties,
	listDrafts,
	listPeople,
	listTags,
	type AccountRead,
	type CategoryRead,
	type DraftRead,
	type EntryRead
} from '#lib/api/index.js';
import { unwrap } from '#lib/request.js';

function byId<T extends { id: number }>(rows: T[]): Map<number, T> {
	return new Map(rows.map((row) => [row.id, row]));
}

/** Accounts, categories and names that every screen needs. Includes archived ones. */
class Books {
	accounts = $state.raw<AccountRead[]>([]);
	categories = $state.raw<CategoryRead[]>([]);
	people = $state.raw<EntryRead[]>([]);
	counterparties = $state.raw<EntryRead[]>([]);
	tags = $state.raw<EntryRead[]>([]);
	/** Proposed by an assistant, waiting for confirmation. */
	drafts = $state.raw<DraftRead[]>([]);

	accountById = $derived(byId(this.accounts));
	categoryById = $derived(byId(this.categories));
	personById = $derived(byId(this.people));
	counterpartyById = $derived(byId(this.counterparties));
	tagById = $derived(byId(this.tags));

	async load() {
		const query = { include_archived: true };
		[this.accounts, this.categories, this.people, this.counterparties, this.tags] =
			await Promise.all([
				unwrap(listAccounts({ query })),
				unwrap(listCategories({ query })),
				unwrap(listPeople()),
				unwrap(listCounterparties()),
				unwrap(listTags()),
				this.loadDrafts()
			]);
	}

	async loadAccounts() {
		this.accounts = await unwrap(listAccounts({ query: { include_archived: true } }));
	}

	async loadDrafts() {
		this.drafts = await unwrap(listDrafts());
	}

	async loadCounterparties() {
		this.counterparties = await unwrap(listCounterparties());
	}
}

export const books = new Books();
