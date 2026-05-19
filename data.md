# Executive Summary  
We propose building a **Daily AdTech Anomaly Analyzer with AI Explainer** – a monitoring system that ingests daily campaign performance data, automatically detects issues (e.g. revenue/CTR/CPA drops) and surfaces them with human-friendly explanations. In practice, each day’s CSV export of ad metrics (clicks, conversions, revenue, etc.) is loaded into a Python/Pandas pipeline, normalized and stored (e.g. in Postgres or BigQuery). The system computes key metrics and baselines (e.g. 1-day and 7-day averages) and applies a rules engine to flag anomalies (large drops/spikes in CTR, CPC, CPA, conversions, etc.). Flagged items are ranked by severity. An LLM (via OpenAI API) generates plain‐language explanations and recommended actions for each anomaly. A React/Tailwind/DaisyUI front-end dashboard (or Streamlit UI) lets users drill down by **Day, Publisher, Brand, Platform, Country**, etc., mirroring the drill paths in the provided screenshots.  

This solution automates what AdOps teams now do manually: checking daily performance by publisher and offer, spotting regressions, and drilling to root causes. By combining rule-based checks with AI explanations, the tool aims to reduce manual triage time and improve campaign ROI. The rest of this document details user stories, data schema, functional/non-functional requirements, tech architecture, implementation plan, and example prompts/code. All sources are cited where relevant.

## Product Goals & User Stories  
- **Goal:** Enable AdTech analysts to *automatically monitor* daily ad campaign performance, quickly spot anomalies (e.g. sudden drops in CTR, conversions, revenue), and diagnose issues via an intuitive UI and AI-generated commentary.  
- **Primary Users:** AdOps/analyst teams at an affiliate network, DSP, or publisher network.  

**Example User Stories:**  
- *“As an AdOps analyst, I want to see yesterday’s metrics vs. baseline (7-day/28-day avg) so I can identify any big drops in revenue or conversions.”*  
- *“As an analyst, if I notice a 50% drop in conversions on a top publisher, I want to drill down by Publisher→Brand→Country to find the culprit.”*  
- *“As a manager, I want automated alerts (with natural-language descriptions) when KPIs deviate, so I can act immediately (e.g. check tracking, pause campaigns).”*  
- *“As an analyst, I want an interactive dashboard (web UI) to pivot performance by Day/Publisher/Brand/Platform/Country, preserving filters as I drill (breadcrumbs style).”*  
- *“As a developer, I need a sustainable pipeline: data ingestion, scheduled runs, logs, and test cases to ensure accuracy.”*  

These user needs emphasize automated **daily monitoring**, flexible **drill-down reporting**, and clear **explanations**. The system’s goal is to make ad performance analysis as easy as possible – automating tedious data checks and surfacing insights in context.

## Data Schema & CSV Fields  
We assume the data source is a daily export (CSV) containing raw performance data. Key **dimensions** (as seen in the screenshots) are **Date, Publisher, Brand, Platform, Country**. Key **metrics** include *Impressions, Clicks, Conversions, Spend (Advertiser Cost), Revenue (Publisher Revenue)*, from which we compute derived metrics like CTR, CPC, CPM, RPC (Revenue per Click), and Conv. Rate. A typical schema might be:

| Date       | Publisher        | Brand       | Platform  | Country | Impressions | Clicks | Conversions | Spend  | Revenue | (CPC) | (CTR)  | (Conv Rate) | (RPC)  |
|------------|------------------|-------------|-----------|---------|-------------|--------|-------------|--------|---------|-------|--------|-------------|--------|
| 2026-05-18 | Cartlinks        | Walmart     | Web       | US      | 150000      | 7500   | 300         | 1500.00| 275.00  | 0.20  | 5.00%  | 4.00%       | 0.0367 |
| 2026-05-18 | Cartlinks        | Temu        | Web       | US      | 100000      | 5000   | 100         | 1000.00| 150.00  | 0.20  | 5.00%  | 2.00%       | 0.0300 |
| 2026-05-18 | Amtech Networks  | Booking.com | Mobile    | IN      | 200000      | 10000  | 400         | 2000.00| 500.00  | 0.20  | 5.00%  | 4.00%       | 0.0500 |
| ...        | ...              | ...         | ...       | ...     | ...         | ...    | ...         | ...    | ...     | ...   | ...    | ...         | ...    |

