"""Build data/reference/members/ndx.csv and soxx.csv (ticker,added,removed,fmp).

NDX (QQQ): anchored on QQQ's N-PORT holdings of the latest quarter end, walked forward to today and back to
Feb 2007 through Wikipedia's dated 'Historical components of the Nasdaq-100' changes, then checked against
every quarterly N-PORT snapshot since Sep 2019.
SOXX: the fund's own holdings at each quarter end from its SEC filings (N-Q / N-CSR schedules of investments
Jan 2006 - Jun 2019, N-PORT from Sep 2019); a stock is a member from the first snapshot that holds it to the
first snapshot that doesn't. A stock missing from a single snapshot between two that hold it is kept
(page breaks in the old filings drop a few lines).
Run: python3 -I build_ndx_soxx.py <repo>
"""
import csv, datetime as dt, json, os, re, sys
from collections import defaultdict

REPO = sys.argv[1]
H = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(REPO, 'data/reference/members')
NP = json.load(open(os.path.join(H, 'dl_sec/nport.json')))
FIGI = json.load(open(os.path.join(H, 'dl_sec/figi.json')))
ISIN = {  # holdings OpenFIGI couldn't map by CUSIP (foreign issuers, pre-split CUSIPs)
    'USN070592100': 'ASML', 'GB00BZ09BD16': 'TEAM', 'IL0010824113': 'CHKP', 'GB00BDCPN049': 'CCEP',
    'KYG254571055': 'CRDO', 'NL0015001FS8': 'FER', 'US2254471012': 'WOLF', 'KYG393871085': 'GFS',
    'US4385161066': 'HON', 'US5128071082': 'LRCX', 'GB00B8W67662': 'LBTYA', 'GB00B8W67B19': 'LBTYK',
    'IE000S9YS762': 'LIN', 'BMG5876H1051': 'MRVL', 'NL0011031208': 'MYL', 'NL0009538784': 'NXPI',
    'NL0009805522': 'NBIS', 'IL0010845571': 'NVMI', 'IE00BKVD2N49': 'STX', 'US86800U1043': 'SMCI',
    'CA8849038085': 'TRI', 'IL0010823792': 'TSEM', 'IE00BDB6Q211': 'WTW'}
FIX = {'BRK/B': 'BRK-B', 'FISV': 'FI',   # OpenFIGI answers with a foreign listing's ticker for some US stocks
       'EAGBP': 'EA', 'ZEGA': 'AZN', 'AKX': 'ANSS', 'SIRIEUR': 'SIRI', 'CCIVGBP': 'LCID', 'SGENUSD': 'SGEN',
       'SGENEUR': 'SGEN', 'ATVIEUR': 'ATVI', 'SPLKCHF': 'SPLK', 'XLNXEUR': 'XLNX', 'CERNCHF': 'CERN',
       'CTXSEUR': 'CTXS', 'SYMCEUR': 'NLOK', 'CTRPUSD': 'TCOM'}
NOT_MEMBER = {'GRAL'}   # GRAIL: spun off from Illumina, held by QQQ for a few days, never an index member


def nport_tickers(etf, day):
    out = set()
    for cusip, isin, name, sh in NP[etf][day]:
        t = ISIN.get(isin) or (FIGI.get(cusip) or [None])[0]
        if not t:
            print('  unmapped', etf, day, cusip, isin, name); continue
        out.add(FIX.get(t, t).replace('/', '-').rstrip('*'))
    return out - NOT_MEMBER


def write(name, rows):
    rows = sorted(rows, key=lambda r: (r[0], r[1]))
    with open(os.path.join(OUT, name + '.csv'), 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['ticker', 'added', 'removed', 'fmp'])
        w.writerows(rows)
    print(name, len(rows), 'rows,', sum(1 for r in rows if not r[2]), 'current')


def day_before(d):
    return (dt.date.fromisoformat(d) - dt.timedelta(days=1)).isoformat()


# ---------------------------------------------------------------- symbol changes (FMP), for renames in the walk
chg = defaultdict(list)
for x in json.load(open(os.path.join(H, 'dl_fmp/symchg.json'))):
    chg[x['oldSymbol']].append((x['date'], x['newSymbol']))


