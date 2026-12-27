"""Pure transformations. The source dataframe always stays unchanged."""
import csv
import io
import re
import numpy as np
import pandas as pd

LIMIT = 8 * 1024 * 1024

def require(test, message):
    if not test:
        raise ValueError(message)

def parse(raw):
    require(len(raw) <= LIMIT, 'Choose a CSV under 8 MiB.')
    try:
        reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''), strict=True)
        header = [h.strip() for h in next(reader)]
        require(1 <= len(header) <= 80 and all(header), 'Use 1–80 named columns.')
        require(len(set(h.casefold() for h in header)) == len(header), 'Column names must be unique.')
        require(all(len(h)<=100 for h in header), 'Limit column names to 100 characters.')
        records = []
        for row in reader:
            if not row:
                continue
            require(len(row) == len(header), f'Check the number of fields near line {reader.line_num}.')
            require(len(records)<50000 and (len(records)+1)*len(header)<=500000,
                    'Limit the file to 50,000 rows and 500,000 cells.')
            records.append([s if s.strip() else np.nan for s in row])
    except (StopIteration,UnicodeDecodeError,csv.Error):
        raise ValueError('Use a valid UTF-8, comma-separated CSV with a header.')
    require(records,'Add at least one data row.')
    return pd.DataFrame(records,columns=header,dtype=object)

def numeric(s):
    vals = s.dropna()
    if vals.empty or vals.astype(str).str.strip().str.match(r'^[+-]?0\d').any():
        return False
    numbers = pd.to_numeric(vals, errors='coerce')
    return bool(np.isfinite(numbers).all() and numbers.abs().max() < 1e100)

def transform(original, actions):
    df = original.copy()
    if 'trim' in actions:
        for c in df:
            df[c] = df[c].map(lambda x: x.strip() if isinstance(x,str) else x)
    if 'dedup' in actions:
        df = df.drop_duplicates().copy()
    for c in df:
        if not df[c].isna().any() or df[c].isna().all():
            continue
        if numeric(df[c]):
            if 'median' in actions:
                df[c] = df[c].fillna(str(pd.to_numeric(df[c]).median()))
        elif 'mode' in actions:
            df[c] = df[c].fillna(df[c].mode().iloc[0])
    return df

def profile(df):
    cols = []
    for name,s in df.items():
        num = numeric(s)
        summary = {}
        if num:
            v = pd.to_numeric(s)
            q1, q3 = v.quantile([.25,.75])
            spread = 1.5*(q3-q1)
            summary = dict(mean=float(v.mean()),median=float(v.median()),q1=float(q1),q3=float(q3),low=float(v.min()),high=float(v.max()),
                           flags=int(((v<q1-spread)|(v>q3+spread)).sum()))
        cols.append(dict(name=name,num=num,unique=int(s.nunique()),missing=int(s.isna().sum()),missing_pct=100*int(s.isna().sum())/len(s) if len(s) else 0.0,**summary))
    return dict(n=len(df),cols=cols,missing=int(df.isna().sum().sum()),dupes=int(df.duplicated().sum()),
                preview=df.fillna('').iloc[:12].map(lambda s:str(s)[:150]).values.tolist())

def calculate(df, op, metric='', group='', order='desc', limit=10):
    require(op in ('sum','mean','min','max','median','count'), 'Choose a supported operation.')
    require(not group or group in df, 'Unknown grouping column.')
    if op=='count':
        vals = pd.Series(1,index=df.index)
        fn = 'sum'
    else:
        require(metric in df and numeric(df[metric]),'Choose a numeric field.')
        vals = pd.to_numeric(df[metric]).astype(float)
        fn = op
    result = float(vals.agg(fn))
    points = []
    total = 0
    if group:
        grouped = vals.dropna().groupby(df[group], dropna=False).agg(fn)
        total = len(grouped)
        if order=='key':
            if numeric(df[group]):
                grouped = grouped.sort_index(key=lambda idx:pd.to_numeric(idx))
            else:
                grouped = grouped.sort_index()
        else:
            grouped = grouped.sort_values(ascending=order=='asc')
        points = [[str(k) if pd.notna(k) else '(blank)',float(v)] for k,v in grouped.head(limit).items()]
    return dict(value=result,points=points,groups=total,used=int(vals.count()),op=op,metric=metric,group=group)

def export_csv(df):
    # Guard text that spreadsheet readers could interpret as a formula.
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(('=', '+','-','@')):
            if not re.fullmatch(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?',v.strip()):
                return "'"+v
        return v
    return df.map(safe).rename(columns=safe).to_csv(index=False).encode('utf-8-sig')
