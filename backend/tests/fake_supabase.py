"""An in-memory stand-in for the Supabase client, with the query calls the portal uses. Made-up data only."""
import copy
import re
import uuid


class Result:
    def __init__(self, data):
        self.data, self.count = data, len(data)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _cmp(a, b):
    """-1, 0, 1, or None when one side is missing."""
    if a is None or b is None:
        return None
    x, y = _num(a), _num(b)
    if x is None or y is None or isinstance(a, bool) or isinstance(b, bool):
        x, y = str(a), str(b)
        if isinstance(a, bool) or isinstance(b, bool):
            x, y = x.lower(), y.lower()
    return (x > y) - (x < y)


OPS = {"eq": lambda a, b: _cmp(a, b) == 0, "neq": lambda a, b: _cmp(a, b) not in (0, None),
       "gt": lambda a, b: _cmp(a, b) == 1, "gte": lambda a, b: _cmp(a, b) in (0, 1),
       "lt": lambda a, b: _cmp(a, b) == -1, "lte": lambda a, b: _cmp(a, b) in (-1, 0)}


def _field(row, f):
    """A column, or a JSON key in one ("metadata->>offer_id"), the way PostgREST reads filters."""
    if "->>" in f:
        col, key = f.split("->>", 1)
        inner = row.get(col)
        value = inner.get(key) if isinstance(inner, dict) else None
        return None if value is None else str(value)
    return row.get(f)


def _like_regex(pat):
    """SQL LIKE pattern -> regex: % and _ are wildcards, a backslash makes the next character literal."""
    out, i = [], 0
    while i < len(pat):
        ch = pat[i]
        if ch == "\\" and i + 1 < len(pat):
            out.append(re.escape(pat[i + 1]))
            i += 2
            continue
        out.append(".*" if ch == "%" else "." if ch == "_" else re.escape(ch))
        i += 1
    return re.compile("^" + "".join(out) + "$", re.I | re.S)


class Query:
    def __init__(self, db, name):
        self.db, self.name, self.tests, self.kind, self.payload = db, name, [], "select", None
        self.cols, self.orders, self.top, self.window, self._negate, self.conflict = "*", [], None, None, False, None

    def _add(self, test):
        if self._negate:
            self._negate, inner = False, test
            test = lambda r: not inner(r)  # noqa: E731
        self.tests.append(test)
        return self

    def __getattr__(self, op):
        if op in OPS:
            return lambda f, v: self._add(lambda r: OPS[op](_field(r, f), v))
        raise AttributeError(op)

    @property
    def not_(self):
        self._negate = True
        return self

    def in_(self, f, vals):
        return self._add(lambda r: any(OPS["eq"](r.get(f), v) for v in vals))

    def is_(self, f, v):
        want = None if v in (None, "null") else (v in (True, "true"))
        return self._add(lambda r: r.get(f) is want)

    def ilike(self, f, pat):
        rx = _like_regex(pat)
        return self._add(lambda r: _field(r, f) is not None and bool(rx.match(str(_field(r, f)))))

    like = ilike

    def or_(self, text):
        parts = [p.split(".", 2) for p in text.split(",")]
        return self._add(lambda r: any(OPS.get(o, OPS["eq"])(r.get(f), v) for f, o, v in parts))

    def select(self, cols="*", **_):
        self.cols = cols
        return self

    def order(self, f, desc=False, **_):
        self.orders.append((f, desc))
        return self

    def limit(self, n):
        self.top = n
        return self

    def range(self, a, b):
        self.window = (a, b)
        return self

    def insert(self, rows):
        self.kind, self.payload = "insert", rows
        return self

    def upsert(self, rows, on_conflict=None, **_):
        self.kind, self.payload, self.conflict = "upsert", rows, on_conflict
        return self

    def update(self, data):
        self.kind, self.payload = "update", data
        return self

    def delete(self):
        self.kind = "delete"
        return self

    def execute(self):
        rows = self.db.rows(self.name)
        if self.kind in ("insert", "upsert"):
            out = []
            for new in self.payload if isinstance(self.payload, list) else [self.payload]:
                old = None
                if self.kind == "upsert":
                    keys = (self.conflict or self.db.pk(self.name)).split(",")
                    old = next((r for r in rows if all(r.get(k) == new.get(k) for k in keys)), None)
                if old is not None:
                    old.update(copy.deepcopy(new))
                else:
                    old = {self.db.pk(self.name): str(uuid.uuid4()), **copy.deepcopy(new)}
                    rows.append(old)
                out.append(copy.deepcopy(old))
                self.db.writes.append((self.kind, self.name, dict(new)))
            return Result(out)
        hit = [r for r in rows if all(t(r) for t in self.tests)]
        if self.kind == "update":
            for r in hit:
                r.update(copy.deepcopy(self.payload))
            self.db.writes.append(("update", self.name, dict(self.payload)))
        elif self.kind == "delete":
            self.db.tables[self.name] = [r for r in rows if r not in hit]
            self.db.writes.append(("delete", self.name, len(hit)))
        for f, desc in reversed(self.orders):
            hit.sort(key=lambda r: (r.get(f) is not None, str(r.get(f) or "")), reverse=desc)
        if self.window:
            hit = hit[self.window[0]:self.window[1] + 1]
        if self.top is not None:
            hit = hit[:self.top]
        cols = [c.strip() for c in self.cols.split(",")]
        return Result([copy.deepcopy(r if "*" in cols else {c: r.get(c) for c in cols}) for r in hit])


class FakeSupabase:
    def __init__(self):
        self.tables, self.writes = {}, []

    def pk(self, name):
        from supabase_helper import _PK_MAP

        return _PK_MAP.get(name, "id")

    def rows(self, name):
        return self.tables.setdefault(name, [])

    def table(self, name):
        return Query(self, name)

    from_ = table

    def add(self, name, /, **row):
        row.setdefault(self.pk(name), str(uuid.uuid4()))
        self.rows(name).append(row)
        return row