- **Dimensions:** Ensure consistent naming (e.g. normalized publisher/brand IDs).  
- **Metrics:** As raw counts or currency. We should store Spend and Revenue in a consistent currency (or separate column if multi-currency).  
- **Computed Fields:** We can compute CPC = Spend/Clicks, CTR = Clicks/Impressions, Conv. Rate = Conversions/Clicks, RPC = Revenue/Clicks, etc. These can be computed on-the-fly or stored.  

*Sample CSV Row (tab-separated or CSV):*  
```
Date,Publisher,Brand,Platform,Country,Impressions,Clicks,Conversions,Spend,Revenue
2026-05-18,Cartlinks,Walmart,Web,US,150000,7500,300,1500.00,275.00
```  

**Retention/Storage:** Assume **~1M rows per day** of granular data (multiple rows per publisher/brand). For 1 year retention, that’s ~365M rows; for 6 months ~180M. In practice, historical raw data beyond 6–12 months may be archived or aggregated (e.g. monthly summaries) to save space. We might store one year of daily data and aggregate older months to week/month level. For prototyping, CSV files can be stored on disk; for full deployment, use a database or data warehouse.

## Functional Requirements  

### 1. Data Ingestion & Normalization  
- **Ingestion:** The system must load each day’s CSV export automatically (e.g. via scheduled job or manually triggered pipeline). This can read a CSV file or pull from a source (S3, FTP, API).  
- **Normalization:** Clean data (e.g. fill missing values, ensure numeric types). Validate that expected columns exist. Convert currency if needed.  
- **Aggregation:** Insert new data into a central store (e.g. append to a database or in-memory data frame for that day).  

### 2. Historical Aggregation & Baselines  
- Maintain historical aggregates to serve as baselines. For example:  
  - **Daily Totals:** Keep aggregated metrics per day (across all dimensions) for trend charts.  
  - **Rolling Averages:** Compute moving averages (e.g. 7-day, 28-day) for each metric. These serve as “expected” baselines.  
  - **Week-over-Week Comparison:** Keep data for same weekday 1 week ago to account for weekly patterns (e.g. compare Monday vs. last Monday).  
- *Example:* When analyzing May 19, we might compare to May 18 (prev day), May 12 (prev week same day), and the 7-day average (May 12–18). This multi-window comparison helps distinguish seasonal patterns【2†L11-L15】.  

### 3. Drill-Down (Group/Filter) Logic  
- The UI and backend must support arbitrary drill paths. The user can start at any dimension (e.g. “Days” or “Brand”) and then click to filter on a value, then re-group by another dimension. This maintains a set of active filters (breadcrumbs).  
- **Implementation:** On each drill action, run a query (or pandas GroupBy) filtering on selected values and grouping by the new dimension. For example: filter `Date=2026-05-18` then group by `Publisher`, or filter `Publisher=Cartlinks` then group by `Brand`, etc. This mimics the provided drill-report flow.  
- **State Tracking:** Keep track of filters in session (e.g. `{date:2026-05-18, publisher:Cartlinks}`) to apply cumulatively.  

### 4. Anomaly Detection Rules Engine  
Implement a set of rule-based checks to flag unusual metric movements. Each rule compares “yesterday vs. baseline” or “today vs. yesterday” and flags if certain conditions are met. Example rules (with suggested thresholds):  

- **Conversion Drop:** If Conversions today are significantly lower than baseline (e.g. >50% drop vs. previous day or week), flag. *Rationale:* Could indicate broken tracking or offer suspension.  
- **RPC (Revenue per Click) Drop:** If RPC today < 0.5× (50%) of baseline, flag. *Rationale:* May signal lower-quality traffic or payout issues.  
- **CPC Spike (or Click Spike) with Conversions Flat:** If Clicks ↑30%+ but Conversions stay same or ↓, flag as low-quality traffic.  
- **CTR Drop:** If CTR falls sharply (e.g. -30% vs. baseline), flag (possible ad fatigue or targeting issue).  
- **Publisher/Brand Zero Conversions:** If a high-volume publisher/brand had conversions yesterday but 0 today, flag immediately (tracking/pixel likely broken).  
- **Revenue Drop:** If total revenue is down > X% and not explained by lower spend, flag.  
- **New Player Spike:** If a *new* publisher/brand appears with unusually high CTR/CPC, flag for review (possibly suspicious traffic).  

