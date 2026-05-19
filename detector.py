import pandas as pd
import numpy as np
import math
import db

def _run_detection_on_df(df_today, df_history, target_date, is_brand_level=False) -> list:
    # 1. Compute baseline average metrics
    baseline_agg = df_history.groupby(['publisher', 'brand']).agg({
        'impressions': 'mean',
        'clicks': 'mean',
        'conversions': 'mean',
        'spend': 'mean',
        'revenue': 'mean'
    }).reset_index()
    
    baseline_agg.rename(columns={
        'impressions': 'base_impr',
        'clicks': 'base_clicks',
        'conversions': 'base_conv',
        'spend': 'base_spend',
        'revenue': 'base_revenue'
    }, inplace=True)
    
    # Derived baseline metrics
    baseline_agg['base_ctr'] = (baseline_agg['base_clicks'] / baseline_agg['base_impr']).fillna(0.0)
    baseline_agg['base_rpc'] = (baseline_agg['base_revenue'] / baseline_agg['base_clicks']).fillna(0.0)
    baseline_agg['base_conv_rate'] = (baseline_agg['base_conv'] / baseline_agg['base_clicks']).fillna(0.0)
    baseline_agg['base_profit'] = baseline_agg['base_revenue'] - baseline_agg['base_spend']
    
    # 2. Merge today's data with baseline
    merged = pd.merge(df_today, baseline_agg, on=['publisher', 'brand'], how='inner')
    
    # Derived target date metrics
    merged['ctr'] = (merged['clicks'] / merged['impressions']).fillna(0.0)
    merged['rpc'] = (merged['revenue'] / merged['clicks']).fillna(0.0)
    merged['conv_rate'] = (merged['conversions'] / merged['clicks']).fillna(0.0)
    merged['profit'] = merged['revenue'] - merged['spend']
    
    anomalies = []
    
    # 3. Run Rules Engine
    for _, row in merged.iterrows():
        pub = row['publisher']
        brand = row['brand']
        
        # --- RULE 1: Conversion Drop ---
        if row['base_conv'] >= 5:
            change_percent = (row['conversions'] - row['base_conv']) / row['base_conv']
            if change_percent <= -0.50:
                severity = abs(change_percent) * math.log(row['base_conv'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'Conversions',
                    'value_baseline': float(row['base_conv']),
                    'value_actual': float(row['conversions']),
                    'change_percent': float(change_percent),
                    'severity_score': float(severity)
                })
                
        # --- RULE 2: RPC Drop ---
        if row['base_clicks'] >= 50 and row['base_rpc'] > 0:
            change_percent = (row['rpc'] - row['base_rpc']) / row['base_rpc']
            if change_percent <= -0.50:
                severity = abs(change_percent) * math.log(row['base_clicks'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'RPC',
                    'value_baseline': float(row['base_rpc']),
                    'value_actual': float(row['rpc']),
                    'change_percent': float(change_percent),
                    'severity_score': float(severity)
                })
                
        # --- RULE 3: CTR Drop ---
        if row['base_clicks'] >= 50 and row['base_ctr'] > 0:
            change_percent = (row['ctr'] - row['base_ctr']) / row['base_ctr']
            if change_percent <= -0.30:
                severity = abs(change_percent) * math.log(row['base_clicks'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'CTR',
                    'value_baseline': float(row['base_ctr']),
                    'value_actual': float(row['ctr']),
                    'change_percent': float(change_percent),
                    'severity_score': float(severity)
                })
                
        # --- RULE 4: Click Spike with flat/lower conversions ---
        if row['base_clicks'] >= 50:
            click_change = (row['clicks'] - row['base_clicks']) / row['base_clicks']
            conv_change = (row['conversions'] - row['base_conv']) / row['base_conv'] if row['base_conv'] > 0 else 0.0
            if click_change >= 0.50 and conv_change <= 0.10:
                severity = click_change * math.log(row['base_clicks'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'Clicks (Traffic Spike)',
                    'value_baseline': float(row['base_clicks']),
                    'value_actual': float(row['clicks']),
                    'change_percent': float(click_change),
                    'severity_score': float(severity)
                })
                
        # --- RULE 5: Critical Zero Conversions ---
        if row['base_conv'] >= 10 and row['conversions'] == 0:
            severity = 1.0 * math.log(row['base_conv'] + 1) * 2.0
            anomalies.append({
                'date': target_date,
                'publisher': pub,
                'brand': brand,
                'metric': 'Zero Conversions',
                'value_baseline': float(row['base_conv']),
                'value_actual': 0.0,
                'change_percent': -1.0,
                'severity_score': float(severity)
            })
            
        # --- RULE 6: Revenue Drop ---
        if row['base_revenue'] >= 50:
            change_percent = (row['revenue'] - row['base_revenue']) / row['base_revenue']
            if change_percent <= -0.50:
                severity = abs(change_percent) * math.log(row['base_revenue'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'Revenue',
                    'value_baseline': float(row['base_revenue']),
                    'value_actual': float(row['revenue']),
                    'change_percent': float(change_percent),
                    'severity_score': float(severity)
                })

        # --- RULE 7: Profit Regression ---
        if row['base_profit'] >= 5.0:
            actual_profit = row['profit']
            change_percent = (actual_profit - row['base_profit']) / row['base_profit']
            if change_percent <= -0.50 or actual_profit <= 0:
                bounded_change = max(change_percent, -1.0)
                severity = abs(bounded_change) * math.log(row['base_clicks'] + 1)
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'Profit',
                    'value_baseline': float(row['base_profit']),
                    'value_actual': float(actual_profit),
                    'change_percent': float(bounded_change),
                    'severity_score': float(severity)
                })

        # --- RULE 8: Traffic & Profit Decline ---
        if row['base_clicks'] >= 30 and row['base_profit'] >= 5.0:
            click_change = (row['clicks'] - row['base_clicks']) / row['base_clicks']
            profit_change = (row['profit'] - row['base_profit']) / row['base_profit']
            if click_change <= -0.35 and (profit_change <= -0.35 or row['profit'] <= 0):
                severity = abs(click_change) * math.log(row['base_clicks'] + 1) * 1.5
                anomalies.append({
                    'date': target_date,
                    'publisher': pub,
                    'brand': brand,
                    'metric': 'Traffic & Profit Decline',
                    'value_baseline': float(row['base_profit']),
                    'value_actual': float(row['profit']),
                    'change_percent': float(profit_change),
                    'severity_score': float(severity)
                })
                
    return anomalies

