"""A copy of Skarb with an invented household. Run with `python -m skarb.demo`.

It lives in a directory of its own and is made anew every time, so it can never touch real books.
Exchange rates and market figures are real and public. Everything else is made up, including the
securities and their prices.
"""

import argparse
import datetime as dt
import math
import shutil
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from random import Random
from typing import Any

import uvicorn
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from skarb import balances, debts, drafts, entries, taxes, trades
from skarb.accounts import account_balances, create_account, list_accounts
from skarb.auth import set_password
from skarb.categories import Language, create_default_categories, list_categories
from skarb.config import REPO_ROOT, Settings
from skarb.database import create_db_engine
from skarb.default_categories import DEFAULT_CATEGORIES
from skarb.directory import save_entry, set_reimbursed
from skarb.drafts import Proposal
from skarb.main import create_app
from skarb.market_sources import MarketSync
from skarb.migrate import upgrade_database
from skarb.models import (
    AccountPurpose,
    AccountType,
    Counterparty,
    LoanTerms,
    Person,
    Security,
    SecurityEvent,
    SecurityPrice,
    Tag,
)
from skarb.operations import Fee, Line, Operation
from skarb.periods import shift_month
from skarb.rates import rate_on, sync_rates
from skarb.rates import today as kyiv_today
from skarb.taxes import Quarter
from skarb.trades import Trade
from skarb.users import ensure_owner

DEMO_DIR = REPO_ROOT / "demo-data"
PORT = 42013
PASSWORD = "just-a-demo"  # noqa: S105
DAY = dt.timedelta(days=1)
CENT = Decimal("0.01")
MONTHS = 14

REIT = "Kashtan REIT"
ENERGY = "Sonce Energy"
# Not a real one.
BOND = "UA0000000001"
BOND_COUPON = Decimal("81.50")
LOAN_RATE = Decimal("13.9")
LOAN_PAYMENT = Decimal(14500)

_OPERATION: TypeAdapter[Operation] = TypeAdapter(Operation)


def start_of_books(today: dt.date) -> dt.date:
    """The beginning of a quarter, so that every tax is calculated on a whole one."""
    return Quarter.of(shift_month(today.replace(day=1), -MONTHS)).start


def fill(session: Session, language: Language, today: dt.date) -> None:
    """Record more than a year of an ordinary life. Needs exchange rates for all of it."""
    _Household(session, language, today).live()