def later_symbols(sym, after):
    """sym and the symbols it was renamed to after `after` (FMP symbol-change list), in order."""
    out, seen = [sym], {sym}
    while True:
        nxt = sorted((d, n) for d, n in chg.get(out[-1], []) if d >= after and n not in seen)
        if not nxt:
            return out
        out.append(nxt[0][1]); seen.add(nxt[0][1]); after = nxt[0][0]


# ---------------------------------------------------------------- NDX
changes = json.load(open(os.path.join(H, 'dl_ndx/changes.json')))
anchor = max(NP['QQQ'])
members = nport_tickers('QQQ', anchor)
print('NDX anchor', anchor, len(members), 'tickers from N-PORT')
WIKI = {'GOOG': 'GOOG', 'BRK.B': 'BRK-B'}
norm = lambda t: WIKI.get(t, t.replace('.', '-')).strip().rstrip('*')
# forward to today
for c in sorted((c for c in changes if c['date'] > anchor), key=lambda c: c['date']):
    if c['rem']: members.discard(norm(c['rem']))
    if c['add']: members.add(norm(c['add']))
end = {t: None for t in members}            # open intervals: ticker -> removed date (None = current)
rows, warn = [], []


def find(sym, d):
    for s in later_symbols(sym, d):
        if s in end:
            return s
    return None


def close(t, start):
    rows.append([t, start, end.pop(t) or '', ''])


# backward from today: undo each change; snapshot checks on the way
checks = sorted((d for d in NP['QQQ']), reverse=True)
seq = sorted(changes, key=lambda c: c['date'], reverse=True)
first = min(c['date'] for c in changes)
for c in seq:
    while checks and checks[0] >= c['date']:
        d = checks.pop(0)
        snap = nport_tickers('QQQ', d)
        ours = set(end)
        if ours != snap:
            warn.append(f'{d}: ours-only {sorted(ours - snap)} snapshot-only {sorted(snap - ours)}')
    if c['add']:
        a = find(norm(c['add']), c['date'])
        if a: close(a, c['date'])
        else: warn.append(f'{c["date"]}: added {c["add"]} not found going back')
    if c['rem']:
        r = norm(c['rem'])
        if r in end: warn.append(f'{c["date"]}: removed {r} already a member going back')
        end[r] = c['date']
for d in checks:
    snap = nport_tickers('QQQ', d); ours = set(end)
    if ours != snap: warn.append(f'{d}: ours-only {sorted(ours - snap)} snapshot-only {sorted(snap - ours)}')
for t in list(end):
    close(t, day_before(first))
# Disney's purchase of 21st Century Fox (Mar 2019) has no row on Wikipedia: the new Fox Corp kept FOXA/FOX, so
# the walk runs FOXA back to 2007. The actual history (Wikipedia's 2009 NWSA row, FMP symbol changes):
rows = [r for r in rows if r[0] not in ('FOXA', 'FOX')] + [
    ['NWSA', '2009-01-20', '2019-03-19', 'TFCFA'],   # News Corp, 21st Century Fox from Jul 2013
    ['FOX', '2014-12-22', '2019-03-19', 'TFCF'],     # 21st Century Fox class B
    ['FOXA', '2019-03-19', '2021-12-20', ''], ['FOX', '2019-03-19', '2021-12-20', '']]   # Fox Corp
warn = [w for w in warn if 'added NWSA not found' not in w]
print('NDX checks against N-PORT (', len(NP['QQQ']), 'quarters ):')
for w in warn: print('  ', w)
write('ndx', rows)

