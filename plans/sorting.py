"""Sortable columns on the plan page. The choice is remembered in the session."""

SESSION_KEY = "plan_sort"

COLUMNS = {
    "income": {
        "name": lambda line: line.income.name.casefold(),
        "gross": lambda line: line.gross,
        "tax": lambda line: line.tax,
        "net": lambda line: line.net,
    },
    "tax": {
        "name": lambda line: line.tax.name.casefold(),
        "income": lambda line: line.taxed_income,
        "amount": lambda line: line.annual,
    },
    "expense": {
        "name": lambda line: line.expense.name.casefold(),
        "amount": lambda line: line.amount,
    },
}


def current_sort(request) -> dict[str, str]:
    """Selected column for each table, such as ``-amount``; new choices are saved."""
    saved = request.session.get(SESSION_KEY, {})
    chosen = {table: request.GET.get(f"sort_{table}", saved.get(table, "")) for table in COLUMNS}
    valid = {t: value for t, value in chosen.items() if value.removeprefix("-") in COLUMNS[t]}
    if valid != saved:
        request.session[SESSION_KEY] = valid
    return valid


def sort_result(result, sort: dict[str, str]) -> None:
    tables = {
        "income": [result.incomes],
        "tax": [result.taxes],
        "expense": [bucket.lines for bucket in result.buckets],
    }
    for table, value in sort.items():
        key = COLUMNS[table][value.removeprefix("-")]
        for lines in tables[table]:
            lines.sort(key=key, reverse=value.startswith("-"))


def headers(sort: dict[str, str]) -> dict[str, dict[str, dict[str, str]]]:
    """Link and state for every column header."""

    def header(table, column):
        value = sort.get(table, "")
        if value == column:
            state, following = "ascending", f"-{column}"
        elif value == f"-{column}":
            state, following = "descending", column
        else:  # names start at A, amounts at the largest
            state, following = "", column if column == "name" else f"-{column}"
        return {"query": f"?sort_{table}={following}", "state": state}

    return {t: {column: header(t, column) for column in columns} for t, columns in COLUMNS.items()}
