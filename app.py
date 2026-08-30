
import concurrent.futures
import csv
import html
import threading
import time
from datetime import datetime, date
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

# ============================================================
# NSE F&O LIVE CALENDAR SPREAD DASHBOARD
# ============================================================
# Free/personal research dashboard.
#
# For each current NSE F&O stock it shows:
#   - Near / Next / Far futures expiry
#   - Near / Next / Far futures LTP
#   - current lot size
#   - Near -> Next gap in ₹
#   - Near -> Next gap %
#   - Next -> Far gap %
#   - raw calendar-spread direction
#
# IMPORTANT:
# - This is NOT a broker market-data feed.
# - It polls NSE's public website endpoints.
# - NSE can rate-limit/block automated requests.
# - Do not use this dashboard as a guaranteed execution feed.
# - It does NOT place trades.
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
UNIVERSE_FILE = BASE_DIR / "nse_fno_universe.csv"

NSE_HOME = "https://www.nseindia.com/market-data/live-equity-market"
NSE_DERIV = "https://www.nseindia.com/api/NextApi/apiClient/GetQuoteApi"

DEFAULT_REFRESH = 60
MAX_WORKERS = 4

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/151.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "Connection": "keep-alive",
}

thread_local = threading.local()


def session():
    s = getattr(thread_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        # Obtain cookies/session state first.
        try:
            s.get(NSE_HOME, timeout=12)
        except requests.RequestException:
            pass
        thread_local.s = s
    return s


def nfloat(v):
    try:
        if v is None or v == "":
            return None
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def expiry_date(v):
    if not v:
        return None
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            continue
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def load_universe():
    df = pd.read_csv(UNIVERSE_FILE)
    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()
    return df


def fetch_derivatives(symbol):
    s = session()
    url = f"{NSE_DERIV}?functionName=getSymbolDerivativesData&symbol={symbol}"

    last_error = None
    for attempt in range(3):
        try:
            r = s.get(url, timeout=15)
            if r.status_code in (401, 403, 429):
                try:
                    s.close()
                except Exception:
                    pass
                thread_local.s = None
                s = session()
                last_error = f"NSE HTTP {r.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue

            r.raise_for_status()
            payload = r.json()
            rows = payload.get("data", [])
            if not isinstance(rows, list):
                return [], "Unexpected NSE response"

            out = []
            for item in rows:
                instrument = str(item.get("instrumentType", "")).upper()
                if "FUTSTK" not in instrument:
                    continue

                exp = expiry_date(item.get("expiryDate"))
                if not exp:
                    continue

                ltp = nfloat(item.get("lastPrice"))
                if ltp is None:
                    ltp = nfloat(item.get("prevClose"))

                lot = nfloat(item.get("marketLot"))

                out.append(
                    {
                        "expiry": exp,
                        "ltp": ltp,
                        "lot": lot,
                        "volume": nfloat(item.get("totalTradedVolume")),
                        "oi": nfloat(item.get("openInterest")),
                    }
                )

            out.sort(key=lambda x: x["expiry"])
            return out, None

        except (requests.RequestException, ValueError) as exc:
            last_error = str(exc)
            time.sleep(1.0 * (attempt + 1))
        except Exception as exc:
            return [], str(exc)

    return [], last_error or "Unknown error"


def make_row(meta, futures):
    today = date.today()
    valid = [x for x in futures if x["expiry"] >= today]

    row = {
        "Symbol": meta["symbol"],
        "Underlying": meta.get("underlying", ""),
        "Error": "",
    }

    if len(valid) < 3:
        row["Error"] = f"Only {len(valid)} future expiry(ies) returned"
        row["Signal"] = "NO DATA"
        return row

    a, b, c = valid[:3]

    near, nxt, far = a["ltp"], b["ltp"], c["ltp"]

    gap_nn = (nxt - near) if near is not None and nxt is not None else None
    gap_nf = (far - nxt) if nxt is not None and far is not None else None

    gap_nn_pct = ((nxt / near) - 1) * 100 if near and nxt else None
    gap_nf_pct = ((far / nxt) - 1) * 100 if nxt and far else None
    gap_ne_pct = ((far / near) - 1) * 100 if near and far else None

    if gap_nn_pct is None:
        signal = "NO DATA"
    elif gap_nn_pct > 0:
        signal = "BUY NEAR / SELL NEXT"
    elif gap_nn_pct < 0:
        signal = "SELL NEAR / BUY NEXT"
    else:
        signal = "FLAT"

    row.update(
        {
            "Lot": int(a["lot"]) if a["lot"] is not None else meta.get("fallback_lot", ""),
            "Near Expiry": a["expiry"].strftime("%d-%b-%Y"),
            "Near LTP": near,
            "Next Expiry": b["expiry"].strftime("%d-%b-%Y"),
            "Next LTP": nxt,
            "Far Expiry": c["expiry"].strftime("%d-%b-%Y"),
            "Far LTP": far,
            "Near-Next Gap ₹": gap_nn,
            "Near-Next Gap %": gap_nn_pct,
            "Next-Far Gap %": gap_nf_pct,
            "Near-Far Gap %": gap_ne_pct,
            "Signal": signal,
            "Error": "",
        }
    )
    return row


def fetch_all(meta_rows, status_placeholder=None):
    results = []
    total = len(meta_rows)

    def one(meta):
        futures, err = fetch_derivatives(meta["symbol"])
        if err and not futures:
            return {
                "Symbol": meta["symbol"],
                "Underlying": meta.get("underlying", ""),
                "Lot": meta.get("fallback_lot", ""),
                "Signal": "NO DATA",
                "Error": err,
            }
        return make_row(meta, futures)

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        jobs = {pool.submit(one, m): m for m in meta_rows}
        done = 0
        for job in concurrent.futures.as_completed(jobs):
            meta = jobs[job]
            try:
                results.append(job.result())
            except Exception as exc:
                results.append(
                    {
                        "Symbol": meta["symbol"],
                        "Underlying": meta.get("underlying", ""),
                        "Lot": meta.get("fallback_lot", ""),
                        "Signal": "ERROR",
                        "Error": str(exc),
                    }
                )
            done += 1
            if status_placeholder is not None:
                status_placeholder.write(f"Fetching NSE: {done}/{total}")

    return pd.DataFrame(results)


def format_table(df):
    display_cols = [
        "Symbol",
        "Lot",
        "Near Expiry",
        "Near LTP",
        "Next Expiry",
        "Next LTP",
        "Far Expiry",
        "Far LTP",
        "Near-Next Gap ₹",
        "Near-Next Gap %",
        "Next-Far Gap %",
        "Near-Far Gap %",
        "Signal",
        "Error",
    ]
    for col in display_cols:
        if col not in df.columns:
            df[col] = ""

    out = df[display_cols].copy()

    for col in ["Near LTP", "Next LTP", "Far LTP", "Near-Next Gap ₹"]:
        out[col] = pd.to_numeric(out[col], errors="coerce").round(2)

    for col in ["Near-Next Gap %", "Next-Far Gap %", "Near-Far Gap %"]:
        out[col] = pd.to_numeric(out[col], errors="coerce").round(3)

    return out


def styled_table(df):
    def row_style(row):
        signal = str(row.get("Signal", ""))
        if "BUY NEAR" in signal:
            return ["font-weight: 600;" if c == "Signal" else "" for c in df.columns]
        if "SELL NEAR" in signal:
            return ["font-weight: 600;" if c == "Signal" else "" for c in df.columns]
        return ["" for _ in df.columns]

    # Pandas styling is mainly used for readable visual emphasis.
    return df.style.apply(row_style, axis=1).format(
        {
            "Near LTP": "{:.2f}",
            "Next LTP": "{:.2f}",
            "Far LTP": "{:.2f}",
            "Near-Next Gap ₹": "{:.2f}",
            "Near-Next Gap %": "{:+.3f}%",
            "Next-Far Gap %": "{:+.3f}%",
            "Near-Far Gap %": "{:+.3f}%",
        },
        na_rep="—",
    )


st.set_page_config(
    page_title="NSE F&O Calendar Spread",
    page_icon="📊",
    layout="wide",
)

st.title("📊 NSE F&O Calendar Spread Monitor")
st.caption(
    "Live research dashboard • Near / Next / Far stock futures • "
    "Current term-structure gap"
)

universe = load_universe()

with st.sidebar:
    st.header("Controls")
    refresh_seconds = st.slider(
        "Refresh interval (seconds)",
        min_value=45,
        max_value=180,
        value=DEFAULT_REFRESH,
        step=15,
    )
    sort_by = st.selectbox(
        "Sort by",
        [
            "Near-Next Gap %",
            "Absolute Near-Next Gap %",
            "Symbol",
            "Lot",
        ],
        index=0,
    )
    descending = st.checkbox("Descending", value=True)
    only_valid = st.checkbox("Hide rows with errors", value=False)
    search = st.text_input("Search symbol")

    st.divider()
    st.write(f"Universe: **{len(universe)} F&O stocks**")
    st.write(
        "The app requests data from NSE's public web endpoint. "
        "A failure or rate-limit is shown as an error; no price is invented."
    )

meta_rows = []
for _, r in universe.iterrows():
    fallback = r.get("sep_2026_lot", "")
    meta_rows.append(
        {
            "symbol": str(r["symbol"]).upper(),
            "underlying": r.get("underlying", ""),
            "fallback_lot": fallback,
        }
    )

if "live_df" not in st.session_state:
    st.session_state.live_df = pd.DataFrame()

@st.fragment(run_every=refresh_seconds)
def live_panel():
    status = st.empty()
    status.write("Fetching current NSE futures...")
    ts = datetime.now().strftime("%d-%b-%Y %H:%M:%S")

    df = fetch_all(meta_rows, status)

    if df.empty:
        st.error("No data returned.")
        return

    st.session_state.live_df = df

    valid = df[df["Error"].fillna("").eq("")]
    errors = df[df["Error"].fillna("").ne("")]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Stocks", len(df))
    c2.metric("Valid", len(valid))
    c3.metric("Errors", len(errors))
    if len(valid):
        avg_gap = pd.to_numeric(valid["Near-Next Gap %"], errors="coerce").mean()
        c4.metric("Average Near→Next Gap", f"{avg_gap:+.3f}%")
    else:
        c4.metric("Average Near→Next Gap", "—")

    work = df.copy()

    if search.strip():
        q = search.strip().upper()
        work = work[work["Symbol"].str.upper().str.contains(q, na=False)]

    if only_valid:
        work = work[work["Error"].fillna("").eq("")]

    if sort_by == "Absolute Near-Next Gap %":
        work["_sort"] = pd.to_numeric(
            work["Near-Next Gap %"], errors="coerce"
        ).abs()
    elif sort_by == "Lot":
        work["_sort"] = pd.to_numeric(work["Lot"], errors="coerce")
    else:
        work["_sort"] = (
            work["Symbol"]
            if sort_by == "Symbol"
            else pd.to_numeric(work["Near-Next Gap %"], errors="coerce")
        )

    work = work.sort_values("_sort", ascending=not descending, na_position="last")
    work = work.drop(columns=["_sort"], errors="ignore")

    shown = format_table(work)

    st.write(
        f"**Last update:** {ts}  •  "
        f"**Near→Next:** positive = Next future above Near future"
    )
    st.dataframe(
        styled_table(shown),
        use_container_width=True,
        height=690,
        hide_index=True,
    )

    st.download_button(
        "⬇️ Download current CSV",
        data=shown.to_csv(index=False).encode("utf-8"),
        file_name=f"nse_fno_live_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        mime="text/csv",
    )

    st.info(
        "Raw direction only: + gap ⇒ Buy Near / Sell Next; "
        "− gap ⇒ Sell Near / Buy Next. This is NOT the statistically "
        "validated 3σ Type-2 signal yet."
    )

live_panel()

st.divider()
st.caption(
    "This application is for research/monitoring. It is not affiliated with NSE "
    "and does not execute trades. NSE may change or restrict public endpoints."
)
