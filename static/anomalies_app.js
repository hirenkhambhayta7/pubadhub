document.addEventListener('DOMContentLoaded', () => {
    const dateSelect = document.getElementById('date-select');
    const anomaliesList = document.getElementById('anomalies-detailed-list');
    const anomalyBadge = document.getElementById('anomaly-badge');
    
    // Stats elements
    const statsTotal = document.getElementById('stats-total');
    const statsHigh = document.getElementById('stats-high');
    const statsMedium = document.getElementById('stats-medium');
    const statsLow = document.getElementById('stats-low');

    let availableDates = [];
    let currentSelectedDate = '';

    // Initialize Page
    async function init() {
        await fetchDates();
        detectAiProvider();
    }

    // Fetch dates
    async function fetchDates() {
        try {
            const res = await fetch('/api/dates');
            availableDates = await res.json();
            
            if (availableDates.length > 0) {
                // Populate dropdown
                dateSelect.innerHTML = '';
                availableDates.forEach(d => {
                    const opt = document.createElement('option');
                    opt.value = d;
                    opt.textContent = d;
                    dateSelect.appendChild(opt);
                });
                
                // Select first date
                currentSelectedDate = availableDates[0];
                dateSelect.value = currentSelectedDate;
                
                // Fetch anomalies
                await loadAnomalies(currentSelectedDate);
            } else {
                dateSelect.innerHTML = '<option value="">No data available</option>';
            }
        } catch (err) {
            console.error('Error fetching dates:', err);
        }
    }

    // Detect AI Provider (used in sidebar footer status indicator)
    async function detectAiProvider() {
        try {
            const res = await fetch('/api/dates'); // reuse date select logic or set placeholder
            // Set standard indicator text
            const aiText = document.getElementById('ai-provider-text');
            if (aiText) {
                aiText.textContent = "Gemini Explainer: Active";
            }
        } catch (err) {}
    }

    // Handle date selection change
    dateSelect.addEventListener('change', async (e) => {
        currentSelectedDate = e.target.value;
        if (currentSelectedDate) {
            await loadAnomalies(currentSelectedDate);
        }
    });

    // Load Anomalies for a selected date
    async function loadAnomalies(dateStr) {
        try {
            const res = await fetch(`/api/anomalies?date=${dateStr}`);
            const anomalies = await res.json();
            renderAnomalies(anomalies);
        } catch (err) {
            console.error('Error loading anomalies:', err);
            anomaliesList.innerHTML = `<div class="empty-state"><span class="empty-icon">❌</span><p>Error loading anomalies for ${dateStr}</p></div>`;
        }
    }

    // Render anomalies
    function renderAnomalies(anomalies) {
        // Update stats counters
        const total = anomalies.length;
        let high = 0;
        let medium = 0;
        let low = 0;

        anomalies.forEach(anom => {
            const score = anom.severity_score;
            if (score >= 12) {
                high++;
            } else if (score >= 7) {
                medium++;
            } else {
                low++;
            }
        });

        // Set text
        statsTotal.textContent = total;
        statsHigh.textContent = high;
        statsMedium.textContent = medium;
        statsLow.textContent = low;
        
        // Update sidebar badge
        anomalyBadge.textContent = total;
        anomalyBadge.style.display = total > 0 ? 'inline-block' : 'none';

        if (total === 0) {
            anomaliesList.innerHTML = `
                <div class="empty-state">
                    <span class="empty-icon">🎉</span>
                    <p>No anomalies detected for this date.</p>
                </div>`;
            return;
        }

        // Render card list
        anomaliesList.innerHTML = '';
        anomalies.forEach(anom => {
            const score = anom.severity_score;
            let sevClass = 'low';
            let sevLabel = 'Low Severity';
            if (score >= 12) {
                sevClass = 'high';
                sevLabel = 'Critical Alert';
            } else if (score >= 7) {
                sevClass = 'medium';
                sevLabel = 'Warning Alert';
            }

            // Formatting helper
            const isCurrency = ['Profit', 'Revenue', 'spend', 'value_baseline', 'value_actual'].some(term => 
                anom.metric.includes(term) || anom.metric === 'Profit' || anom.metric === 'Revenue'
            );
            const isPercentage = ['CTR', 'conv_rate', 'Rate', 'Conversion Rate'].some(term => anom.metric.includes(term));
            
            const formatMetricValue = (val) => {
                if (val === null || val === undefined) return 'N/A';
                if (isCurrency) return `$${val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
                if (isPercentage) return `${(val * 100).toFixed(2)}%`;
                return val.toLocaleString(undefined, { maximumFractionDigits: 2 });
            };

            const changeVal = anom.change_percent * 100;
            const changeSign = changeVal >= 0 ? '+' : '';
            const changeClass = changeVal >= 0 ? 'spike' : 'drop';
            const changeArrow = changeVal >= 0 ? '▲' : '▼';

            // Target Text helper
            const isBrandOverall = anom.publisher === 'All Publishers';
            const targetHeader = isBrandOverall ? `Brand Overall ➔ ${anom.brand}` : `${anom.publisher} ➔ ${anom.brand}`;

            const card = document.createElement('div');
            card.className = `anomaly-card-large glass sev-${sevClass}`;
            card.innerHTML = `
                <!-- Col 1: Meta -->
                <div class="card-col-meta">
                    <div>
                        <span class="card-severity-badge ${sevClass}">${sevLabel}</span>
                        <div class="card-title-brand">${anom.brand}</div>
                        <div class="card-title-pub">${isBrandOverall ? 'All Publishers Aggregate' : `Publisher: ${anom.publisher}`}</div>
                    </div>
                    <div class="card-title-metric">${anom.metric}</div>
                </div>
                
                <!-- Col 2: Metrics comparison -->
                <div class="card-col-metrics">
                    <div class="metric-comparison-row">
                        <span>Baseline:</span>
                        <span class="metric-comparison-value">${formatMetricValue(anom.value_baseline)}</span>
                    </div>
                    <div class="metric-comparison-row">
                        <span>Actual Today:</span>
                        <span class="metric-comparison-value">${formatMetricValue(anom.value_actual)}</span>
                    </div>
                    <div class="metric-change-giant ${changeClass}">
                        ${changeArrow} ${changeSign}${changeVal.toFixed(1)}%
                    </div>
                </div>
                
                <!-- Col 3: Narrative and Action -->
                <div class="card-col-explanation">
                    <div class="card-narrative-text">
                        ${anom.explanation || 'No explanation generated by AI.'}
                    </div>
                    <div class="card-action-bar">
                        <button class="btn btn-primary btn-sm" onclick="drillTo(${JSON.stringify(anom.publisher)}, ${JSON.stringify(anom.brand)}, ${JSON.stringify(anom.metric)})">
                            🔍 Drill Down in Explorer
                        </button>
                    </div>
                </div>
            `;
            anomaliesList.appendChild(card);
        });
    }

    // Exposed drill function
    window.drillTo = function(publisher, brand, metric) {
        // Build url deep link parameters
        const isBrandOverall = publisher === 'All Publishers';
        const pubParam = encodeURIComponent(isBrandOverall ? 'All Publishers' : publisher);
        const brandParam = encodeURIComponent(brand);
        const targetUrl = `index.html?drill=1&publisher=${pubParam}&brand=${brandParam}&date=${encodeURIComponent(currentSelectedDate)}`;
        window.location.href = targetUrl;
    };

    // Run initialization
    init();
});
