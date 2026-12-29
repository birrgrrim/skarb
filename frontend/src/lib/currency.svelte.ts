/** The currency that totals are shown in. Single amounts always keep their own. */

export type ViewCurrency = 'UAH' | 'USD';
const STORAGE_KEY = 'skarb.currency';

class View {
	currency = $state<ViewCurrency>(localStorage.getItem(STORAGE_KEY) === 'USD' ? 'USD' : 'UAH');

	set(currency: ViewCurrency) {
		this.currency = currency;
		localStorage.setItem(STORAGE_KEY, currency);
	}
}

export const view = new View();