def detect_anomalies_for_date(target_date: str) -> list:
    """
    Computes baseline metrics prior to target_date and flags anomalies
    at both granular (publisher+brand) and macro (brand overall) levels.
    """
    conn = db.get_connection()
    target_dt = pd.to_datetime(target_date)
    start_dt = (target_dt - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    end_dt = (target_dt - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    
    # 1. Fetch metrics for target date (Granular)
    df_today_granular = pd.read_sql_query("""
    SELECT publisher, brand, 
           SUM(impressions) as impressions,
           SUM(clicks) as clicks,
           SUM(conversions) as conversions,
           SUM(spend) as spend,
           SUM(revenue) as revenue
    FROM campaign_metrics
    WHERE date = ?
    GROUP BY publisher, brand
    """, conn, params=(target_date,))
    
    # 2. Fetch baseline data (Granular)
    df_history_granular = pd.read_sql_query("""
    SELECT publisher, brand, date,
           SUM(impressions) as impressions,
           SUM(clicks) as clicks,
           SUM(conversions) as conversions,
           SUM(spend) as spend,
           SUM(revenue) as revenue
    FROM campaign_metrics
    WHERE date >= ? AND date <= ?
    GROUP BY publisher, brand, date
    """, conn, params=(start_dt, end_dt))
    
    # 3. Fetch metrics for target date (Macro Brand level)
    df_today_brand = pd.read_sql_query("""
    SELECT 'All Publishers' as publisher, brand, 
           SUM(impressions) as impressions,
           SUM(clicks) as clicks,
           SUM(conversions) as conversions,
           SUM(spend) as spend,
           SUM(revenue) as revenue
    FROM campaign_metrics
    WHERE date = ?
    GROUP BY brand
    """, conn, params=(target_date,))
    
    # 4. Fetch baseline data (Macro Brand level)
    df_history_brand = pd.read_sql_query("""
    SELECT 'All Publishers' as publisher, brand, date,
           SUM(impressions) as impressions,
           SUM(clicks) as clicks,
           SUM(conversions) as conversions,
           SUM(spend) as spend,
           SUM(revenue) as revenue
    FROM campaign_metrics
    WHERE date >= ? AND date <= ?
    GROUP BY brand, date
    """, conn, params=(start_dt, end_dt))
    
    conn.close()
    
    anomalies = []
    
    # Run granular campaign-level checks
    if not df_today_granular.empty and not df_history_granular.empty:
        anomalies.extend(_run_detection_on_df(df_today_granular, df_history_granular, target_date, is_brand_level=False))
        
    # Run macro brand-level checks
    if not df_today_brand.empty and not df_history_brand.empty:
        anomalies.extend(_run_detection_on_df(df_today_brand, df_history_brand, target_date, is_brand_level=True))
        
    # Sort all anomalies by severity score descending
    anomalies = sorted(anomalies, key=lambda x: x['severity_score'], reverse=True)
    return anomalies