Each rule has a **threshold** and a **direction** (positive or negative change). These should be configurable (e.g. 30% drop, 2× increase, etc.). Using rolling baselines (7–28 day averages) avoids false alarms from normal seasonality【2†L7-L15】.  

### 5. Scoring & Prioritization  
Not all anomalies are equally important. Rank detected issues by a **severity score**. For example:  
```
score = abs(percentage_change) * log(volume + 1)
```  
So a 60% drop on a high-click campaign scores higher than the same drop on a tiny campaign. Or simply sort by absolute change in dollars or percentage. The output should list anomalies sorted by severity.  

### 6. Outputs (Alerts/Reports)  
- **Alerts List:** Produce a daily anomaly report (CSV, JSON, or HTML) listing each flagged issue with details: Publisher, Brand, Metric, Yesterday’s value, Today’s value, % change. Include the severity score.  
- **AI Explanation:** For each anomaly, generate a text explanation (see “OpenAI Prompt Templates” below). Include this in the report.  
- **Dashboard UI:** The React/Tailwind dashboard should have:  
  - A summary view (“Health overview”) showing key trends (daily revenue, CTR, etc.) with small charts.  
  - A table of top anomalies (ranked by severity) with columns [Publisher, Brand, Metric, Change %, Explanation].  
  - Drill-down capability (click an anomaly to filter the main pivot table).  
- **Formats:** Data outputs can be in CSV/JSON for programmatic access; a web UI provides an interactive view.  

## Non-Functional Requirements  

### Performance & Scale  
- **Data Volume:** Assume ~1 million rows/day (as a baseline) across all publishers/brands. This is moderate; Pandas can handle this on a modern multi-core machine (e.g. 8+ CPU, 16GB RAM)【12†L19-L22】. If volumes grow (e.g. 5–10M rows/day), use a database like Postgres or a cloud warehouse (BigQuery) to store raw data, and query subsets into Pandas. BigQuery, for example, is designed to run fast analytics on *billions* of rows【33†L106-L114】.  
- **Latency:** The daily job (ingest+analysis) should complete before business hours (e.g. within 1–2 hours). For 1M rows, a well-optimized Pandas pipeline can process in minutes; larger data may take longer or require chunking.  
- **UI Responsiveness:** The frontend should paginate or lazy-load large tables to avoid freezing. Use React state management. Caching previous query results can speed up drill interactions.  

### Reliability & Observability  
- **Scheduling:** Use a robust scheduler (see below). Ensure idempotence (re-runnable without duplication).  
- **Error Handling:** If data ingestion fails (e.g. missing CSV), log an error and alert (email) the admin. If OpenAI API fails, retry with backoff.  
- **Logging:** Log pipeline runs (start/stop time), rows processed, and any exceptions. Log all flagged anomalies for auditing.  
- **Monitoring:** Record metrics on pipeline health (job duration, last success) in logs or a tool like Prometheus/Grafana. IBM notes that true data *observability* goes beyond basic logs – it includes anomaly alerts and context【31†L77-L85】. Our system’s anomalies and their explanations help satisfy that.  

### Scheduling & Automation  
- **Scheduler:** Use **Apache Airflow** (or similar) to orchestrate daily runs. Airflow is built *“to programmatically author, schedule and monitor workflows”*【26†L12-L13】. A simple DAG can trigger each step (ingest, detect, report) sequentially each morning. Alternatively, a cron job on a server can call a Python script daily. For enterprise-grade reliability, Airflow (with its scheduler and metadata DB) is preferred【26†L12-L13】【19†L193-L201】.  
- **Frequency:** At minimum, run once per day (e.g. 2 AM). For faster alerts, could run multiple times/day (e.g. after each report batch).  

