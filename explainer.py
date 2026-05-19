import os
import google.generativeai as genai
import db
import pandas as pd

# Configure Gemini API if key is present
API_KEY = os.environ.get("GEMINI_API_KEY")
USE_REAL_AI = False

if API_KEY:
    try:
        genai.configure(api_key=API_KEY)
        # We will use gemini-1.5-flash as it is free-tier eligible and very fast
        model = genai.GenerativeModel("gemini-1.5-flash")
        USE_REAL_AI = True
    except Exception as e:
        print(f"Error configuring Gemini API: {e}. Falling back to Rule-based Explainer.")
        USE_REAL_AI = False

def get_ai_explanation(anomaly: dict) -> str:
    """
    Generates a human-readable explanation for a campaign anomaly.
    Uses Gemini API if available, otherwise generates a high-quality mock explanation.
    """
    pub = anomaly.get("publisher", "Unknown Publisher")
    brand = anomaly.get("brand", "Unknown Brand")
    metric = anomaly.get("metric", "Unknown Metric")
    baseline = anomaly.get("value_baseline", 0.0)
    actual = anomaly.get("value_actual", 0.0)
    pct = anomaly.get("change_percent", 0.0)
    pct_str = f"{pct * 100:.1f}%"
    
    # Query database to find which publisher contributed to the drop if this is a Brand level anomaly
    worst_pub = None
    worst_pub_profit_diff = 0.0
    worst_pub_click_diff = 0.0
    
    if pub == "All Publishers":
        try:
            conn = db.get_connection()
            target_dt = pd.to_datetime(anomaly['date'])
            start_dt = (target_dt - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
            end_dt = (target_dt - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            
            # Today's profit/clicks per publisher
            df_pub_today = pd.read_sql_query("""
                SELECT publisher, 
                       SUM(clicks) as clicks,
                       (SUM(revenue) - SUM(spend)) as profit
                FROM campaign_metrics
                WHERE date = ? AND brand = ?
                GROUP BY publisher
            """, conn, params=(anomaly['date'], brand))
            
            # Baseline profit/clicks per publisher
            df_pub_base = pd.read_sql_query("""
                SELECT publisher, 
                       AVG(profit) as base_profit,
                       AVG(clicks) as base_clicks
                FROM (
                    SELECT publisher, date,
                           (SUM(revenue) - SUM(spend)) as profit,
                           SUM(clicks) as clicks
                    FROM campaign_metrics
                    WHERE date >= ? AND date <= ? AND brand = ?
                    GROUP BY publisher, date
                )
                GROUP BY publisher
            """, conn, params=(start_dt, end_dt, brand))
            conn.close()
            
            if not df_pub_today.empty and not df_pub_base.empty:
                merged = pd.merge(df_pub_today, df_pub_base, on='publisher', how='outer').fillna(0.0)
                merged['profit_diff'] = merged['profit'] - merged['base_profit']
                merged['click_diff'] = merged['clicks'] - merged['base_clicks']
                merged = merged.sort_values(by='profit_diff')
                
                if not merged.empty:
                    worst_pub_row = merged.iloc[0]
                    worst_pub = worst_pub_row['publisher']
                    worst_pub_profit_diff = worst_pub_row['profit_diff']
                    worst_pub_click_diff = worst_pub_row['click_diff']
        except Exception as ex:
            print(f"Error querying contributor publisher: {ex}")

    if USE_REAL_AI:
        try:
            contrib_info = ""
            if pub == "All Publishers" and worst_pub and worst_pub_profit_diff < -1.0:
                contrib_info = f"\nPrimary Contributor to Drop: Publisher '{worst_pub}' experienced a profit change of ${worst_pub_profit_diff:.2f} and click change of {worst_pub_click_diff:+.0f}."
                
            prompt = (
                f"You are an expert AdTech data analyst. Explain the following campaign performance anomaly in simple terms and suggest specific next steps.\n\n"
                f"Publisher: {pub}\n"
                f"Brand: {brand}\n"
                f"Metric: {metric}\n"
                f"Baseline: {baseline:.4f}\n"
                f"Actual Today: {actual:.4f}\n"
                f"Change: {pct_str}{contrib_info}\n\n"
                f"Provide a short, 2-3 sentence human-friendly summary of what might have caused this and how to triage it. Keep the tone professional, direct, and analytical. Do not use markdown formatting (like bolding or bullet points) in your response."
            )
            
            response = model.generate_content(prompt)
            explanation = response.text.strip()
            if explanation:
                return explanation
        except Exception as e:
            print(f"Gemini API generation failed: {e}. Using mock explainer.")
            
    # Mock Explainer Fallback (detailed, realistic summaries based on the anomaly type)
    worst_pub_suffix = ""
    if pub == "All Publishers" and worst_pub and worst_pub_profit_diff < -1.0:
        worst_pub_suffix = f" This decline was primarily driven by publisher '{worst_pub}', where profit dropped by ${abs(worst_pub_profit_diff):.2f} (clicks changed by {worst_pub_click_diff:+.0f})."

    if "Zero Conversions" in metric or metric == "Zero Conversions":
        return (
            f"CRITICAL: Conversions on {pub} for {brand} dropped to zero today (baseline was {baseline:.1f}). "
            f"This highly suggests a severe tracking link break, an expired redirect URL, or conversion pixel misconfiguration. "
            f"Pause traffic routing immediately and test the click-to-conversion flow."
        )
        
    elif metric == "Profit":
        return (
            f"Overall brand profit for {brand} declined by {pct_str} (down to ${actual:.2f} today vs. ${baseline:.2f} baseline).{worst_pub_suffix}"
            f" Check if the advertiser offer was paused, budget cap hit, or tracking sync delayed."
        )

    elif metric == "Traffic & Profit Decline":
        return (
            f"Brand {brand} experienced a combined traffic and profit contraction today, with profit dropping by {pct_str} to ${actual:.2f} (baseline was ${baseline:.2f}).{worst_pub_suffix}"
            f" This indicates a pullback in clicks from core traffic sources, potentially due to ad inventory changes or campaign pauses."
        )
        
    elif "Conversions" in metric:
        return (
            f"Conversions for {brand} on {pub} fell by {pct_str}. "
            f"This drop might indicate a tracking pixel breakdown or that the campaign reached its daily budget cap early.{worst_pub_suffix}"
            f" Verify conversion fires in the advertiser's network console and check campaign status."
        )
        
    elif "RPC" in metric:
        return (
            f"Revenue Per Click (RPC) for {brand} on {pub} declined by {pct_str}. "
            f"Traffic clicks remain active, but conversion rate is lower or payouts were reduced.{worst_pub_suffix}"
            f" Check if there were landing page modifications, offer payout cuts, or lower quality sources redirected."
        )
        
    elif "CTR" in metric:
        return (
            f"CTR for {brand} on {pub} fell by {pct_str}. "
            f"This suggests ad placement fatigue or changes in placements by the publisher.{worst_pub_suffix}"
            f" Review recent banner updates or audience targeting settings."
        )
        
    elif "Click" in metric:
        return (
            f"Clicks for {brand} on {pub} spiked by {pct_str} while conversions remained flat. "
            f"This pattern is a strong indicator of low-quality/bot traffic or accidental click placements.{worst_pub_suffix}"
            f" Audit referring publisher sub-IDs and verify traffic authenticity."
        )
        
    elif "Revenue" in metric:
        return (
            f"Revenue for {brand} on {pub} dropped by {pct_str}.{worst_pub_suffix}"
            f" This is driven by lower margins or lower advertiser payouts today. "
            f"Review daily advertiser cost (spend) vs revenue to check campaign margins."
        )
        
    else:
        return (
            f"The {metric} metric for {brand} on {pub} changed by {pct_str} vs baseline.{worst_pub_suffix}"
            f" Investigate the publisher traffic log for any changes in campaigns, creative materials, or technical errors."
        )

