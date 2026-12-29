"""Starter category tree.

Categories say what the money was for. Who it was for is recorded on the posting, so there
are no per-person categories. Transfers, savings and loan principal are not categories.
"""

from typing import NamedTuple

from skarb.models import AccountType, TaxKind


class Name(NamedTuple):
    en: str
    uk: str


class Group(NamedTuple):
    type: AccountType
    name: Name
    children: tuple[Name, ...]


DEFAULT_CATEGORIES = (
    Group(
        AccountType.EXPENSE,
        Name("Food", "Їжа"),
        (
            Name("Groceries", "Продукти"),
            Name("Coffee shops", "Кавʼярні"),
            Name("Restaurants and delivery", "Ресторани й доставка"),
            Name("Alcohol", "Алкоголь"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Home", "Дім"),
        (
            Name("Rent", "Оренда"),
            Name("Utilities", "Комунальні"),
            Name("Internet and phone", "Інтернет і звʼязок"),
            Name("Household supplies", "Побутова хімія"),
            Name("Furniture and housewares", "Меблі й посуд"),
            Name("Repairs and tools", "Ремонт та інструменти"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Car", "Авто"),
        (
            Name("Fuel", "Пальне"),
            Name("Insurance and paperwork", "Страховка й документи"),
            Name("Maintenance and tyres", "Обслуговування й шини"),
            Name("Accessories", "Аксесуари"),
            Name("Washing and parking", "Мийка й паркування"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Transport", "Транспорт"),
        (Name("Public transport", "Громадський транспорт"), Name("Taxi", "Таксі")),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Children", "Діти"),
        (
            Name("Kindergarten and school", "Садочок і школа"),
            Name("Classes", "Заняття"),
            Name("Nanny", "Няня"),
            Name("Toys", "Іграшки"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Health", "Здоровʼя"),
        (
            Name("Doctors and tests", "Лікарі й аналізи"),
            Name("Pharmacy", "Аптека"),
            Name("Sport", "Спорт"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Personal care", "Догляд за собою"),
        (Name("Hair and nails", "Стрижка й манікюр"), Name("Massage", "Масаж")),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Shopping", "Покупки"),
        (
            Name("Clothes and shoes", "Одяг і взуття"),
            Name("Electronics", "Техніка й гаджети"),
            Name("Books", "Книги"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Pets", "Тварини"),
        (
            Name("Pet food and supplies", "Корм і товари"),
            Name("Grooming", "Грумінг"),
            Name("Vet", "Ветеринар"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Leisure", "Дозвілля"),
        (
            Name("Entertainment", "Розваги"),
            Name("Games", "Ігри"),
            Name("Subscriptions", "Підписки"),
            Name("Travel", "Подорожі"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Giving", "Подарунки й донати"),
        (Name("Gifts", "Подарунки"), Name("Donations", "Донати")),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Finance", "Фінанси"),
        (
            Name("Loan interest", "Відсотки за кредитами"),
            Name("Bank fees", "Комісії банків"),
            Name("Investment taxes", "Податки з інвестицій"),
        ),
    ),
    Group(
        AccountType.EXPENSE,
        Name("Sole proprietor", "ФОП"),
        (
            Name("Single tax", "Єдиний податок"),
            Name("Military levy", "Військовий збір"),
            Name("Social contribution", "ЄСВ"),
            Name("Business expenses", "Витрати бізнесу"),
        ),
    ),
    Group(AccountType.EXPENSE, Name("Untracked", "Невідстежене"), ()),
    Group(
        AccountType.INCOME,
        Name("Work", "Робота"),
        (Name("Sole proprietor income", "Дохід ФОП"), Name("Salary", "Зарплата")),
    ),
    Group(
        AccountType.INCOME,
        Name("Investments", "Інвестиції"),
        (
            Name("Dividends", "Дивіденди"),
            Name("Interest and coupons", "Відсотки й купони"),
            Name("Capital gains", "Прибуток від продажу"),
        ),
    ),
    Group(
        AccountType.INCOME,
        Name("Other income", "Інші доходи"),
        (
            Name("Gifts received", "Отримані подарунки"),
            Name("Cashback", "Кешбек"),
            Name("Exchange differences", "Курсові різниці"),
        ),
    ),
)

# By English name. Payments in these categories are matched with taxes due.
TAX_CATEGORIES = {
    "Single tax": TaxKind.SINGLE,
    "Military levy": TaxKind.LEVY,
    "Social contribution": TaxKind.SOCIAL,
}