### Security & Privacy  
- **Credentials:** Store OpenAI API keys, database passwords, and any ad-platform credentials in environment variables or a secure vault (not in code).  
- **Data Privacy:** The data is aggregated ad performance (no PII), so risk is low. Ensure no user-identifiable info leaks in prompts. If brand names are sensitive, use generic placeholders in AI prompts.  
- **Network Security:** Use HTTPS for any API calls (e.g. OpenAI) and secure database connections.  
- **Rate Limits:** OpenAI API calls should be rate-limited (e.g. 1 request per anomaly, likely small enough not to hit limits).  
- **Logging/Audit:** Keep an audit log of anomalies and actions taken (who viewed/acknowledged them).  

### Data Retention & Policy  
- **Retention:** Keep raw data for 6–12 months (configurable). After that, either archive (e.g. CSV to cold storage) or store only aggregated monthly summaries.  
- **Backup:** Regularly back up the database and code.  
- **Compliance:** If using data containing personal info (e.g. user demographics), ensure compliance with GDPR/CCPA by anonymizing or discarding such fields.  

## Technical Architecture & Stack  

**Overview:** The solution is a **data pipeline + analytics + UI**. Key components: Python (Pandas/NumPy) for processing, a database (Postgres or Google BigQuery) for storage, Airflow/cron for scheduling, OpenAI GPT for explanations, and a React/Tailwind (DaisyUI) front-end.  

```mermaid
flowchart LR
    subgraph Ingestion
        A[Daily CSV Exports] -->|Load| B[Python ETL (Pandas)]
    end
    B -->|Transform & Clean| C[(Data Warehouse)] 
    subgraph Analysis
        C --> D[Anomaly Detector (Python rules)]
        D --> E[Alerts Table / JSON]
        D --> F[OpenAI GPT Explainer]
    end
    subgraph Presentation
        C --> G[React UI (Daisy/Tailwind)]
        E --> G
        F --> G
    end
```

- **Data Store (C):** A relational database or data warehouse. For a modest setup, SQLite or Postgres suffices (e.g. single Postgres instance). For scalability, a cloud DW (BigQuery, Snowflake) can store massive rows【33†L106-L114】.  
- **ETL (B):** A Python script or module (using Pandas) that loads the CSV into DataFrames, cleans it, computes derived metrics, and writes to the DB. This could be a standalone script or Airflow `PythonOperator`.  
- **Scheduler:** Airflow orchestrates the steps. It triggers the ETL daily, then runs the anomaly-detection job. The scheduler + a metadata DB is a proven pattern for pipelines【26†L12-L13】【19†L193-L201】.  
- **Anomaly Detector (D):** Python code implementing the rules engine. It queries the DB for “yesterday” and “baseline” metrics, applies conditions, and inserts any findings into an Alerts table (or memory structure).  
- **AI Explainer (F):** For each alert, Python calls the OpenAI API (ChatCompletion) to generate a natural-language explanation based on the anomaly data. Results are saved (with the alert).  
- **UI (G):** A web dashboard. We recommend React (a popular JS UI library【29†L10-L17】) with Tailwind CSS and DaisyUI for styling. This stack allows rapid building of responsive dashboards: Tailwind provides utility classes and DaisyUI adds pre-built component classes (e.g. `btn`, `card`)【7†L127-L130】【7†L212-L215】. The UI fetches data (via REST API or directly from DB) to populate summary charts and anomaly tables, and supports dynamic grouping filters (drill-down).  

**Deployment Options:**  
- **Local/VM:** For development or small use, deploy on a single Linux server (or even a powerful desktop). Install Python, Postgres, Node.js, etc.  
- **Containerized:** Package each component in Docker (ETL, API server, UI, DB). Use Docker Compose for a self-contained stack.  
- **Cloud:** Run on a cloud VM or Kubernetes. For DB, use managed Postgres or BigQuery. Use a managed Airflow (e.g. Astronomer, Cloud Composer).  
- **Cost Estimate:** 
  - *MVP* (single server, open-source tools): almost free (besides developer time).  
  - *Robust* (small cloud VM + managed DB): <$100/month for basic VPS + DB instance.  
  - *Enterprise* (cloud data warehouse + BI licenses + high SLA): thousands per month.  

