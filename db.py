import sqlite3
import pandas as pd
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "adtech_analytics.db")

def get_connection():
    return sqlite3.connect(DB_PATH)

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # Create campaign_metrics table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS campaign_metrics (
        date TEXT,
        publisher TEXT,
        brand TEXT,
        platform TEXT,
        country TEXT,
        impressions INTEGER,
        clicks INTEGER,
        conversions INTEGER,
        spend REAL,
        revenue REAL,
        ctr REAL,
        cpc REAL,
        conv_rate REAL,
        rpc REAL
    )
    """)
    
    # Create unique index to speed up drill-down queries and prevent duplicates
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_metrics_lookup 
    ON campaign_metrics (date, publisher, brand, platform, country)
    """)
    
    # Create anomalies table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS anomalies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT,
        publisher TEXT,
        brand TEXT,
        metric TEXT,
        value_baseline REAL,
        value_actual REAL,
        change_percent REAL,
        severity_score REAL,
        explanation TEXT,
        UNIQUE(date, publisher, brand, metric)
    )
    """)
    
    conn.commit()
    conn.close()

def save_metrics(df: pd.DataFrame, target_date: str):
    """
    Saves a DataFrame of campaign metrics for a specific target_date.
    Ensures idempotency by deleting any existing metrics for target_date first.
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    # Delete existing metrics for this date to support clean re-runs
    cursor.execute("DELETE FROM campaign_metrics WHERE date = ?", (target_date,))
    conn.commit()
    
    # Compute derived metrics before saving to database
    # Fill division by zero with 0.0
    df['ctr'] = (df['clicks'] / df['impressions']).fillna(0.0)
    df['cpc'] = (df['spend'] / df['clicks']).fillna(0.0)
    df['conv_rate'] = (df['conversions'] / df['clicks']).fillna(0.0)
    df['rpc'] = (df['revenue'] / df['clicks']).fillna(0.0)
    
    # Write to SQLite
    df.to_sql("campaign_metrics", conn, if_exists="append", index=False)
    conn.close()