# ---------------------------------------------------------------- SOXX
NAME = {  # company name in the old schedules -> FMP symbol carrying its price history
    'AMIS Holdings Inc.': 'AMIS', 'ARM Holdings PLC': 'ARMH', 'ARM Holdings PLC ADR': 'ARMH',
    'ASE Test Ltd.': 'ASTSF', 'ASM Lithography Holding NV NYS': 'ASML', 'ASML Holding NV NYS': 'ASML',
    'ASML Holding NV NYS NVS': 'ASML', 'ASML Holding NV, NYS': 'ASML', 'ASML Holding NV': 'ASML',
    'ATI Technologies Inc.': 'ATYT', 'Advanced Micro Devices Inc.': 'AMD', 'Agere Systems Inc.': 'AGR',
    'Altera Corp.': 'ALTR', 'Amkor Technology Inc.': 'AMKR', 'Analog Devices Inc.': 'ADI',
    'Applied Materials Inc.': 'AMAT', 'Applied Micro Circuits Corp.': 'AMCC', 'Atheros Communications Inc.': 'ATHR',
    'Atmel Corp.': 'ATML', 'Avago Technologies Ltd.': 'AVGO', 'Broadcom Corp. Class A': 'BRCM',
    'Broadcom Inc.': 'AVGO', 'Broadcom Ltd.': 'AVGO', 'Cavium Inc.': 'CAVM', 'Cavium Networks Inc.': 'CAVM',
    'Cirrus Logic Inc.': 'CRUS', 'Conexant Systems Inc.': 'CNXT', 'Cree Inc.': 'WOLF', 'Cymer Inc.': 'CYMI',
    'Cypress Semiconductor Corp.': 'CY', 'Entegris Inc.': 'ENTG', 'FEI Co.': 'FEIC',
    'Fairchild Semiconductor International Inc.': 'FCS', 'Fairchild Semiconductor International Inc. Class A': 'FCS',
    'FormFactor Inc.': 'FORM', 'Freescale Semiconductor Inc. Class A': '-FSL2006',
    'Freescale Semiconductor Inc. Class B': '-FSLB2006', 'Freescale Semiconductor Ltd.': 'FSL',
    'Hittite Microwave Corp.': 'HITT', 'Infinera Corp.': 'INFN', 'Integrated Device Technology Inc.': 'IDTI',
    'Intel Corp.': 'INTC', 'InterDigital Inc.': 'IDCC', 'InterDigital Inc./PA': 'IDCC',
    'International Rectifier Corp.': 'IRF', 'Intersil Corp. Class A': 'ISIL', 'KLA-Tencor Corp.': 'KLAC',
    'KLA Corp.': 'KLAC', 'LSI Corp.': '-LSI', 'LSI Logic Corp.': '-LSI', 'Lam Research Corp.': 'LRCX',
    'Linear Technology Corp.': 'LLTC', 'MEMC Electronic Materials Inc.': '-SUNE', 'SunEdison Inc.': '-SUNE',
    'MKS Instruments Inc.': 'MKSI', 'Marvell Technology Group Ltd.': 'MRVL', 'Marvell Technology Inc.': 'MRVL',
    'Maxim Integrated Products Inc.': 'MXIM', 'Mellanox Technologies Ltd.': 'MLNX', 'Micrel Inc.': 'MCRL',
    'Microchip Technology Inc.': 'MCHP', 'Micron Technology Inc.': 'MU', 'Microsemi Corp.': 'MSCC',
    'Monolithic Power Systems Inc.': 'MPWR', 'Motorola Inc.': 'MSI', 'NVIDIA Corp.': 'NVDA',
    'NXP Semiconductors NV': 'NXPI', 'National Semiconductor Corp.': 'NSM', 'NetLogic Microsystems Inc.': 'NETL',
    'Novellus Systems Inc.': 'NVLS', 'ON Semiconductor Corp.': 'ON', 'OmniVision Technologies Inc.': 'OVTI',
    'PMC-Sierra Inc.': 'PMCS', 'Power Integrations Inc.': 'POWI', 'QUALCOMM Inc.': 'QCOM', 'Qorvo Inc.': 'QRVO',
    'RF Micro Devices Inc.': 'RFMD', 'Rambus Inc.': 'RMBS', 'Rubicon Technology Inc.': 'RBCN',
    'STMicroelectronics NV NYS': 'STM', 'SanDisk Corp.': 'SNDK', 'Semtech Corp.': 'SMTC',
    'SiRF Technology Holdings Inc.': 'SIRF', 'Sigma Designs Inc.': 'SIGM', 'Silicon Image Inc.': 'SIMG',
    'Silicon Laboratories Inc.': 'SLAB', 'Silicon Motion Technology Corp. ADR': 'SIMO',
    'Silicon Motion Technology Corp., ADR': 'SIMO', 'Skyworks Solutions Inc.': 'SWKS',
    'Spansion Inc. Class A': 'SPSN', 'Spreadtrum Communications Inc. SP ADR': 'SPRD',
    'Taiwan Semiconductor Manufacturing Co. Ltd. ADR': 'TSM', 'Taiwan Semiconductor Manufacturing Co. Ltd. ADR NVS': 'TSM',
    'Taiwan Semiconductor Manufacturing Co. Ltd. SP ADR': 'TSM', 'Taiwan Semiconductor Manufacturing Co. Ltd., ADR': 'TSM',
    'Teradyne Inc.': 'TER', 'Tessera Technologies Inc.': 'TSRA', 'Texas Instruments Inc.': 'TXN',
    'TriQuint Semiconductor Inc.': 'TQNT', 'Trident Microsystems Inc.': 'TRID', 'Varian Semiconductor Equipment Associates Inc.': 'VSEA',
    'Veeco Instruments Inc.': 'VECO', 'Xilinx Inc.': 'XLNX', 'Xilinx Inc': 'XLNX', 'Zoran Corp.': 'ZRAN',
    'Brooks Automation Inc.': 'AZTA', 'CMC Materials Inc.': 'CCMP', 'Cabot Microelectronics Corp.': 'CCMP',
    'Inphi Corp.': 'IPHI', 'Lattice Semiconductor Corp.': 'LSCC', 'Universal Display Corp.': 'OLED',
    'United Microelectronics Corp., ADR': 'UMC', 'ASE Technology Holding Co. Ltd., ADR': 'ASX',
    'Synaptics Inc.': 'SYNA', 'Wolfspeed Inc': 'WOLF', 'Wolfspeed Inc.': 'WOLF', 'STMicroelectronics NV., ADR': 'STM',
    'STMicroelectronics NV., NVS': 'STM',
}
old = json.load(open(os.path.join(H, 'dl_sec/soxx_old.json')))
NP_START = min(NP['SOXX'])
snaps, implied = {}, defaultdict(dict)
for d, hs in old.items():
    if d >= NP_START:
        continue
    s = set()
    for nm, sh, val in hs:
        nm = re.sub(r'^\w+ \(continued\) ', '', nm); nm = re.sub(r'\s*(\(\d\))+$', '', nm).strip()
        t = NAME.get(nm)
        if t is None:
            print('  unmapped SOXX name', d, nm); continue
        s.add(t)
        if sh and val: implied[t][d] = val / sh
    snaps[d] = s