**Tech Stack:** Python 3.x (Pandas, NumPy) for data ops【12†L19-L22】; PostgreSQL or Google BigQuery for storage【33†L106-L114】; Apache Airflow or Cron for scheduling【26†L12-L13】; OpenAI API (GPT-4 or GPT-3.5) for explanations【5†L49-L57】【14†L320-L328】; React + Tailwind/DaisyUI for frontend (or Streamlit as a lighter alternative). 

## Implementation Plan  

1. **Week 1 – Setup & Data Ingestion:**  
   - **Tasks:** Define CSV schema. Build initial Pandas ETL script that reads a sample CSV and loads to DB. Establish dev environment (Python, virtualenv, Git repo). Write unit tests for ingestion.  
   - **Deliverable:** Ingestion pipeline that populates database. Test: Loading a known sample CSV yields correct totals.  
2. **Week 2 – Baseline & Anomaly Rules:**  
   - **Tasks:** Implement functions to compute 7-day/28-day rolling baselines. Code anomaly rules (e.g. drop detection). Store alert results.  
   - **Deliverable:** Rule engine module. Test: Synthetic data with a drop >50% triggers an alert.  
3. **Week 3 – AI Explanations:**  
   - **Tasks:** Integrate OpenAI API calls. Define prompt templates. Generate explanations for sample alerts. Handle errors/rate limits.  
   - **Deliverable:** `generate_explanation()` function. Test: Given a sample anomaly, ensure OpenAI returns a plausible explanation.  
4. **Week 4 – API/Backend:**  
   - **Tasks:** (Optional) Build a simple API (e.g. Flask or FastAPI) to serve data to the UI. Or plan Streamlit app to visualize results. Securely store OpenAI key.  
   - **Deliverable:** Endpoint(s) for fetching anomalies and metrics. Test: UI (or cURL) can retrieve JSON of anomalies.  
5. **Week 5 – Frontend Dashboard:**  
   - **Tasks:** Scaffold React app with Tailwind + DaisyUI. Create pages: Dashboard (with summary charts, e.g. revenue by day, top publishers) and Drill interface (filterable table). Implement drill logic on UI side.  
   - **Deliverable:** Prototyped UI connecting to backend. Test: Clicking a publisher filters the data. Visual sanity check with mock data.  
6. **Week 6 – Integration & Testing:**  
   - **Tasks:** Run full pipeline end-to-end on real data. QA any bugs. Write unit tests for detection logic, edge cases (e.g. divide-by-zero when no clicks). Set up CI (e.g. GitHub Actions) to run tests on push.  
   - **Deliverable:** Working daily job. Test: A simulated day with known anomalies produces correct alerts, UI displays them.  

**Acceptance Criteria:** By completion, the system should (a) ingest new data without manual intervention, (b) flag expected anomalies on test cases, (c) display metrics and alerts in the UI, and (d) provide coherent text explanations. All code changes should pass automated tests.  

**Sample Unit Tests:** (in Python `pytest` style)  
```python
def test_ctr_calculation():
    df = pd.DataFrame({'Clicks':[50], 'Impressions':[1000]})
    assert calculate_ctr(df) == 0.05

def test_anomaly_detection():
    yest = {'Clicks': 1000, 'Conv': 50}
    today = {'Clicks': 800, 'Conv': 20}
    anomalies = detect_anomalies(yest, today)
    assert 'Conv drop' in anomalies  # e.g. 60% drop flagged

def test_openai_integration(monkeypatch):
    monkeypatch.setenv("OPENAI_KEY", "test-key")
    # simulate OpenAI call
    content = get_openai_explanation({'Publisher':'X','Change':'-40%'})
    assert "possible reason" in content  # crude check
```

**CI/CD:** Set up automated tests (as above) to run on each commit. For deployment, a simple strategy: a webhook or cron triggers pull of latest code and runs the pipeline daily. For enterprise, use Docker containers and GitHub Actions (or Jenkins) to build/test.  

