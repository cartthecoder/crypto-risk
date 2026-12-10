"""Rebuild data.js: daily series for the risk page.
- BTC and ETH: daily USD closes. Coin Metrics community data until Binance starts (Aug 2017), Binance USDT pairs after.
- TOTAL: sum of market caps of the large non-stablecoin coins that Coin Metrics publishes free market-cap
  history for. After a coin's Coin Metrics data ends, its cap is carried forward with its Binance price
  (supply held at its last known value).
- SPX and IXIC: S&P 500 (since 1950) and Nasdaq Composite (since 1971) daily closes from Yahoo Finance.
Run: python btc-risk/tools/update.py
"""
import csv, io, json, os, urllib.request, urllib.parse, datetime as dt
OUT = os.path.join(os.path.dirname(__file__), '..', 'data.js')
CM = "https://raw.githubusercontent.com/coinmetrics/data/master/csv/{}.csv"
TOTAL_COINS = ['btc', 'eth', 'xrp', 'doge', 'ada', 'ltc', 'bch', 'link', 'xlm', 'xmr', 'etc', 'uni']
NO_BINANCE = {'xmr'}  # delisted on Binance: cap held flat after Coin Metrics data ends

def cm(asset):
    raw = urllib.request.urlopen(CM.format(asset)).read().decode()
    price, cap = {}, {}
    for r in csv.DictReader(io.StringIO(raw)):
        if r.get('PriceUSD'): price[r['time']] = float(r['PriceUSD'])
        if r.get('CapMrktCurUSD'): cap[r['time']] = float(r['CapMrktCurUSD'])
    return price, cap

def binance(sym, since='2017-08-17'):
    start = int(dt.datetime.fromisoformat(since).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    out = {}
    while True:
        k = json.load(urllib.request.urlopen(f"https://api.binance.com/api/v3/klines?symbol={sym}&interval=1d&startTime={start}&limit=1000"))
        for c in k: out[dt.datetime.fromtimestamp(c[0] / 1000, dt.timezone.utc).strftime('%Y-%m-%d')] = float(c[4])
        if len(k) < 1000: return out
        start = k[-1][0] + 86400000

def dense(series, digits):
    days = sorted(series); d0 = dt.date.fromisoformat(days[0]); n = (dt.date.fromisoformat(days[-1]) - d0).days + 1
    vals, prev = [], None
    for i in range(n):
        prev = series.get((d0 + dt.timedelta(i)).isoformat(), prev)
        vals.append(round(prev, digits))
    return days[0], vals

assets = {}
bn = {}
for a in TOTAL_COINS:
    price, cap = cm(a)
    b = {} if a in NO_BINANCE else binance(a.upper() + 'USDT')
    bn[a] = (price, cap, b)
today = max(bn['btc'][2])

# BTC / ETH prices
for a, name, gen in [('btc', 'Bitcoin', '2009-01-03'), ('eth', 'Ethereum', '2015-07-30')]:
    price, _, b = bn[a]
    s = {d: v for d, v in price.items() if d < '2017-08-17'}
    s.update(b)
    start, vals = dense(s, 2)
    assets[a] = {'name': name, 'genesis': gen, 'start': start, 'v': vals}

# TOTAL market cap (USD billions)
total = {}
for a, (price, cap, b) in bn.items():
    if not cap: continue
    last = max(cap)
    series = dict(cap)
    if b and last in b:
        ratio = cap[last] / b[last]           # implied supply on the last Coin Metrics day
        for d, p in b.items():
            if d > last: series[d] = p * ratio
    else:
        d = dt.date.fromisoformat(last)
        while d.isoformat() < today:
            d += dt.timedelta(1); series[d.isoformat()] = cap[last]
    first = min(series)
    _, vals = dense(series, 0)
    d0 = dt.date.fromisoformat(first)
    for i, v in enumerate(vals):
        k = (d0 + dt.timedelta(i)).isoformat()
        total[k] = total.get(k, 0) + v
start, vals = dense({k: v / 1e9 for k, v in total.items()}, 3)
assets['total'] = {'name': 'Crypto market cap', 'genesis': '2009-01-03', 'start': start, 'v': vals,
                   'coins': [c.upper() for c in TOTAL_COINS]}

# Stock indexes: Yahoo Finance daily closes (free chart endpoint); weekends and holidays carry the last close
for key, sym, name, since in [('spx', '^GSPC', 'S&P 500', '1950-01-01'), ('ixic', '^IXIC', 'Nasdaq Composite', '1971-01-01')]:
    req = urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?period1=-1325635200&period2=9999999999&interval=1d",
                                 headers={'User-Agent': 'Mozilla/5.0'})
    r = json.load(urllib.request.urlopen(req))['chart']['result'][0]
    off = r['meta']['gmtoffset']
    s = {}
    for t, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']):
        d = (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=t + off)).date().isoformat()
        if c and d >= since: s[d] = c
    start, vals = dense(s, 2)
    assets[key] = {'name': name, 'genesis': start, 'start': start, 'v': vals}

with open(OUT, 'w') as f:
    f.write('window.RISK_DATA=' + json.dumps({'built': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 'assets': assets}, separators=(',', ':')) + ';\n')
for k, a in assets.items(): print(k, a['start'], len(a['v']), a['v'][-1])
