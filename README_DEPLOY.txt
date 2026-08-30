
DEPLOY THIS DASHBOARD FOR FREE
==============================

This folder is a Streamlit web app. Once deployed, you get a URL such as:

    https://your-app-name.streamlit.app

You can open it from your laptop, phone, tablet, or another PC.

FILES
-----
app.py
requirements.txt
nse_fno_universe.csv

RECOMMENDED FREE DEPLOYMENT: STREAMLIT COMMUNITY CLOUD
-------------------------------------------------------
Streamlit Community Cloud is free and deploys directly from GitHub.

Official docs:
https://docs.streamlit.io/deploy/streamlit-community-cloud

Steps:

1. Create/sign in to GitHub:
   https://github.com/

2. Create a NEW repository.
   Example name:
       nse-fno-calendar-monitor

3. Upload ALL 3 files from this folder:
       app.py
       requirements.txt
       nse_fno_universe.csv

4. Open:
       https://share.streamlit.io/

5. Sign in with GitHub.

6. Click "Create app".

7. Choose your GitHub repository and branch.

8. Set Main file path to:
       app.py

9. Choose an App URL, for example:
       ashu-fno-calendar

10. Click Deploy.

Your app will then have a URL like:
       https://ashu-fno-calendar.streamlit.app

LIVE REFRESH
------------
The app refreshes its NSE data automatically while the page/session
is open. Default is every 60 seconds; the sidebar allows 45–180 seconds.

WHAT IT SHOWS
-------------
For every F&O stock:
- Lot size
- Near expiry and LTP
- Next expiry and LTP
- Far expiry and LTP
- Near→Next gap ₹
- Near→Next gap %
- Next→Far gap %
- Near→Far gap %
- Raw calendar direction

At the moment, the first three future expiries should correspond to
September, October and November 2026.

IMPORTANT
---------
"Live" here means polling public NSE web data. It is NOT an exchange-
licensed tick-by-tick market-data feed.

NSE can return HTTP 403/429/503 or change its public endpoint. The
dashboard intentionally reports the problem instead of fabricating prices.

The dashboard does NOT place orders.

The lot size is taken from the live NSE derivatives response when
available, with the bundled universe CSV as a fallback.

PRIVACY
-------
The supplied app contains no password/API key. If you make the GitHub
repository public, the code and bundled stock-universe CSV are public.
Do not put broker credentials or trading secrets into this repository.

IF STREAMLIT CLOUD CANNOT REACH NSE
-----------------------------------
Some cloud IPs can be rate-limited or blocked by NSE. If that happens,
do NOT keep increasing the request rate.

Use the second architecture instead:

    Your laptop (runs the NSE fetcher)
              |
              | Cloudflare Tunnel
              v
       Public HTTPS URL
       accessible anywhere

Cloudflare Tunnel is available on all Cloudflare plans and does not
require opening inbound ports:
https://developers.cloudflare.com/tunnel/

This second option requires your laptop/program to remain running.

NEXT VERSION
------------
After the live monitor is working, the most useful upgrade is to add
the historical statistical layer:
- 6-month rolling mean
- 12-month mean
- standard deviation / MAD
- Z-score
- historical September percentile
- tested entry/exit/stop
- "3σ signal"
- watchlist ranking

That would turn the raw live gap monitor into the actual Type-2 research
screen.