```mermaid
gantt
    title Implementation Timeline (Sample)
    dateFormat  YYYY-MM-DD
    section Weeks 1-2
    Ingestion Pipeline:    done,    des1, 2026-05-20, 14d
    Baseline + Rules:      active,  des2, after des1, 7d
    section Week 3
    OpenAI Integration:    des3, after des2, 7d
    Backend/API:           des4, after des3, 5d
    section Weeks 4-5
    Frontend Dashboard:    des5, after des4, 14d
    section Week 6
    Testing & Refinement:  des6, after des5, 7d
```

## OpenAI Prompt Templates (Anomaly Explanation)  
Use the ChatGPT API (chat completion) to convert raw anomalies into plain text. The prompt should set the context as an AdTech analyst. For example:

> **System Prompt:** “You are an expert AdTech analyst. Given daily advertising metrics and any detected anomaly, explain in simple terms what might have caused it and recommend next steps.”  
> **User Prompt (Example):**  
> ```
> Publisher: Cartlinks
> Brand: Temu
> Yesterday (2026-05-18): Clicks=2000, Conversions=100, Revenue=$200.00 (RPC=0.10)
> Today (2026-05-19):   Clicks=3000, Conversions=30,  Revenue=$90.00  (RPC=0.03)
> Anomaly: Conversion rate dropped from 5% to 1% (-80%), RPC dropped from $0.10 to $0.03 (-70%).
> Explain possible reasons and suggest actions.
> ```  
> **Parameters:** model=gpt-4 (or gpt-3.5-turbo), temperature=0.6, max_tokens=150.  
> **Expected Output:** A short list or paragraph, e.g.:
> *“Temu’s performance plummeted: clicks spiked 50% but conversions fell 70%. This could be due to broken tracking (pixel issue), a paused or capped offer, or low-quality traffic being sent. Check if the Temu campaign was paused or if the conversion pixel fired correctly. If traffic quality is poor, consider redirecting it to other brands.”*  

Another template (multi-anomaly):  

> **User Prompt:**  
> ```
> We have multiple anomalies today:
> 1. Publisher=Amtech, Brand=Walmart: Conversions down 60%, RPC down 50%.
> 2. Publisher=Cartlinks, Brand=Temu: Clicks up 200%, Conversions unchanged.
> Provide possible causes and recommended fixes for each.
> ```  

These prompts guide the LLM to give targeted insights. Use a moderate temperature (0.5–0.7) for creativity. The OpenAI API call in Python might look like:  
```python
response = openai.ChatCompletion.create(
    model="gpt-4",
    messages=[
        {"role": "system", "content": "You are an AdTech data analyst."},
        {"role": "user", "content": prompt_text}
    ],
    temperature=0.6,
    max_tokens=150
)
explanation = response.choices[0].message.content
```  

## Example Python Pseudocode  

```python
import pandas as pd
from datetime import date, timedelta

# Ingest CSV into DataFrame
df_today = pd.read_csv("2026-05-19.csv")

# Normalize/clean
df_today.fillna(0, inplace=True)

# Compute derived metrics
df_today['CTR'] = df_today['Clicks'] / df_today['Impressions']
df_today['RPC'] = df_today['Revenue'] / df_today['Clicks']

# Load yesterday’s data for comparison
df_yesterday = pd.read_csv("2026-05-18.csv")

# Example rule: flag publishers with huge conv drop
alerts = []
for pub in set(df_today['Publisher']):
    conv_today = df_today[df_today['Publisher']==pub]['Conversions'].sum()
    conv_yest  = df_yesterday[df_yesterday['Publisher']==pub]['Conversions'].sum()
    if conv_yest > 0:
        change = (conv_today - conv_yest) / conv_yest
        if change < -0.5:  # more than 50% drop
            alerts.append({
                'Publisher': pub,
                'Metric': 'Conversions',
                'Change%': f"{change*100:.0f}%"
            })

# Example: call OpenAI for explanation of each alert
import openai
openai.api_key = "YOUR_API_KEY"
for alert in alerts:
    prompt = f"Publisher {alert['Publisher']} had conversions drop {alert['Change%']}. Possible reasons?"
    res = openai.ChatCompletion.create(
        model="gpt-4",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=100
    )
    alert['Explanation'] = res.choices[0].message.content
```

*(This is illustrative pseudocode, not full implementation.)*

