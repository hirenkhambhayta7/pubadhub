import sys
import os
import argparse
import datetime
import pandas as pd
from playwright.sync_api import sync_playwright

# Ensure workspace packages are importable
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import db
import detector
import explainer

def get_date_range(days=7):
    # Retrieve the last N days (excluding today, ending yesterday)
    today = datetime.date.today()
    dates = []
    for i in range(days, 0, -1):
        dt = today - datetime.timedelta(days=i)
        dates.append(dt.strftime("%Y-%m-%d"))
    return dates

def scrape_and_sync(publisher_name, days=7, cdp_port=None):
    # Initialize local db tables
    db.init_db()
    
    dates_to_sync = get_date_range(days)
    print(f"Starting sync for publisher: '{publisher_name}' over {days} days: {dates_to_sync}")
    
    with sync_playwright() as p:
        # Connect to existing Chrome debug port if running, or launch Chromium
        if cdp_port:
            print(f"Connecting to debug Chrome port {cdp_port}...")
            try:
                browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
                context = browser.contexts[0]
                page = context.pages[0] if context.pages else context.new_page()
            except Exception as ex:
                print(f"Failed to connect via CDP: {ex}. Launching normal chromium...")
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
        else:
            print("Launching headless Chromium...")
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            
        try:
            # Resolve publisher name to ID
            pub_mapping = {
                "cartlinks": "32",
                "cartlink": "32"
            }
            pub_key = publisher_name.lower().strip()
            if pub_key in pub_mapping:
                publisher_id = pub_mapping[pub_key]
            elif publisher_name.isdigit():
                publisher_id = publisher_name
            else:
                print(f"Warning: Publisher '{publisher_name}' not in mapping. Using temporary ID 32 for testing.")
                publisher_id = "32"
                
            # 1. Scrape each date sequentially (chronological order)
            for date_str in dates_to_sync:
                print(f"Scraping metrics for date: {date_str}...")
                report_url = f"https://admin.pubadhub.com/drill-report?from={date_str}&to={date_str}&publishers={publisher_id}&brands=all"
                print(f"Loading direct URL: {report_url}")
                page.goto(report_url)
                
                # Wait for data table to load
                page.wait_for_load_state("networkidle")
                page.wait_for_selector("table tbody tr", timeout=15000)
                page.wait_for_timeout(1000)
                
                # Verify if first column is Brand, if not click Brand grouping label
                first_th = page.query_selector("table thead th")
                if first_th and "brand" not in first_th.inner_text().lower():
                    print("First column is not Brand. Clicking 'Brand' grouping label...")
                    page.click("label:has-text('Brand')")
                    page.wait_for_timeout(1500)
                
                daily_records = []
                page_num = 1
                
                while True:
                    table_rows = page.query_selector_all("table tbody tr")
                    
                    for row in table_rows:
                        cells = row.query_selector_all("td")
                        if len(cells) >= 10:
                            brand_name = cells[0].inner_text().strip()
                            if brand_name.lower() in ('total', 'no matching records found', 'loading...'):
                                continue
                                
                            try:
                                # Clean commas and currency symbols
                                clicks = int(cells[1].inner_text().replace(",", "").strip() or 0)
                                pub_rev = float(cells[2].inner_text().replace("$", "").replace(",", "").strip() or 0.0)
                                gross_rev = float(cells[3].inner_text().replace("$", "").replace(",", "").strip() or 0.0)
                                conversions = int(cells[8].inner_text().replace(",", "").strip() or 0)
                                
                                # Replicate DB mapping
                                daily_records.append({
                                    "date": date_str,
                                    "publisher": publisher_name,
                                    "brand": brand_name,
                                    "platform": "Web",
                                    "country": "US",
                                    "impressions": int(clicks * 20),
                                    "clicks": clicks,
                                    "conversions": conversions,
                                    "spend": pub_rev,      # 'pub revenue' is spend (cost of traffic)
                                    "revenue": gross_rev   # 'gross revenue' is revenue
                                })
                            except ValueError as ve:
                                # Row might be header or placeholder
                                continue
                                
                    # Pagination: check if Next is available and active
                    next_btn = page.query_selector(".dataTables_paginate .next a")
                    if not next_btn:
                        next_btn = page.query_selector("a:has-text('Next')")
                        
                    if not next_btn:
                        break
                        
                    parent_li = page.evaluate("el => el.parentElement.className", next_btn)
                    if "disabled" in parent_li:
                        break
                        
                    next_btn.click()
                    page.wait_for_timeout(1000)
                    page_num += 1
                    
                print(f"Scraped {len(daily_records)} brand metrics for {date_str}.")
                
                if daily_records:
                    # Ingest daily metrics into database
                    df = pd.DataFrame(daily_records)
                    db.save_metrics(df, date_str)
                    print(f"Ingested daily metrics for {date_str} successfully.")
                    
                    # Detect daily anomalies
                    print(f"Detecting anomalies for {date_str}...")
                    anomalies = detector.detect_anomalies_for_date(date_str)
                    
                    # Explain anomalies using AI explainer
                    for anomaly in anomalies:
                        anomaly["explanation"] = explainer.get_ai_explanation(anomaly)
                        
                    db.save_anomalies(anomalies)
                    print(f"Generated and saved {len(anomalies)} anomalies for {date_str}.")
                    
            print(f"Sync complete for publisher '{publisher_name}' over {days} days!")
            
        except Exception as e:
            print(f"Error occurred during sync: {e}")
            raise e
        finally:
            browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape and Sync Publisher Daily Data from admin.pubadhub.com")
    parser.add_argument("--publisher", type=str, default="Cartlinks", help="Publisher Name")
    parser.add_argument("--days", type=int, default=7, help="Number of days to sync")
    parser.add_argument("--cdp", type=int, default=9222, help="Chrome CDP Port (default 9222)")
    
    args = parser.parse_args()
    
    # Verify debug port connectivity before running
    cdp_active = False
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1)
    if sock.connect_ex(('127.0.0.1', args.cdp)) == 0:
        cdp_active = True
    sock.close()
    
    port_to_pass = args.cdp if cdp_active else None
    scrape_and_sync(args.publisher, args.days, port_to_pass)
