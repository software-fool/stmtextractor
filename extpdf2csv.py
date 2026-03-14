# -*- coding: utf-8 -*-
import sys
import re
from argparse import ArgumentParser
from datetime import datetime, date
from decimal import Decimal

from pathlib import Path
from typing import Any, Iterator

import pdfplumber
from pdfplumber import PDF
from pdfplumber.page import Page

class Transaction:

    def __init__(self, start_year: int, end_year: int, txdt, psdt, txid, payee, amount):
        def _day_month_to_date(s: str) -> date:
            FMT: str = "%d%b%Y"
            if start_year != end_year and s.endswith("JAN"):
                year = end_year
            else:
                year = start_year
                
            return datetime.strptime(f"{s}{year}",FMT).date()

        self._txndate = _day_month_to_date(txdt)
        self._postdate = _day_month_to_date(psdt)
        self._txn_id = txid
        self._payee = payee
        amount = amount.replace(",", "")
        raw_amount = amount[2:] if amount[0] == "-" else amount[1:]
        self._amount = Decimal(raw_amount.replace(",", ""))
        if amount[0] == "-":
            self._amount = - self.amount

    @property
    def transaction_date(self) -> date:
        return self._txndate

    @property
    def post_date(self) -> date:
        return self._postdate

    @property
    def txn_id(self) -> str:
        return self._txn_id

    @property
    def payee(self) -> str:
        return self._payee

    @property
    def amount(self) -> Decimal:
        return self._amount

    def __repr__(self):
        return f"{self._txndate} {self._payee} {self._amount}"

    def to_csv(self):
        return f"{str(self._txndate)},\"{self._payee}\",{str(self._amount)}"


def make_transaction(start_year, end_year, e):
    len_e = len(e)
    if len_e == 3:
        return Transaction(
            start_year,
            end_year,
            e[0]["txdt"],
            e[0]["psdt"],
            e[0]["txid"],
            e[1]["pay"],
            e[2]["amt"],
        )
    elif len_e == 6:
        amt = (
            Decimal(e[3]['amt'][1:].replace(",", "")) +
            Decimal(e[5]['amt'][1:].replace(",", ""))
        )
        amt_str = f"£{str(amt)}"
        return Transaction(
            start_year,
            end_year,
            e[0]["txdt"],
            e[0]["psdt"],
            e[0]["txid"],
            f"{e[1]['pay']} {e[2]['pay']} {e[4]['pay']}",
            amt_str)
    else:
        raise IndexError(f"entry is not 3 or 6 items long {e}")

                
class Statement:

    def __init__(self, stmfile: str | Path):
        self.pdfobj: PDF = pdfplumber.open(stmfile)
        self.pages: list[Page] = list(self.pdfobj.pages)
        self.creation: datetime = datetime.strptime(
            self.pdfobj.metadata["CreationDate"], "%m/%d/%Y %H:%M:%S"
        )

    @property
    def start_year(self) -> int:
        if self.creation.month == 1:
            return self.creation.year - 1
        else:
            return self.creation.year

    @property
    def end_year(self) -> int:
        return self.creation.year

    @property
    def num_pages(self) -> int:
        return len(self.pages)

    def _page(self, n: int) -> Page:
        if n >= 0 and n < self.num_pages():
            return self.pages[n]
        else:
            raise IndexError(f"cannot access page {n} of {self.num_pages}")

    @property
    def created(self) -> str:
        return str(self.creation)

    @property
    def yearmonth(self) -> tuple[int, int]:
        return (self.creation.year, self.creation.month)

    @property
    def metadata(self) -> dict[str, Any]:
        return self.pdfobj.metadata

    def read_transactions(self, skip_pages: int = 2, hdr_lines: int = 7, ftr_lines: int = 1) -> Iterator[str]:
        """Read transactions from the statement returning an transaction iterator

        This routine is the heavy lifting of the statement.  It
        considers from page 3 onwards (pages 1 and 2 are, for Tesco a
        summary page and a details of payment page which are not
        relevant to the transactions.  For other statements this may
        be wrong and can be adjusted in the call via `skip_pages`.
        For each block of extracted text, the code attempts to figure
        out what look like transactions and returns them.

        """

        prefix_re = re.compile("(?P<txdt>\\d\\d...)\\s+(?P<psdt>\\d\\d...)\\s+(?P<txid>\\d+|)", re.UNICODE)
        end_marker = re.compile("^NEWBALANCE.*?£\\s*[0-9,.]+$")
        amount_re = re.compile("(?P<amt>-?£[0-9,.]+)")
        payee_re = re.compile("(?P<pay>[^£]+)")

        end_year = self.creation.year
        start_year = self.creation.year
        if self.creation.month == 1:
            start_year = end_year - 1

        entry = []
        for page in self.pages[skip_pages:]:
            rawtext = page.extract_text()
            details = rawtext.splitlines()[hdr_lines:-ftr_lines]
            for idx, line in enumerate(details):
                if end_marker.search(line):
                    break
                pfx_mtch = prefix_re.search(line)
                if pfx_mtch:
                    if entry:
                        yield make_transaction(start_year, end_year, entry)
                        entry = []
                    entry.append(pfx_mtch)
                    pay_mtch = payee_re.search(line)
                    entry.append(pay_mtch)
                    amt_mtch = amount_re.search(line)
                    if amt_mtch:
                        entry.append(amt_mtch)
                        yield make_transaction(start_year, end_year, entry)
                        entry = []
                else:
                    pay_mtch = payee_re.search(line)
                    entry.append(pay_mtch)
                    amt_mtch = amount_re.search(line)
                    entry.append(amt_mtch)
        if entry:
            yield make_transaction(start_year, end_year, entry)


class StatementManager:

    def __init__(self, stmfiles: list[str|Path]):
        self.statements: dict[str, Statement] = {}
        self.dates: dict[tuple[int,int], Statement] = {}

        for stmfile in stmfiles:
            statement = Statement(stmfile)
            self.statements[stmfile] = statement
            self.dates[statement.yearmonth] = statement

        print(self.dates)

    def to_csv(self, start: date, end: date):
        start_ym = start.year, start.month
        end_ym = end.year, end.month
        curr_year = start_ym[0]
        end_year = end_ym[0]
        while curr_year <= end_year:
            if curr_year == end_year:
                end_month = end_ym[1]
            else:
                end_month = 12
            for month in range(start_ym[1], end_month + 1):
                print((curr_year, month))
                for txn in self.dates[(curr_year, month)].read_transactions():
                    print(txn.to_csv())
            curr_year += 1


mgr = StatementManager(sys.argv[1:])

mgr.to_csv(date(2026, 2, 1), date(2026, 2, 1))