def save_anomalies(anomalies_list: list):
    """
    Saves a list of anomaly dictionaries to the database.
    """
    if not anomalies_list:
        return
    conn = get_connection()
    cursor = conn.cursor()
    
    # Convert list of dicts to DataFrame and save to DB
    df = pd.DataFrame(anomalies_list)
    
    # Use INSERT OR REPLACE for anomalies to make it idempotent
    for _, row in df.iterrows():
        cursor.execute("""
        INSERT OR REPLACE INTO anomalies 
        (date, publisher, brand, metric, value_baseline, value_actual, change_percent, severity_score, explanation)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            row['date'], row['publisher'], row['brand'], row['metric'], 
            row['value_baseline'], row['value_actual'], row['change_percent'], 
            row['severity_score'], row.get('explanation', '')
        ))
    
    conn.commit()
    conn.close()

def get_anomalies(date_str: str):
    """
    Fetches anomalies for a given date, ordered by severity score descending.
    """
    conn = get_connection()
    df = pd.read_sql_query("""
    SELECT publisher, brand, metric, value_baseline, value_actual, change_percent, severity_score, explanation
    FROM anomalies 
    WHERE date = ?
    ORDER BY severity_score DESC
    """, conn, params=(date_str,))
    conn.close()
    return df.to_dict(orient="records")

def get_dashboard_summary(date_str: str):
    """
    Fetches overall stats for a specific date (Revenue, CTR, CPC, Spend, Conversions)
    and their comparison with the previous day.
    """
    conn = get_connection()
    
    # Sum metrics for today
    query_today = """
    SELECT 
        SUM(impressions) as impressions,
        SUM(clicks) as clicks,
        SUM(conversions) as conversions,
        SUM(spend) as spend,
        SUM(revenue) as revenue
    FROM campaign_metrics 
    WHERE date = ?
    """
    df_today = pd.read_sql_query(query_today, conn, params=(date_str,))
    
    # Parse yesterday's date
    yesterday_date = (pd.to_datetime(date_str) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    df_yesterday = pd.read_sql_query(query_today, conn, params=(yesterday_date,))
    conn.close()
    
    if df_today.empty or df_today['impressions'].iloc[0] is None:
        return None
        
    stats = {}
    for col in ['impressions', 'clicks', 'conversions', 'spend', 'revenue']:
        today_val = float(df_today[col].iloc[0] or 0.0)
        yesterday_val = float(df_yesterday[col].iloc[0] or 0.0) if not df_yesterday.empty and df_yesterday[col].iloc[0] is not None else 0.0
        
        stats[col] = {
            'value': today_val,
            'change': today_val - yesterday_val,
            'change_percent': ((today_val - yesterday_val) / yesterday_val * 100.0) if yesterday_val > 0 else 0.0
        }
        
    # Derived totals
    clicks_t = stats['clicks']['value']
    impr_t = stats['impressions']['value']
    spend_t = stats['spend']['value']
    rev_t = stats['revenue']['value']
    
    stats['ctr'] = {
        'value': (clicks_t / impr_t) if impr_t > 0 else 0.0
    }
    stats['cpc'] = {
        'value': (spend_t / clicks_t) if clicks_t > 0 else 0.0
    }
    stats['rpc'] = {
        'value': (rev_t / clicks_t) if clicks_t > 0 else 0.0
    }
    
    return stats

def clear_all_data():
    """
    Clears all tables in the database (campaign_metrics and anomalies)
    to purge any existing dummy/sample data.
    """
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM campaign_metrics")
    cursor.execute("DELETE FROM anomalies")
    conn.commit()
    conn.close()

def get_brand_momentum(date_str: str, publisher: str = None):
    """
    Calculates brand momentum for a given reference date compared to the previous 6 days.
    Returns a dict with 'gainers' and 'losers'.
    """
    conn = get_connection()
    
    # Target date
    target_dt = pd.to_datetime(date_str)
    # Range: past 7 days (including target date)
    start_dt = (target_dt - pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    
    # Fetch campaign metrics for this window
    query = """
    SELECT date, publisher, brand, spend, revenue, clicks, conversions
    FROM campaign_metrics
    WHERE date >= ? AND date <= ?
    """
    params = [start_dt, date_str]
    if publisher:
        query += " AND publisher = ?"
        params.append(publisher)
        
    df = pd.read_sql_query(query, conn, params=params)
    conn.close()
    
    if df.empty:
        return {"gainers": [], "losers": []}
        
    # Calculate profit
    df['profit'] = df['revenue'] - df['spend']
    
    # Split into target date vs previous days
    df_target = df[df['date'] == date_str]
    df_prev = df[df['date'] < date_str]
    
    # Aggregate target date metrics by brand
    brand_target = df_target.groupby('brand').agg({
        'profit': 'sum',
        'revenue': 'sum',
        'spend': 'sum',
        'clicks': 'sum',
        'conversions': 'sum'
    }).rename(columns={
        'profit': 'today_profit',
        'revenue': 'today_revenue',
        'spend': 'today_spend',
        'clicks': 'today_clicks',
        'conversions': 'today_conversions'
    })
    
    # Aggregate previous metrics by brand (mean profit per day)
    if not df_prev.empty:
        brand_prev_daily = df_prev.groupby(['brand', 'date']).agg({'profit': 'sum'}).reset_index()
        brand_prev = brand_prev_daily.groupby('brand').agg({'profit': 'mean'}).rename(columns={'profit': 'baseline_profit'})
    else:
        brand_prev = pd.DataFrame(columns=['baseline_profit'])
        brand_prev.index.name = 'brand'
    
    # Combine target and previous
    combined = pd.merge(brand_target, brand_prev, on='brand', how='outer').fillna(0.0)
    
    # Calculate difference
    combined['diff'] = combined['today_profit'] - combined['baseline_profit']
    
    # Calculate percentage change
    def pct_change(row):
        base = row['baseline_profit']
        if base == 0.0:
            return 100.0 if row['today_profit'] > 0 else (0.0 if row['today_profit'] == 0 else -100.0)
        return (row['today_profit'] - base) / abs(base) * 100.0
        
    combined['change_percent'] = combined.apply(pct_change, axis=1)
    
    # Reset index to get brand column
    combined = combined.reset_index()
    
    # Sort
    gainers_df = combined[combined['diff'] > 0].sort_values(by='diff', ascending=False).head(10)
    losers_df = combined[combined['diff'] < 0].sort_values(by='diff', ascending=True).head(10)
    
    return {
        "gainers": gainers_df.to_dict(orient="records"),
        "losers": losers_df.to_dict(orient="records")
    }

