# Dashboard

```bash
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py
```

Without Supabase credentials it runs on synthetic demo data. With them (environment
variables or `dashboard/.streamlit/secrets.toml`, git-ignored):

```toml
SUPABASE_URL = "https://<ref>.supabase.co"
SUPABASE_SERVICE_ROLE_KEY = "..."
```

Pages: **Today** (coach: signals against personal noise, CMJ trend with Kalman level,
decision log), **Check-in** (paste the usual message or use the form), **Training log**,
**Jumps & validation** (flags, Bland–Altman, go/no-go), **Data quality** (self-tests,
measured sample rate, completeness).

Deploy on Streamlit Community Cloud as a private app (main file `dashboard/app.py`),
add the two secrets in the app settings, and invite the coach by email.