class _Household:
    def __init__(self, session: Session, language: Language, today: dt.date) -> None:
        self.session = session
        self.language = language
        self.today = today
        self.start = start_of_books(today)
        self.user = ensure_owner(session)
        # Always the same life, as long as the day is the same.
        self.random = Random(7)  # noqa: S311
        self.plan: list[tuple[dt.date, Callable[[dt.date], None]]] = []
        self.shops: dict[str, int] = {}

        create_default_categories(session, self.user, language)
        ids = {(row.type, row.name): row.id for row in list_categories(session, self.user)}
        self.categories = {
            name.en: ids[group.type, getattr(name, language)]
            for group in DEFAULT_CATEGORIES
            for name in (group.name, *group.children)
        }
        self.marko = self._person("Marko", "Марко")
        self.daryna = self._person("Daryna", "Дарина")
        self.cat = self._person("Biscuit the cat", "Кіт Бублик")
        self._open_accounts()

    def text(self, en: str, uk: str) -> str:
        return uk if self.language == "uk" else en

    def live(self) -> None:
        self._set_opening_balances()
        self._make_prices()
        month = self.start
        while month <= self.today:
            self._plan_month(month, shift_month(month, 1) - DAY)
            month = shift_month(month, 1)
        self._plan_rare_events()
        # In order, because many amounts depend on what is left on the accounts.
        for date, act in sorted(self.plan, key=lambda item: item[0]):
            if date <= self.today:
                act(date)
        self._check_balances()
        self._set_loan_terms()
        self._propose_drafts()

    # Setting up

    def _person(self, en: str, uk: str) -> int:
        return save_entry(self.session, Person, self.user, self.text(en, uk)).id

    def _account(
        self,
        name: str,
        currency: str = "UAH",
        kind: AccountType = AccountType.ASSET,
        **fields: Any,
    ) -> int:
        return create_account(self.session, self.user, kind, currency, {"name": name, **fields}).id

    def _open_accounts(self) -> None:
        bank = self.text("First Bank", "Перший банк")
        other = self.text("Riverside Bank", "Банк Набережний")
        self.main = self._account(
            self.text("Main card", "Основна картка"), institution=bank, holder_id=self.marko
        )
        self.hers = self._account(
            self.text("Daryna's card", "Картка Дарини"), institution=other, holder_id=self.daryna
        )
        self.credit = self._account(
            self.text("Credit card", "Кредитна картка"),
            kind=AccountType.LIABILITY,
            institution=bank,
            holder_id=self.marko,
        )
        self.cash = self._account(self.text("Cash", "Готівка"))
        self.business = self._account(
            self.text("Business, UAH", "ФОП, гривня"),
            institution=bank,
            holder_id=self.marko,
            is_business=True,
        )
        self.business_usd = self._account(
            self.text("Business, USD", "ФОП, долар"),
            "USD",
            institution=bank,
            holder_id=self.marko,
            is_business=True,
        )
        self.savings = self._account(
            self.text("Rainy day", "На чорний день"),
            "USD",
            institution=other,
            purpose=AccountPurpose.INVESTMENT,
        )
        self.broker = self._account(
            self.text("Broker", "Брокер"),
            purpose=AccountPurpose.INVESTMENT,
            holds_securities=True,
            holder_id=self.marko,
        )
        self.loan = self._account(
            self.text("Car loan", "Кредит на авто"),
            kind=AccountType.LIABILITY,
            institution=other,
            purpose=AccountPurpose.DEBT,
        )
        self.lent = self._account(
            self.text("Lent to Taras", "Позичили Тарасу"), purpose=AccountPurpose.DEBT
        )

    def _set_opening_balances(self) -> None:
        for account, balance in (
            (self.main, 64200),
            (self.hers, 21350),
            (self.cash, 6400),
            (self.business, 18900),
            (self.business_usd, 350),
            (self.savings, 4200),
            (self.loan, -412000),
        ):
            balances.set_balance(
                self.session, self.user, account, self.start - DAY, Decimal(balance)
            )

    def _check_balances(self) -> None:
        """As a careful owner does from time to time."""
        for account in list_accounts(self.session, self.user, include_archived=False):
            if not account.holds_securities:
                balance = self._balance(account.id)
                balances.set_balance(self.session, self.user, account.id, self.today, balance)

    def _set_loan_terms(self) -> None:
        terms = LoanTerms(
            account_id=self.loan,
            payment=int(LOAN_PAYMENT * 100),
            payment_day=12,
            rate=LOAN_RATE,
            yearly_cost=1480000,
            yearly_cost_from=shift_month(self.start, 5).replace(day=18),
        )
        debts.set_terms(self.session, self.user, terms)

    def _make_prices(self) -> None:
        self.prices: dict[str, dict[dt.date, Decimal]] = {REIT: {}, ENERGY: {}, BOND: {}}
        reit, energy = 1012.0, 486.0
        for number in range((self.today - self.start).days):
            day = self.start + number * DAY
            reit *= 1 + self.random.gauss(0.0002, 0.0006)
            energy *= 1 + 0.0002 + 0.0021 * math.sin(number / 27) + self.random.gauss(0, 0.004)
            self.prices[REIT][day] = Decimal(reit).quantize(CENT)
            self.prices[ENERGY][day] = Decimal(energy).quantize(CENT)
            if day.weekday() < 5:
                # The coupon grows for half a year and is then paid out.
                grown = Decimal(_days_since_coupon(self.start, day)) / 183 * BOND_COUPON
                self.prices[BOND][day] = (Decimal(1006) + grown).quantize(CENT)
        for name, code in ((REIT, "demo:reit"), (ENERGY, "demo:energy"), (BOND, f"nbu:{BOND}")):
            self.session.add_all(
                SecurityPrice(quote_code=code, date=day, price=price)
                for day, price in self.prices[name].items()
            )
        self.session.flush()

    # Planning

    def _at(self, date: dt.date, act: Callable[[dt.date], None]) -> None:
        self.plan.append((date, act))

    def _spend(
        self,
        date: dt.date,
        category: str,
        amount: float | Decimal,
        shop: tuple[str, str] | None = None,
        account: int | None = None,
        person: int | None = None,
        note: str = "",
        tags: tuple[int, ...] = (),
    ) -> None:
        def act(day: dt.date) -> None:
            operation = _operation(
                "expense",
                date=day,
                account_id=account or self.main,
                counterparty_id=self._shop(shop) if shop else None,
                note=note,
                tag_ids=list(tags),
                lines=[self._line(category, amount, person)],
            )
            entries.record(self.session, self.user, operation)

        self._at(date, act)

    def _line(self, category: str, amount: float | Decimal, person: int | None = None) -> Line:
        exact = Decimal(amount).quantize(CENT, ROUND_HALF_UP)
        return Line(category_id=self.categories[category], amount=exact, person_id=person)

    def _shop(self, name: tuple[str, str]) -> int:
        text = self.text(*name)
        if text not in self.shops:
            self.shops[text] = save_entry(self.session, Counterparty, self.user, text).id
        return self.shops[text]

    def _often(
        self,
        month: dt.date,
        end: dt.date,
        times: int,
        category: str,
        low: int,
        high: int,
        shops: tuple[tuple[str, str], ...],
        accounts: tuple[int, ...],
        person: int | None = None,
    ) -> None:
        for _ in range(times):
            self._spend(
                month.replace(day=self.random.randint(1, end.day)),
                category,
                self.random.randint(low, high) + self.random.choice((0, 0, 0.5, 0.9)),
                self.random.choice(shops),
                self.random.choice(accounts),
                person,
            )

    def _plan_month(self, month: dt.date, end: dt.date) -> None:
        def on(day: int) -> dt.date:
            return month.replace(day=day)

        self._at(on(4), self._pay_off_credit_card)
        self._at(on(5), self._get_paid)
        self._at(on(6), self._sell_dollars)
        self._at(on(7), self._save_and_invest)
        self._at(on(10), self._get_salary)
        self._at(on(12), self._pay_loan)
        self._at(on(15), self._withdraw_cash)
        if month.month % 3 == 1 and month > self.start:
            self._at(on(16), self._pay_taxes)

        cold = month.month in (11, 12, 1, 2, 3)
        self._spend(on(2), "Rent", 24000, ("Landlord", "Орендодавиця"))
        self._spend(
            on(18),
            "Utilities",
            self.random.randint(4100, 5200) if cold else self.random.randint(1900, 2500),
            ("City utilities", "Комунальні послуги"),
            self.hers,
        )
        self._spend(on(9), "Internet and phone", 690, ("Fibre & Mobile", "Оптика й мобільний"))
        self._spend(
            on(20), "Donations", self.random.choice((2000, 2500, 3000)), ("Drone fund", "На дрони")
        )
        self._spend(on(8), "Sport", 1450, ("Climbing gym", "Скеледром"), person=self.marko)
        self._spend(on(11), "Sport", 1200, ("Yoga studio", "Студія йоги"), self.hers, self.daryna)
        self._at(on(14), self._pay_subscriptions)

        both = (self.main, self.hers)
        food = (
            ("Corner supermarket", "Супермаркет біля дому"),
            ("Farmers' market", "Фермерський ринок"),
            ("Bakery on the square", "Пекарня на площі"),
        )
        self._often(month, end, 13, "Groceries", 320, 1900, food, both)
        cafes = (("Morning Cup", "Ранкове горня"), ("Third Wave", "Третя хвиля"))
        self._often(month, end, 9, "Coffee shops", 95, 290, cafes, (self.main, self.cash))
        places = (("Ramen Bar", "Рамен-бар"), ("Pizza & Friends", "Піца й друзі"))
        self._often(month, end, 4, "Restaurants and delivery", 480, 1500, places, (self.credit,))
        petrol = (("Petrol station", "Заправка"),)
        self._often(month, end, 2, "Fuel", 1500, 2300, petrol, (self.main,))
        taxi = (("Taxi", "Таксі"),)
        self._often(month, end, 3, "Taxi", 130, 340, taxi, (self.credit,))
        self._often(
            month, end, 2, "Pharmacy", 180, 900, (("Pharmacy", "Аптека"),), both, self.daryna
        )
        clothes = (("Linen & Wool", "Льон і вовна"), ("Trail Shoes", "Взуття для стежок"))
        self._often(
            month,
            end,
            self.random.randint(0, 2),
            "Clothes and shoes",
            900,
            3800,
            clothes,
            (self.credit,),
        )
        books = (("Bookshop", "Книгарня"),)
        self._often(month, end, 1, "Books", 280, 850, books, (self.credit,), self.marko)
        cinema = (("Cinema", "Кінотеатр"), ("Concert hall", "Концертна зала"))
        self._often(month, end, 2, "Entertainment", 320, 1300, cinema, (self.credit,))
        pets = (("Pet shop", "Зоомагазин"),)
        self._often(month, end, 1, "Pet food and supplies", 900, 1500, pets, both, self.cat)
        barber = (("Barber", "Барбер"), ("Beauty room", "Салон краси"))
        self._often(month, end, 2, "Hair and nails", 500, 1100, barber, (self.cash, self.hers))

    def _plan_rare_events(self) -> None:
        def month(number: int, day: int) -> dt.date:
            return shift_month(self.start, number).replace(day=day)

        trip = save_entry(
            self.session, Tag, self.user, self.text("Paid back by client", "Поверне клієнт")
        )
        set_reimbursed(self.session, self.user, trip.id, True)

        self._spend(
            month(1, 24), "Electronics", 27900, ("Gadget store", "Магазин техніки"), self.credit
        )
        self._spend(month(2, 19), "Gifts", 6800, ("Gift shop", "Крамниця подарунків"))
        self._spend(
            month(5, 18), "Insurance and paperwork", 14800, ("Insurance company", "Страхова")
        )
        self._spend(month(6, 13), "Vet", 3650, ("Vet clinic", "Ветклініка"), person=self.cat)
        self._spend(month(7, 21), "Maintenance and tyres", 9400, ("Garage", "Автосервіс"))
        self._spend(
            month(8, 9),
            "Travel",
            7200,
            ("Railway", "Залізниця"),
            tags=(trip.id,),
            note=self.text("Conference trip", "Поїздка на конференцію"),
        )
        self._spend(
            month(10, 14),
            "Travel",
            46500,
            ("Mountain cabins", "Хатинки в горах"),
            note=self.text("Two weeks in the Carpathians", "Два тижні в Карпатах"),
        )
        self._spend(
            month(12, 17), "Furniture and housewares", 21400, ("Furniture shop", "Меблевий")
        )
        self._spend(month(13, 8), "Doctors and tests", 4200, ("Clinic", "Клініка"), self.hers)

        self._at(month(3, 22), lambda day: self._move(day, self.main, self.lent, Decimal(30000)))
        for number in (6, 9, 12):
            self._at(
                month(number, 25),
                lambda day: self._move(day, self.lent, self.main, Decimal(6000)),
            )
        for number in range(2, MONTHS + 4, 3):
            self._at(month(number, 20), self._get_dividends)
        for number in range(6, MONTHS + 4, 6):
            self._at(month(number, 1), self._get_coupon)
        self._at(month(11, 23), self._sell_some_energy)

    # What happens on a day

    def _balance(self, account: int) -> Decimal:
        return Decimal(account_balances(self.session, self.user).get(account, 0)) / 100

    def _move(
        self,
        date: dt.date,
        source: int,
        target: int,
        amount: Decimal,
        received: Decimal | None = None,
        fee: Fee | None = None,
        note: str = "",
    ) -> None:
        operation = _operation(
            "transfer",
            date=date,
            from_account_id=source,
            to_account_id=target,
            amount=amount,
            received_amount=received,
            fee=fee,
            note=note,
        )
        entries.record(self.session, self.user, operation)

    def _earn(
        self, date: dt.date, account: int, category: str, amount: int, payer: tuple[str, str]
    ) -> None:
        operation = _operation(
            "income",
            date=date,
            account_id=account,
            counterparty_id=self._shop(payer),
            lines=[self._line(category, amount)],
        )
        entries.record(self.session, self.user, operation)

    def _get_paid(self, date: dt.date) -> None:
        dollars = 3400 + 100 * self.random.randint(0, 4)
        self._earn(
            date,
            self.business_usd,
            "Sole proprietor income",
            dollars,
            ("Northwind Software", "Northwind Software"),
        )
        if date.month % 4 == 0:
            self._earn(
                date, self.business, "Sole proprietor income", 18500, ("Local studio", "Студія")
            )

    def _get_salary(self, date: dt.date) -> None:
        self._earn(date, self.hers, "Salary", 41000, ("Architecture bureau", "Архітектурне бюро"))
        # What she does not need herself goes to the common card.
        spare = (self._balance(self.hers) - 32000) // 1000 * 1000
        if spare > 0:
            self._move(date, self.hers, self.main, spare)

    def _sell_dollars(self, date: dt.date) -> None:
        dollars = self._balance(self.business_usd) - 100
        # Banks buy a little below the official rate.
        rate = rate_on(self.session, "USD", date) * Decimal("0.996")
        received = (dollars * rate).quantize(CENT)
        self._move(date, self.business_usd, self.business, dollars, received)
        # The rest waits for the taxes.
        own = (self._balance(self.business) - 45000) // 100 * 100
        self._move(date, self.business, self.main, own)

    def _save_and_invest(self, date: dt.date) -> None:
        dollars = Decimal(300)
        rate = rate_on(self.session, "USD", date) * Decimal("1.006")
        self._move(date, self.main, self.savings, (dollars * rate).quantize(CENT), dollars)
        # Whatever is above a month of spending.
        spare = self._balance(self.main) - 135000
        amount = min(Decimal(70000), spare // 1000 * 1000)
        if amount <= 0:
            return
        self._move(date, self.main, self.broker, amount)
        self._buy(date, REIT, amount * Decimal("0.5"))
        self._buy(date, ENERGY, amount * Decimal("0.2"))
        self._buy(date, BOND, self._cash_at_broker())

    def _pay_loan(self, date: dt.date) -> None:
        left = -self._balance(self.loan)
        days = (date - shift_month(date, -1)).days
        interest = (left * LOAN_RATE * days / 36000).quantize(CENT, ROUND_HALF_UP)
        fee = Fee(category_id=self.categories["Loan interest"], amount=interest, person_id=None)
        self._move(date, self.main, self.loan, LOAN_PAYMENT - interest, fee=fee)

    def _pay_off_credit_card(self, date: dt.date) -> None:
        owed = -self._balance(self.credit)
        if owed > 0:
            self._move(date, self.main, self.credit, owed)

    def _withdraw_cash(self, date: dt.date) -> None:
        self._move(date, self.main, self.cash, Decimal(2500))

    def _pay_subscriptions(self, date: dt.date) -> None:
        price = Decimal("21.98")
        charged = (price * rate_on(self.session, "USD", date) * Decimal("1.01")).quantize(CENT)
        operation = _operation(
            "expense",
            date=date,
            account_id=self.credit,
            counterparty_id=self._shop(("Music & films", "Музика й кіно")),
            currency="USD",
            account_amount=charged,
            lines=[self._line("Subscriptions", price)],
        )
        entries.record(self.session, self.user, operation)

    def _pay_taxes(self, date: dt.date) -> None:
        """All that the last quarter owes."""
        ended = Quarter.of(date - 20 * DAY)
        report = taxes.year_report(self.session, self.user, ended.year, ended.end)
        if not report.quarters:
            # Earlier than the first tax rates that Skarb knows.
            return
        names = {"single": "Single tax", "levy": "Military levy", "social": "Social contribution"}
        for due in report.quarters[-1].dues:
            if due.remaining > 0:
                operation = _operation(
                    "expense",
                    date=date,
                    account_id=self.business,
                    counterparty_id=self._shop(("State treasury", "Держказначейство")),
                    lines=[self._line(names[due.kind], Decimal(due.remaining) / 100)],
                )
                entries.record(self.session, self.user, operation)

    # Securities

    def _trade(
        self, date: dt.date, kind: str, security: str, amount: Decimal, quantity: int = 0
    ) -> None:
        trade = Trade.model_validate(
            {
                "kind": kind,
                "date": date,
                "account_id": self.broker,
                "security": security,
                "quantity": quantity,
                "amount": amount.quantize(CENT, ROUND_HALF_UP),
            }
        )
        event = trades.record(self.session, self.user, trade)
        if security != BOND:
            event.security.quote_code = "demo:reit" if security == REIT else "demo:energy"

    def _price(self, security: str, date: dt.date) -> Decimal:
        """The last one known. The price of today is published tomorrow."""
        prices = self.prices[security]
        return prices[max(day for day in prices if day <= date)]

    def _held(self, security: str) -> Decimal:
        name = trades.security_name(security)
        rows = self.session.scalars(
            select(SecurityEvent.quantity)
            .join(Security, SecurityEvent.security_id == Security.id)
            .where(Security.name == name)
        )
        return sum(rows, Decimal())

    def _cash_at_broker(self) -> Decimal:
        moved = self.session.scalar(select(func.sum(SecurityEvent.amount))) or 0
        return self._balance(self.broker) + Decimal(moved) / 100

    def _buy(self, date: dt.date, security: str, budget: Decimal) -> None:
        price = self._price(security, date)
        if quantity := int(budget // price):
            self._trade(date, "buy", security, price * quantity, quantity)

    def _sell_some_energy(self, date: dt.date) -> None:
        quantity = int(self._held(ENERGY) // 4)
        self._trade(date, "sell", ENERGY, self._price(ENERGY, date) * quantity, quantity)

    def _get_dividends(self, date: dt.date) -> None:
        amount = self._held(REIT) * self._price(REIT, date) * Decimal("0.021")
        if amount:
            self._trade(date, "dividend", REIT, amount)
            self._trade(date, "tax", REIT, amount * Decimal("0.14"))

    def _get_coupon(self, date: dt.date) -> None:
        if held := self._held(BOND):
            self._trade(date, "coupon", BOND, held * BOND_COUPON)

    # Drafts

    def _propose_drafts(self) -> None:
        """As if an assistant has just read a bank statement."""
        yesterday = self.today - DAY

        def spent(
            category: str, amount: float, account: int, person: int | None = None
        ) -> Operation:
            lines = [self._line(category, amount, person)]
            return _operation("expense", date=yesterday, account_id=account, lines=lines)

        proposals = (
            Proposal(
                spent("Groceries", 1284.4, self.main),
                self.text("Farmers' market", "Фермерський ринок"),
            ),
            Proposal(
                spent("Gifts", 2150, self.main),
                self.text("Toy workshop", "Майстерня іграшок"),
                question=self.text(
                    "Is this a gift, or something for yourselves?",
                    "Це подарунок чи щось для себе?",
                ),
            ),
            Proposal(spent("Vet", 890, self.hers, self.cat), self.text("Vet clinic", "Ветклініка")),
            Proposal(
                _operation(
                    "transfer",
                    date=yesterday,
                    from_account_id=self.main,
                    to_account_id=self.hers,
                    amount=Decimal(5000),
                    note=self.text("For the weekend", "На вихідні"),
                )
            ),
        )
        for proposal in proposals:
            drafts.propose(self.session, self.user, "Claude", proposal)


def _operation(kind: str, **fields: Any) -> Operation:
    operation: Operation = _OPERATION.validate_python({"kind": kind, **fields})
    return operation


def _days_since_coupon(start: dt.date, day: dt.date) -> int:
    paid = start
    while shift_month(paid, 6) <= day:
        paid = shift_month(paid, 6)
    return (day - paid).days


def demo_settings(language: Language) -> Settings:
    """Fixed on purpose: SKARB_DATA_DIR may point to real books."""
    return Settings(
        data_dir=DEMO_DIR / language,
        offsite_dir=None,
        # Invented securities have no prices to download.
        sync_rates=False,
    )


def create_demo(settings: Settings, language: Language, today: dt.date) -> None:
    """Make the books anew, downloading public figures first."""
    if not settings.data_dir.is_relative_to(DEMO_DIR):
        raise ValueError(f"{settings.data_dir} is not a demo")
    shutil.rmtree(settings.data_dir, ignore_errors=True)
    upgrade_database(settings)
    engine = create_db_engine(settings.database_path)
    try:
        start = start_of_books(today)
        sync_rates(engine, start - 10 * DAY, today)
        MarketSync(engine, shift_month(start, -12)).run(today)
        with Session(engine) as session, session.begin():
            fill(session, language, today)
            set_password(session, ensure_owner(session), PASSWORD)
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Skarb with invented data")
    parser.add_argument("--language", choices=("en", "uk"), default="en")
    parser.add_argument("--port", type=int, default=PORT)
    options = parser.parse_args()
    settings = demo_settings(options.language)
    print("Downloading public rates and inventing a household…")
    create_demo(settings, options.language, kyiv_today())
    # Not "localhost": browsers share its cookies between ports, and this login would end the
    # one in a development server.
    print(f"Open http://127.0.0.1:{options.port} and log in with: {PASSWORD}")
    uvicorn.run(create_app(settings), host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