## Security, Privacy & Data Policy  
- **API Keys:** Keep the OpenAI key and any DB credentials out of source code (use environment vars or a secrets manager).  
- **Data Privacy:** Ad performance data typically isn’t personal. Avoid sending any user IDs or emails to OpenAI. Strip any sensitive identifiers before analysis.  
- **Encryption:** Use TLS for all network traffic (database connections, API calls).  
- **Access Control:** If deployed multi-user, enforce login/auth (e.g. protect the React app) so only authorized analysts see the data.  
- **Data Retention Policy:** Regularly purge or archive data beyond the retention window. Document the policy (e.g. “delete raw data after 1 year, keep aggregated summaries indefinitely”).  
- **Compliance:** If applicable (GDPR, etc.), ensure users can request deletion of any personal data. Our focus on ad metrics likely avoids regulated personal info, but log any user access for audit.

## Approach Comparison  

| Approach               | Quick MVP (Sheets+Pandas)                        | Robust (Python/SQL + React)                        | Enterprise (Warehouse + BI + ML)                 |
|------------------------|---------------------------------------------------|----------------------------------------------------|-------------------------------------------------|
| **Description**        | Manual export to Google Sheets/Excel; basic pivot tables; occasional Python scripts for anomalies. | Automated pipeline: Python ETL → Postgres/SQLite; Airflow cron; React+Tailwind UI; OpenAI for notes. | Fully managed: Data warehouse (BigQuery/Redshift) for data; ETL/Orchestration (Airflow/DBT); BI tool (Looker/PowerBI); ML anomaly detection. |
| **Tools**              | Google Sheets, Excel formulas, ad-hoc Python.     | Python 3.x (Pandas, NumPy), Postgres or SQLite, Airflow (or cron), OpenAI GPT, React+DaisyUI/Tailwind (or Streamlit). | Cloud DW (BigQuery, Snowflake), Scheduled ETL (Airflow/AWS Glue), Enterprise BI (Tableau/Looker), ML monitors (Monte Carlo, Datafold). |
| **Features**           | Fast setup; no coding for dashboard. Manual alerts (email/manual check). | Automatic data loading and checking daily. Custom drill-down UI. Automated alerts with explanations. | Scalable to billions of rows, SLAs, integrated cross-channel views, ML-based anomaly detection, centralized logging. |
| **Scalability**        | Low (hundreds of rows). Manual effort scales poorly. | Medium (millions of rows). Sufficient for SMB/mid-market. | High (petabytes). For large agencies/enterprises. |
| **Cost**              | Very low (free/office tools). Only time cost.     | Low–Medium. Dev time + small server costs (VPS or cloud instance). Minor API costs (OpenAI tokens). | High. Licensed BI, cloud storage/compute. Ongoing SaaS fees. |
| **Time to MVP**        | 1–2 days (if data is simple).                     | 4–8 weeks (pipeline, UI, AI integration).         | 3+ months (infrastructure setup, data modeling, team). |
| **Reliability**        | Low (error-prone manual steps).                   | Medium. Automated but needs maintenance.          | High. Robust infra and processes. |

This comparison shows a phased strategy. Initially, an analyst might manually use Sheets and Python to find drops. A **robust solution** (our target) automates this with modest cost and technology, turning alerts into actionable insights. A full **enterprise system** with data warehousing and ML is possible later but involves much more investment.

**Assumptions:** (listed for clarity)  
- ~1M rows/day (est. small affiliate network); retention = 6–12 months.  
- Thresholds: ~30–50% changes to trigger alerts.  
- Use open-source tools primarily.  
- 1–2 data engineers/developers, part-time 1 analyst user.  

## Conclusion  
The proposed solution meets the requirement of daily AdTech monitoring with drill-down and anomaly explanations. It leverages Python/Pandas for analysis【12†L19-L22】, OpenAI for natural-language insights【5†L49-L57】【14†L320-L328】, and modern web UI tech (React + Tailwind/DaisyUI【7†L127-L130】【29†L10-L17】). Scheduled automation (Airflow) ensures timely updates【26†L12-L13】. With this, AdOps teams can shift from manual dashboard-poking to proactive, data-driven alerting, directly improving ROI. 

