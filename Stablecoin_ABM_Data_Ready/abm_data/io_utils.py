import json
from pathlib import Path
import pandas as pd


def read_csv_safe(path, **kw):
    p = Path(path)
    if not p.exists() or p.stat().st_size < 3:
        return pd.DataFrame()
    try:
        return pd.read_csv(p, **kw)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def load_json(path):
    p = Path(path)
    return json.loads(p.read_text("utf-8")) if p.exists() else {}
