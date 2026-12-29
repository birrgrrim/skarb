const en = {
	transactions: 'Transactions',
	accounts: 'Accounts',
	add: 'Add',
	edit: 'Edit',
	save: 'Save',
	delete: 'Delete',
	deleteConfirm: 'Delete for good?',
	loading: 'Loading…',
	retry: 'Try again',
	unreachable: 'The server is not responding',
	expense: 'Expense',
	income: 'Income',
	transfer: 'Transfer',
	spent: 'Spent',
	earned: 'Earned',
	count: 'Transactions',
	allTime: 'All time',
	byMonth: 'By month',
	previousMonth: 'Previous month',
	nextMonth: 'Next month',
	search: 'Search notes and names',
	allAccounts: 'All accounts',
	allCategories: 'All categories',
	everyone: 'Everyone',
	clearFilters: 'Clear filters',
	nothingFound: 'Nothing found',
	showMore: 'Show more',
	unknownAccount: 'Outside the accounts',
	amount: 'Amount',
	currency: 'Currency',
	account: 'Account',
	category: 'Category',
	choose: 'Choose…',
	forWhom: 'For whom',
	nobody: 'Not specified',
	date: 'Date',
	note: 'Note',
	counterparty: 'Shop, client or person',
	tags: 'Tags',
	addLine: 'Split across categories',
	removeLine: 'Remove line',
	from: 'From',
	to: 'To',
	fee: 'Fee',
	feeCategory: 'Fee category',
	rate: 'Rate, UAH per 1 {currency}',
	rateOptional: 'Leave empty for the NBU rate',
	charged: 'Charged, {currency}',
	credited: 'Credited, {currency}',
	received: 'Received, {currency}',
	orRate: 'Enter the amount or the rate',
	readOnly: 'This transaction was imported in a form that cannot be edited here.',
	netWorth: 'Total',
	noHolder: 'No holder',
	business: 'Business',
	debt: 'Credit',
	addAccount: 'Add account',
	name: 'Name',
	bank: 'Bank',
	holder: 'Holder',
	accountType: 'Type',
	assetType: 'Card, bank account or cash',
	liabilityType: 'Credit card or loan',
	businessAccount: 'Used for business (FOP)',
	archive: 'Archive',
	noAccounts: 'No accounts yet',
	noRate: 'no rate'
};

export type Key = keyof typeof en;

const uk: Record<Key, string> = {
	transactions: 'Операції',
	accounts: 'Рахунки',
	add: 'Додати',
	edit: 'Змінити',
	save: 'Зберегти',
	delete: 'Видалити',
	deleteConfirm: 'Видалити назавжди?',
	loading: 'Завантаження…',
	retry: 'Спробувати ще раз',
	unreachable: 'Сервер не відповідає',
	expense: 'Витрата',
	income: 'Дохід',
	transfer: 'Переказ',
	spent: 'Витрачено',
	earned: 'Отримано',
	count: 'Операцій',
	allTime: 'Весь час',
	byMonth: 'За місяць',
	previousMonth: 'Попередній місяць',
	nextMonth: 'Наступний місяць',
	search: 'Пошук у нотатках і назвах',
	allAccounts: 'Усі рахунки',
	allCategories: 'Усі категорії',
	everyone: 'Для всіх',
	clearFilters: 'Скинути фільтри',
	nothingFound: 'Нічого не знайдено',
	showMore: 'Показати ще',
	unknownAccount: 'Поза рахунками',
	amount: 'Сума',
	currency: 'Валюта',
	account: 'Рахунок',
	category: 'Категорія',
	choose: 'Обрати…',
	forWhom: 'Для кого',
	nobody: 'Не вказано',
	date: 'Дата',
	note: 'Нотатка',
	counterparty: 'Магазин, замовник чи людина',
	tags: 'Теги',
	addLine: 'Розділити на категорії',
	removeLine: 'Прибрати рядок',
	from: 'Звідки',
	to: 'Куди',
	fee: 'Комісія',
	feeCategory: 'Категорія комісії',
	rate: 'Курс, грн за 1 {currency}',
	rateOptional: 'Порожньо: курс НБУ',
	charged: 'Списано, {currency}',
	credited: 'Зараховано, {currency}',
	received: 'Отримано, {currency}',
	orRate: 'Вкажи суму або курс',
	readOnly: 'Цю операцію імпортовано у вигляді, який тут не редагується.',
	netWorth: 'Разом',
	noHolder: 'Без власника',
	business: 'ФОП',
	debt: 'Кредит',
	addAccount: 'Додати рахунок',
	name: 'Назва',
	bank: 'Банк',
	holder: 'Власник',
	accountType: 'Тип',
	assetType: 'Картка, рахунок або готівка',
	liabilityType: 'Кредитна картка або кредит',
	businessAccount: 'Рахунок ФОП',
	archive: 'В архів',
	noAccounts: 'Рахунків ще немає',
	noRate: 'немає курсу'
};

export type Language = 'en' | 'uk';
const STORAGE_KEY = 'skarb.language';

function initialLanguage(): Language {
	const saved = localStorage.getItem(STORAGE_KEY);
	if (saved === 'en' || saved === 'uk') return saved;
	return navigator.language.startsWith('uk') ? 'uk' : 'en';
}

class I18n {
	language = $state<Language>(initialLanguage());

	set(language: Language) {
		this.language = language;
		localStorage.setItem(STORAGE_KEY, language);
	}
}

export const i18n = new I18n();

export function t(key: Key, values: Record<string, string> = {}): string {
	const text = (i18n.language === 'uk' ? uk : en)[key];
	return text.replace(/\{(\w+)\}/g, (_, name: string) => values[name] ?? '');
}