for d in NP['SOXX']:
    snaps[d] = nport_tickers('SOXX', d)
cur = {r['ticker'] for r in csv.DictReader(open(os.path.join(OUT, 'soxx.csv'))) if not r['removed']}
LIST_DATE = '2026-11-23'   # the iShares holdings file today's list came from
days = sorted(snaps)
for i in range(1, len(days) - 1):   # bridge one-snapshot gaps
    gap = (snaps[days[i - 1]] & snaps[days[i + 1]]) - snaps[days[i]]
    if gap:
        print('  bridged', days[i], sorted(gap)); snaps[days[i]] |= gap
snaps[LIST_DATE] = cur
days = sorted(snaps)
srows = []
for t in sorted(set().union(*snaps.values())):
    on = [t in snaps[d] for d in days]
    i = 0
    while i < len(days):
        if on[i]:
            j = i
            while j < len(days) and on[j]: j += 1
            fmp = '-' if t.startswith('-') or t in ('SKHY', 'CBRS') else ''
            srows.append([t.lstrip('-'), days[i], days[j] if j < len(days) else '', fmp])
            i = j
        else:
            i += 1
print('SOXX snapshots', len(days), days[0], '..', days[-1])
write('soxx', srows)
json.dump(implied, open(os.path.join(H, 'dl_sec/soxx_implied.json'), 'w'))
