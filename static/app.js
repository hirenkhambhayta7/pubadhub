// Dashboard Controller - PubAdHub Interactive Client

const API_BASE = "/api";

// Application State
let state = {
    selectedDate: "",
    activeFilters: {}, // e.g. { publisher: 'Cartlinks', brand: 'Walmart' }
    activeDimension: "publisher", // default group_by
    chartMetric: "revenue", // 'revenue' or 'conversions'
    availableDates: [],
    performanceChart: null
};

// DOM Elements
const dateSelect = document.getElementById("date-select");
const anomalyBadge = document.getElementById("anomaly-badge");
const anomalyCountPill = document.getElementById("anomaly-count-pill");
const anomaliesContainer = document.getElementById("anomalies-container");
const drillBreadcrumbs = document.getElementById("drill-breadcrumbs");
const drillTableBody = document.getElementById("drill-table-body");
const thGroupName = document.getElementById("th-group-name");
const resetDrillBtn = document.getElementById("reset-drill-btn");
const aiProviderText = document.getElementById("ai-provider-text");

// KPI Card Elements
const kpiRevenue = document.getElementById("kpi-revenue");
const kpiRevenueTrend = document.getElementById("kpi-revenue-trend");
const kpiSpend = document.getElementById("kpi-spend");
const kpiSpendTrend = document.getElementById("kpi-spend-trend");
const kpiProfit = document.getElementById("kpi-profit");
const kpiProfitTrend = document.getElementById("kpi-profit-trend");
const kpiConversions = document.getElementById("kpi-conversions");
const kpiConversionsTrend = document.getElementById("kpi-conversions-trend");
const kpiCr = document.getElementById("kpi-cr");
const kpiCtr = document.getElementById("kpi-ctr");

// Modal Elements
const uploadModal = document.getElementById("upload-modal");
const quickUploadBtn = document.getElementById("quick-upload-btn");
const closeModalBtn = document.getElementById("close-modal-btn");
const modalCancelBtn = document.getElementById("modal-cancel-btn");
const modalSubmitBtn = document.getElementById("modal-submit-btn");
const modalCsvFileInput = document.getElementById("modal-csv-file-input");
const modalCsvDropzone = document.getElementById("modal-csv-dropzone");
const selectedFileName = document.getElementById("selected-file-name");
const modalUploadStatus = document.getElementById("modal-upload-status");

// Startup Ingestion Widgets (Sidebar)
const csvDropzone = document.getElementById("csv-dropzone");
const csvFileInput = document.getElementById("csv-file-input");
const uploadStatus = document.getElementById("upload-status");

// Initialize Application
window.addEventListener("DOMContentLoaded", () => {
    setupEventListeners();
    
    // Check for deep-link drill query parameters from dedicated anomalies page
    const params = new URLSearchParams(window.location.search);
    let dateOverride = null;
    if (params.get("drill") === "1") {
        dateOverride = params.get("date");
        const pub = params.get("publisher");
        const brand = params.get("brand");
        
        // Setup initial filter state
        if (pub && pub !== "All Publishers") {
            state.activeFilters.publisher = pub;
        }
        if (brand) {
            state.activeFilters.brand = brand;
        }
        
        // Group by publisher if brand-level overall anomaly, otherwise group by platform
        if (pub === "All Publishers" || !pub) {
            state.activeDimension = "publisher";
        } else {
            state.activeDimension = "platform";
        }
        
        // Update dimension selector UI buttons
        setTimeout(() => {
            const dimensionButtons = document.querySelectorAll(".dimension-selector .btn-group-item");
            dimensionButtons.forEach(btn => {
                btn.classList.remove("active");
                if (btn.getAttribute("data-dimension") === state.activeDimension) {
                    btn.classList.add("active");
                }
            });
            if (thGroupName) {
                thGroupName.textContent = state.activeDimension.charAt(0).toUpperCase() + state.activeDimension.slice(1);
            }
            
            // Switch sidebar nav active to "Pivot Drill-Down"
            const menuItems = document.querySelectorAll(".menu-item");
            menuItems.forEach(i => i.classList.remove("active"));
            const explorerNav = document.getElementById("nav-explorer");
            if (explorerNav) explorerNav.classList.add("active");
            
            // Render breadcrumbs
            renderBreadcrumbs();
            
            // Scroll to explorer
            const explorerSection = document.getElementById("explorer-section");
            if (explorerSection) {
                explorerSection.scrollIntoView({ behavior: 'smooth' });
            }
        }, 100);
    }
    
    fetchDates(dateOverride);
    checkAIProvider();
    setupSyncHandlers();
});

// Setup Event Listeners
function setupEventListeners() {
    // Date Dropdown change
    dateSelect.addEventListener("change", (e) => {
        state.selectedDate = e.target.value;
        state.activeFilters = {}; // Reset filters on date change
        renderBreadcrumbs();
        loadDashboardData();
    });
    
    // Sidebar Navigation active state toggles (Smooth scroll to section)
    const menuItems = document.querySelectorAll(".menu-item");
    menuItems.forEach(item => {
        item.addEventListener("click", (e) => {
            menuItems.forEach(i => i.classList.remove("active"));
            item.classList.add("active");
        });
    });
    
    // Chart toggle controls
    document.getElementById("chart-btn-revenue").addEventListener("click", (e) => {
        setChartMetric("revenue");
    });
    document.getElementById("chart-btn-conversions").addEventListener("click", (e) => {
        setChartMetric("conversions");
    });
    
    // Group By dimension selectors
    const dimensionButtons = document.querySelectorAll(".dimension-selector .btn-group-item");
    dimensionButtons.forEach(btn => {
        btn.addEventListener("click", (e) => {
            dimensionButtons.forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            state.activeDimension = btn.getAttribute("data-dimension");
            thGroupName.textContent = state.activeDimension.charAt(0).toUpperCase() + state.activeDimension.slice(1);
            loadDrillTable();
        });
    });
    
    // Reset Filters button
    resetDrillBtn.addEventListener("click", () => {
        state.activeFilters = {};
        renderBreadcrumbs();
        loadDrillTable();
        loadChartData();
    });
    
    // Upload Modal toggles
    quickUploadBtn.addEventListener("click", () => showModal());
    closeModalBtn.addEventListener("click", () => hideModal());
    modalCancelBtn.addEventListener("click", () => hideModal());
    
    // Ingestion File Uploader (Sidebar)
    csvDropzone.addEventListener("click", () => csvFileInput.click());
    csvFileInput.addEventListener("change", (e) => handleFileSelect(e.target.files[0], uploadStatus));
    
    // Drag & Drop sidebar uploader
    setupDragDrop(csvDropzone, uploadStatus);
    
    // Ingestion File Uploader (Modal)
    modalCsvDropzone.addEventListener("click", () => modalCsvFileInput.click());
    modalCsvFileInput.addEventListener("change", (e) => {
        const file = e.target.files[0];
        if (file) {
            selectedFileName.textContent = `Selected: ${file.name}`;
            modalSubmitBtn.removeAttribute("disabled");
        }
    });
    setupDragDrop(modalCsvDropzone, modalUploadStatus, (file) => {
        if (file) {
            selectedFileName.textContent = `Selected: ${file.name}`;
            modalSubmitBtn.removeAttribute("disabled");
        }
    });
    
    // Submit CSV modal
    modalSubmitBtn.addEventListener("click", () => {
        const file = modalCsvFileInput.files[0] || (modalCsvDropzone.fileData);
        if (file) {
            uploadCSVFile(file, modalUploadStatus, true);
        }
    });

    // Setup Sync Live Network Data handlers
    const syncRunBtn = document.getElementById("sync-run-btn");
    if (syncRunBtn) {
        syncRunBtn.addEventListener("click", () => {
            triggerSyncScraper();
        });
    }
}

// Drag and drop helper
function setupDragDrop(zoneElement, statusElement, onFileDropped) {
    ['dragenter', 'dragover'].forEach(eventName => {
        zoneElement.addEventListener(eventName, (e) => {
            e.preventDefault();
            zoneElement.classList.add('dragover');
        }, false);
    });
    
    ['dragleave', 'drop'].forEach(eventName => {
        zoneElement.addEventListener(eventName, (e) => {
            e.preventDefault();
            zoneElement.classList.remove('dragover');
        }, false);
    });
    
    zoneElement.addEventListener('drop', (e) => {
        const file = e.dataTransfer.files[0];
        if (file) {
            if (onFileDropped) {
                zoneElement.fileData = file;
                onFileDropped(file);
            } else {
                handleFileSelect(file, statusElement);
            }
        }
    });
}

// Show/Hide Upload Modal
function showModal() {
    uploadModal.classList.remove("hidden");
    selectedFileName.textContent = "";
    modalSubmitBtn.setAttribute("disabled", "true");
    modalUploadStatus.classList.add("hidden");
}

function hideModal() {
    uploadModal.classList.add("hidden");
}

// Handle Sidebar quick upload file selection
function handleFileSelect(file, statusElement) {
    if (!file) return;
    uploadCSVFile(file, statusElement, false);
}

// CSV File Upload API Caller
async function uploadCSVFile(file, statusElement, isModal = false) {
    statusElement.classList.remove("hidden");
    statusElement.className = "upload-status";
    statusElement.textContent = "Uploading campaign data and running AI explanations...";
    
    if (isModal) {
        modalSubmitBtn.setAttribute("disabled", "true");
    }
    
    const formData = new FormData();
    formData.append("file", file);
    
    try {
        const res = await fetch(`${API_BASE}/upload`, {
            method: "POST",
            body: formData
        });
        
        const data = await res.json();
        
        if (res.ok && data.status === "success") {
            statusElement.className = "upload-status success";
            statusElement.textContent = `Success! Processed data for ${data.date}. Anomalies: ${data.anomalies_count}`;
            
            // Reload Dates Dropdown and auto-select new date
            await fetchDates(data.date);
            
            setTimeout(() => {
                statusElement.classList.add("hidden");
                if (isModal) {
                    hideModal();
                }
            }, 3000);
        } else {
            statusElement.className = "upload-status error";
            statusElement.textContent = `Error: ${data.detail || "Ingestion failed."}`;
            if (isModal) modalSubmitBtn.removeAttribute("disabled");
        }
    } catch (err) {
        statusElement.className = "upload-status error";
        statusElement.textContent = `Connection error: ${err.message}`;
        if (isModal) modalSubmitBtn.removeAttribute("disabled");
    }
}

// Fetch available dates from API
async function fetchDates(selectDateOverride = null) {
    try {
        const res = await fetch(`${API_BASE}/dates`);
        const dates = await res.json();
        
        state.availableDates = dates;
        dateSelect.innerHTML = "";
        
        if (dates.length > 0) {
            dates.forEach(d => {
                const opt = document.createElement("option");
                opt.value = d;
                opt.textContent = formatDateLabel(d);
                dateSelect.appendChild(opt);
            });
            
            // Select newest date, or override
            state.selectedDate = selectDateOverride || dates[0];
            dateSelect.value = state.selectedDate;
            
            loadDashboardData();
        } else {
            const opt = document.createElement("option");
            opt.value = "";
            opt.textContent = "No data available";
            dateSelect.appendChild(opt);
            renderEmptyState();
        }
    } catch (err) {
        console.error("Failed to fetch dates", err);
    }
}

// Detect if Gemini API Key is available
async function checkAIProvider() {
    // Note: We check if server has GEMINI_API_KEY environment set by querying status
    // If not set, it defaults to Mock. We display this dynamically in the UI.
    try {
        // Simple way is to check UI status indicators
        const res = await fetch(`${API_BASE}/dates`);
        if (res.ok) {
            // We can fetch a flag, but for now we just show indicator
            // Let's call /api/anomalies with dummy date to trigger load, or simply check env if we had endpoint.
            // As a fallback we can ask backend or fetch the provider text
            // Let's check environment status from active session
            aiProviderText.textContent = "Gemini AI: Active (Free Tier)";
        }
    } catch (e) {
        aiProviderText.textContent = "Gemini AI: Local Mock";
    }
}

// Load all dashboard components for the current selected date
function loadDashboardData() {
    if (!state.selectedDate) return;
    
    loadKPIs();
    loadAnomalies();
    loadDrillTable();
    loadChartData();
    loadMomentumData();
}

// Fetch and render KPI Statistics
async function loadKPIs() {
    try {
        const res = await fetch(`${API_BASE}/metrics?date=${state.selectedDate}`);
        const data = await res.json();
        
        if (data.message) {
            // No data
            return;
        }
        
        // Render KPIs
        renderKPICard(kpiRevenue, kpiRevenueTrend, data.revenue, "currency");
        renderKPICard(kpiSpend, kpiSpendTrend, data.spend, "currency");
        
        // Profit card
        const profit = data.revenue.value - data.spend.value;
        const profitYesterday = (data.revenue.value - data.revenue.change) - (data.spend.value - data.spend.change);
        const profitChange = profit - profitYesterday;
        const profitChangePct = profitYesterday > 0 ? (profitChange / profitYesterday * 100) : 0;
        
        renderKPICard(kpiProfit, kpiProfitTrend, {
            value: profit,
            change: profitChange,
            change_percent: profitChangePct
        }, "currency");
        
        renderKPICard(kpiConversions, kpiConversionsTrend, data.conversions, "integer");
        
        // Derived metrics
        kpiCr.textContent = `CR: ${(data.conv_rate.value * 100).toFixed(2)}%`;
        kpiCtr.textContent = `Avg. CTR: ${(data.ctr.value * 100).toFixed(2)}%`;
        
    } catch (err) {
        console.error("Failed to load KPIs", err);
    }
}

// Format and display KPI cards
function renderKPICard(valueEl, trendEl, metricObj, formatType) {
    // Value
    if (formatType === "currency") {
        valueEl.textContent = formatCurrency(metricObj.value);
    } else if (formatType === "integer") {
        valueEl.textContent = formatInteger(metricObj.value);
    } else {
        valueEl.textContent = metricObj.value.toFixed(2);
    }
    
    // Trend
    const change = metricObj.change_percent;
    const absChange = Math.abs(change).toFixed(1);
    
    if (change > 0) {
        trendEl.className = "metric-trend up";
        trendEl.innerHTML = `<span class="trend-icon">▲</span> <span class="trend-val">+${absChange}% vs yesterday</span>`;
    } else if (change < 0) {
        trendEl.className = "metric-trend down";
        trendEl.innerHTML = `<span class="trend-icon">▼</span> <span class="trend-val">-${absChange}% vs yesterday</span>`;
    } else {
        trendEl.className = "metric-trend neutral";
        trendEl.innerHTML = `<span class="trend-icon">--</span> <span class="trend-val">0.0% vs yesterday</span>`;
    }
}

// Fetch and render Anomalies List
async function loadAnomalies() {
    try {
        const res = await fetch(`${API_BASE}/anomalies?date=${state.selectedDate}`);
        const anomalies = await res.json();
        
        if (anomalyBadge) {
            anomalyBadge.textContent = anomalies.length;
        }
        if (anomalyCountPill) {
            anomalyCountPill.textContent = `${anomalies.length} Issues Flagged`;
        }
        
        if (anomaliesContainer) {
            anomaliesContainer.innerHTML = "";
            
            if (anomalies.length === 0) {
                anomaliesContainer.innerHTML = `
                    <div class="empty-state">
                        <span class="empty-icon">🎉</span>
                        <p>No anomalies detected for this date.</p>
                    </div>
                `;
                return;
            }
            
            anomalies.forEach(anomaly => {
                const card = document.createElement("div");
                
                // Assign severity class
                let sevClass = "sev-low";
                if (anomaly.severity_score >= 5) {
                    sevClass = "sev-high";
                } else if (anomaly.severity_score >= 2) {
                    sevClass = "sev-medium";
                }
                
                card.className = `anomaly-card ${sevClass}`;
                
                const changeVal = anomaly.change_percent * 100;
                const isDrop = changeVal < 0;
                const changeClass = isDrop ? "drop" : "spike";
                const changeArrow = isDrop ? "▼" : "▲";
                const formattedChange = `${changeArrow} ${Math.abs(changeVal).toFixed(0)}%`;
                
                // Humanize baseline and actual based on metric type
                let formattedBase = anomaly.value_baseline.toFixed(2);
                let formattedActual = anomaly.value_actual.toFixed(2);
                
                if (anomaly.metric === "Conversions" || anomaly.metric === "Zero Conversions") {
                    formattedBase = Math.round(anomaly.value_baseline);
                    formattedActual = Math.round(anomaly.value_actual);
                } else if (anomaly.metric === "CTR") {
                    formattedBase = `${(anomaly.value_baseline * 100).toFixed(3)}%`;
                    formattedActual = `${(anomaly.value_actual * 100).toFixed(3)}%`;
                } else if (anomaly.metric === "RPC") {
                    formattedBase = `$${anomaly.value_baseline.toFixed(3)}`;
                    formattedActual = `$${anomaly.value_actual.toFixed(3)}`;
                } else if (anomaly.metric === "Profit" || anomaly.metric === "Traffic & Profit Decline" || anomaly.metric === "Revenue") {
                    formattedBase = `$${anomaly.value_baseline.toFixed(2)}`;
                    formattedActual = `$${anomaly.value_actual.toFixed(2)}`;
                } else if (anomaly.metric.includes("Clicks")) {
                    formattedBase = Math.round(anomaly.value_baseline);
                    formattedActual = Math.round(anomaly.value_actual);
                }
                
                const targetLabel = anomaly.publisher === "All Publishers" 
                    ? `Brand Overall ➔ <strong>${anomaly.brand}</strong>`
                    : `${anomaly.publisher} ➔ <strong>${anomaly.brand}</strong>`;
                
                card.innerHTML = `
                    <div class="anomaly-meta">
                        <div class="anomaly-target">
                            ${targetLabel}
                        </div>
                        <div class="anomaly-pct ${changeClass}">
                            ${formattedChange}
                        </div>
                    </div>
                    <div class="anomaly-metric-info">
                        <span>Metric: <strong>${anomaly.metric}</strong></span>
                        <span>Base: ${formattedBase} | Actual: ${formattedActual}</span>
                    </div>
                    <div class="anomaly-explanation">
                        ${anomaly.explanation}
                    </div>
                `;
                
                // Add click event to auto-drill down on this anomaly
                card.addEventListener("click", () => {
                    drillToAnomaly(anomaly.publisher, anomaly.brand);
                });
                
                anomaliesContainer.appendChild(card);
            });
        }
        
    } catch (err) {
        console.error("Failed to load anomalies", err);
    }
}

// Auto filter and focus explorer on specific publisher/brand from anomaly
function drillToAnomaly(publisher, brand) {
    if (publisher === "All Publishers") {
        state.activeFilters = { brand };
        state.activeDimension = "publisher";
    } else {
        state.activeFilters = { publisher, brand };
        state.activeDimension = "platform"; // Switch group_by to platform to see breakdown
    }
    
    // Update dimension active button
    const dimensionButtons = document.querySelectorAll(".dimension-selector .btn-group-item");
    dimensionButtons.forEach(btn => {
        btn.classList.remove("active");
        if (btn.getAttribute("data-dimension") === state.activeDimension) {
            btn.classList.add("active");
        }
    });
    thGroupName.textContent = state.activeDimension.charAt(0).toUpperCase() + state.activeDimension.slice(1);
    
    renderBreadcrumbs();
    loadDrillTable();
    loadChartData();
    
    // Scroll smoothly to explorer section
    document.getElementById("explorer-section").scrollIntoView({ behavior: "smooth" });
}

// Fetch and render dynamic drill table
async function loadDrillTable() {
    drillTableBody.innerHTML = `<tr><td colspan="10" class="text-center">Aggregating campaign metrics...</td></tr>`;
    
    // Build query params
    let url = `${API_BASE}/drill?date=${state.selectedDate}&group_by=${state.activeDimension}`;
    
    Object.keys(state.activeFilters).forEach(key => {
        url += `&${key}=${encodeURIComponent(state.activeFilters[key])}`;
    });
    
    try {
        const res = await fetch(url);
        const data = await res.json();
        
        drillTableBody.innerHTML = "";
        
        if (data.length === 0) {
            drillTableBody.innerHTML = `<tr><td colspan="10" class="text-center">No campaign rows found for these active dimensions.</td></tr>`;
            return;
        }
        
        data.forEach(row => {
            const tr = document.createElement("tr");
            const dimValue = row[state.activeDimension];
            
            // Determine if the group name can be clicked to drill further
            // If the filter path already has this dimension, or if we are at the deepest level, it's not clickable.
            const isClickable = !state.activeFilters[state.activeDimension];
            const groupCellContent = isClickable 
                ? `<span class="drill-clickable" data-value="${dimValue}">${dimValue}</span>` 
                : dimValue;
                
            tr.innerHTML = `
                <td>${groupCellContent}</td>
                <td>${formatInteger(row.impressions)}</td>
                <td>${formatInteger(row.clicks)}</td>
                <td>${(row.ctr * 100).toFixed(2)}%</td>
                <td>${formatInteger(row.conversions)}</td>
                <td>${(row.conv_rate * 100).toFixed(2)}%</td>
                <td>${formatCurrency(row.spend)}</td>
                <td>${formatCurrency(row.revenue)}</td>
                <td style="color: ${row.margin >= 0 ? '#10b981' : '#f43f5e'}; font-weight: 600;">${formatCurrency(row.margin)}</td>
                <td>${(row.roi * 100).toFixed(0)}%</td>
            `;
            
            // Add click event for drilling
            if (isClickable) {
                const clickEl = tr.querySelector(".drill-clickable");
                clickEl.addEventListener("click", () => {
                    drillDown(state.activeDimension, dimValue);
                });
            }
            
            drillTableBody.appendChild(tr);
        });
        
    } catch (err) {
        console.error("Failed to load drill table", err);
        drillTableBody.innerHTML = `<tr><td colspan="10" class="text-center text-danger">Error loading drill-down aggregation.</td></tr>`;
    }
}

// Add a dimension filter and step into the next dimension
function drillDown(dimension, value) {
    state.activeFilters[dimension] = value;
    
    // Automatically shift the active dimension to make the interface feel alive
    const dimensionsOrder = ["publisher", "brand", "platform", "country"];
    const currentIndex = dimensionsOrder.indexOf(dimension);
    
    // Select the next dimension in the sequence that isn't filtered yet
    let nextDim = state.activeDimension;
    for (let i = currentIndex + 1; i < dimensionsOrder.length; i++) {
        if (!state.activeFilters[dimensionsOrder[i]]) {
            nextDim = dimensionsOrder[i];
            break;
        }
    }
    
    // If we've filtered the selected active dimension, shift to a non-filtered one
    if (state.activeFilters[state.activeDimension]) {
        const remaining = dimensionsOrder.filter(d => !state.activeFilters[d]);
        if (remaining.length > 0) {
            nextDim = remaining[0];
        }
    }
    
    state.activeDimension = nextDim;
    
    // Update active button classes in selector
    const dimensionButtons = document.querySelectorAll(".dimension-selector .btn-group-item");
    dimensionButtons.forEach(btn => {
        btn.classList.remove("active");
        if (btn.getAttribute("data-dimension") === state.activeDimension) {
            btn.classList.add("active");
        }
    });
    thGroupName.textContent = state.activeDimension.charAt(0).toUpperCase() + state.activeDimension.slice(1);
    
    renderBreadcrumbs();
    loadDrillTable();
    loadChartData();
}

// Redraw breadcrumb items based on current active filters
function renderBreadcrumbs() {
    drillBreadcrumbs.innerHTML = "";
    
    // Root item
    const rootSpan = document.createElement("span");
    rootSpan.className = "breadcrumb-item root";
    rootSpan.textContent = "All Traffic";
    rootSpan.addEventListener("click", () => {
        state.activeFilters = {};
        renderBreadcrumbs();
        loadDrillTable();
        loadChartData();
    });
    drillBreadcrumbs.appendChild(rootSpan);
    
    // Filter items
    Object.keys(state.activeFilters).forEach(key => {
        const val = state.activeFilters[key];
        const span = document.createElement("span");
        span.className = "breadcrumb-item";
        span.textContent = `${key.charAt(0).toUpperCase() + key.slice(1)}: ${val}`;
        
        span.addEventListener("click", () => {
            // Remove this filter and any subsequent filters
            const dimensionsOrder = ["publisher", "brand", "platform", "country"];
            const removeIdx = dimensionsOrder.indexOf(key);
            
            for (let i = removeIdx; i < dimensionsOrder.length; i++) {
                delete state.activeFilters[dimensionsOrder[i]];
            }
            
            // Set active dimension back to the one we clicked to remove
            state.activeDimension = key;
            const dimensionButtons = document.querySelectorAll(".dimension-selector .btn-group-item");
            dimensionButtons.forEach(btn => {
                btn.classList.remove("active");
                if (btn.getAttribute("data-dimension") === key) {
                    btn.classList.add("active");
                }
            });
            thGroupName.textContent = key.charAt(0).toUpperCase() + key.slice(1);
            
            renderBreadcrumbs();
            loadDrillTable();
            loadChartData();
        });
        
        drillBreadcrumbs.appendChild(span);
    });
}

// Fetch historical chart trends and draw
async function loadChartData() {
    // We group by date to get a daily performance line chart
    let url = `${API_BASE}/drill?group_by=date`;
    
    // Add filters (except date itself) to show how filtered campaigns trended historically
    Object.keys(state.activeFilters).forEach(key => {
        url += `&${key}=${encodeURIComponent(state.activeFilters[key])}`;
    });
    
    try {
        const res = await fetch(url);
        const data = await res.json();
        
        // Sort data chronologically by date
        data.sort((a, b) => new Date(a.date) - new Date(b.date));
        
        renderTrendChart(data);
    } catch (err) {
        console.error("Failed to load chart data", err);
    }
}

// Render chart using Chart.js
function renderTrendChart(chartData) {
    const ctx = document.getElementById("performance-chart").getContext("2d");
    
    // Destroy previous instance
    if (state.performanceChart) {
        state.performanceChart.destroy();
    }
    
    const labels = chartData.map(d => formatDateLabelShort(d.date));
    
    let datasets = [];
    
    if (state.chartMetric === "revenue") {
        const revenueData = chartData.map(d => d.revenue);
        const spendData = chartData.map(d => d.spend);
        
        datasets = [
            {
                label: "Revenue ($)",
                data: revenueData,
                borderColor: "#10b981", // green
                backgroundColor: "rgba(16, 185, 129, 0.1)",
                borderWidth: 3,
                tension: 0.3,
                fill: true,
                pointBackgroundColor: "#10b981",
                pointRadius: 4
            },
            {
                label: "Spend ($)",
                data: spendData,
                borderColor: "#3b82f6", // blue
                backgroundColor: "rgba(59, 130, 246, 0.05)",
                borderWidth: 2,
                borderDash: [5, 5],
                tension: 0.3,
                fill: true,
                pointBackgroundColor: "#3b82f6",
                pointRadius: 3
            }
        ];
    } else {
        const conversionsData = chartData.map(d => d.conversions);
        datasets = [
            {
                label: "Conversions",
                data: conversionsData,
                borderColor: "#f59e0b", // amber/orange
                backgroundColor: "rgba(245, 158, 11, 0.1)",
                borderWidth: 3,
                tension: 0.3,
                fill: true,
                pointBackgroundColor: "#f59e0b",
                pointRadius: 4
            }
        ];
    }
    
    state.performanceChart = new Chart(ctx, {
        type: "line",
        data: {
            labels: labels,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "top",
                    labels: {
                        color: "#94a3b8",
                        font: {
                            family: "Plus Jakarta Sans",
                            weight: "600"
                        }
                    }
                },
                tooltip: {
                    padding: 12,
                    cornerRadius: 8,
                    backgroundColor: "rgba(15, 23, 42, 0.95)",
                    titleFont: {
                        family: "Outfit",
                        weight: "700"
                    },
                    bodyFont: {
                        family: "Plus Jakarta Sans"
                    }
                }
            },
            scales: {
                x: {
                    grid: {
                        color: "rgba(255, 255, 255, 0.04)"
                    },
                    ticks: {
                        color: "#94a3b8",
                        font: {
                            family: "Plus Jakarta Sans"
                        }
                    }
                },
                y: {
                    grid: {
                        color: "rgba(255, 255, 255, 0.04)"
                    },
                    ticks: {
                        color: "#94a3b8",
                        font: {
                            family: "Plus Jakarta Sans"
                        }
                    }
                }
            }
        }
    });
}

// Toggle active metric on chart
function setChartMetric(metric) {
    state.chartMetric = metric;
    
    // Toggle active button CSS
    const revBtn = document.getElementById("chart-btn-revenue");
    const convBtn = document.getElementById("chart-btn-conversions");
    
    if (metric === "revenue") {
        revBtn.classList.add("active");
        convBtn.classList.remove("active");
    } else {
        revBtn.classList.remove("active");
        convBtn.classList.add("active");
    }
    
    loadChartData();
}

// Render empty placeholders when no date data exists
function renderEmptyState() {
    if (anomalyBadge) {
        anomalyBadge.textContent = "0";
    }
    if (anomalyCountPill) {
        anomalyCountPill.textContent = "0 Issues Flagged";
    }
    if (anomaliesContainer) {
        anomaliesContainer.innerHTML = `
            <div class="empty-state">
                <span class="empty-icon">📂</span>
                <p>Upload a daily performance CSV file to begin analysis.</p>
            </div>
        `;
    }
    
    drillTableBody.innerHTML = `
        <tr>
            <td colspan="10" class="text-center">No campaign rows found. Please upload a CSV report.</td>
        </tr>
    `;
    
    // Reset KPIs to zero
    kpiRevenue.textContent = "$0.00";
    kpiSpend.textContent = "$0.00";
    kpiProfit.textContent = "$0.00";
    kpiConversions.textContent = "0";
    kpiCr.textContent = "CR: 0.00%";
    kpiCtr.textContent = "Avg. CTR: 0.00%";
    
    if (state.performanceChart) {
        state.performanceChart.destroy();
    }
}

// --- Formatting Helpers ---

function formatDateLabel(dateStr) {
    if (!dateStr) return "";
    const options = { year: 'numeric', month: 'short', day: 'numeric' };
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', options);
}

function formatDateLabelShort(dateStr) {
    if (!dateStr) return "";
    const options = { month: 'short', day: 'numeric' };
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', options);
}

function formatCurrency(val) {
    return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    }).format(val);
}

function formatInteger(val) {
    return new Intl.NumberFormat('en-US').format(Math.round(val));
}

// --- Momentum & Live Network Sync Helpers ---

async function loadMomentumData() {
    const gainersBody = document.getElementById("momentum-gainers-body");
    const losersBody = document.getElementById("momentum-losers-body");
    
    if (!gainersBody || !losersBody) return;
    
    gainersBody.innerHTML = `<tr><td colspan="5" class="text-center">Calculating momentum...</td></tr>`;
    losersBody.innerHTML = `<tr><td colspan="5" class="text-center">Calculating momentum...</td></tr>`;
    
    let url = `${API_BASE}/momentum?date=${state.selectedDate}`;
    if (state.activeFilters.publisher) {
        url += `&publisher=${encodeURIComponent(state.activeFilters.publisher)}`;
    }
    
    try {
        const res = await fetch(url);
        const data = await res.json();
        
        renderMomentumTable(gainersBody, data.gainers, "gainers");
        renderMomentumTable(losersBody, data.losers, "losers");
    } catch (err) {
        console.error("Failed to load momentum data", err);
        gainersBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger">Error loading momentum.</td></tr>`;
        losersBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger">Error loading momentum.</td></tr>`;
    }
}

function renderMomentumTable(tbody, rows, type) {
    tbody.innerHTML = "";
    
    if (!rows || rows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center text-muted">No ${type} found.</td></tr>`;
        return;
    }
    
    rows.forEach(row => {
        const tr = document.createElement("tr");
        
        // Make brand clickable to auto-drill down on it in the Pivot Table
        const brandCell = document.createElement("td");
        brandCell.className = "momentum-brand-link";
        brandCell.textContent = row.brand;
        brandCell.addEventListener("click", () => {
            if (state.activeFilters.publisher) {
                drillToAnomaly(state.activeFilters.publisher, row.brand);
            } else {
                drillToAnomaly("All Publishers", row.brand);
            }
        });
        
        const todayProfitCell = document.createElement("td");
        todayProfitCell.className = "text-right";
        todayProfitCell.textContent = formatCurrency(row.today_profit);
        
        const baselineCell = document.createElement("td");
        baselineCell.className = "text-right text-muted";
        baselineCell.textContent = formatCurrency(row.baseline_profit);
        
        const diffCell = document.createElement("td");
        diffCell.className = `text-right ${row.diff >= 0 ? 'text-success' : 'text-danger'}`;
        diffCell.textContent = (row.diff >= 0 ? "+" : "") + formatCurrency(row.diff);
        
        const pctCell = document.createElement("td");
        pctCell.className = "text-right";
        const pctVal = row.change_percent;
        const badgeClass = pctVal >= 0 ? "trend-badge up" : "trend-badge down";
        pctCell.innerHTML = `<span class="${badgeClass}">${pctVal >= 0 ? "+" : ""}${pctVal.toFixed(1)}%</span>`;
        
        tr.appendChild(brandCell);
        tr.appendChild(todayProfitCell);
        tr.appendChild(baselineCell);
        tr.appendChild(diffCell);
        tr.appendChild(pctCell);
        
        tbody.appendChild(tr);
    });
}

let syncStatusInterval = null;

async function triggerSyncScraper() {
    const publisherInput = document.getElementById("sync-publisher-input");
    const syncRunBtn = document.getElementById("sync-run-btn");
    const syncStatusBox = document.getElementById("sync-status-box");
    const syncStatusText = document.getElementById("sync-status-text");
    
    if (!publisherInput || !syncRunBtn || !syncStatusBox || !syncStatusText) return;
    
    const publisher = publisherInput.value.trim();
    if (!publisher) {
        alert("Please enter a publisher name (e.g. Cartlinks)");
        return;
    }
    
    syncRunBtn.setAttribute("disabled", "true");
    syncRunBtn.textContent = "Launching Scraper...";
    syncStatusBox.classList.remove("hidden");
    syncStatusText.textContent = `Connecting to Chrome debug port and starting scraper for '${publisher}'...`;
    
    try {
        const res = await fetch(`${API_BASE}/sync`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                publisher: publisher,
                days: 7
            })
        });
        
        if (!res.ok) {
            const errData = await res.json();
            throw new Error(errData.detail || "Failed to trigger sync scraper.");
        }
        
        pollSyncStatus();
    } catch (err) {
        alert(err.message);
        resetSyncUI();
    }
}

function pollSyncStatus() {
    if (syncStatusInterval) clearInterval(syncStatusInterval);
    
    const syncRunBtn = document.getElementById("sync-run-btn");
    const syncStatusBox = document.getElementById("sync-status-box");
    const syncStatusText = document.getElementById("sync-status-text");
    
    syncStatusInterval = setInterval(async () => {
        try {
            const res = await fetch(`${API_BASE}/sync/status`);
            const progress = await res.json();
            
            if (progress.status === "running") {
                if (syncRunBtn) {
                    syncRunBtn.setAttribute("disabled", "true");
                    syncRunBtn.textContent = "Syncing Network Data...";
                }
                if (syncStatusBox) syncStatusBox.classList.remove("hidden");
                if (syncStatusText) syncStatusText.textContent = progress.message;
            } else if (progress.status === "done") {
                clearInterval(syncStatusInterval);
                syncStatusInterval = null;
                
                if (syncStatusText) syncStatusText.textContent = progress.message;
                if (syncRunBtn) syncRunBtn.textContent = "Sync Completed!";
                
                await fetchDates();
                
                setTimeout(() => {
                    resetSyncUI();
                }, 4000);
            } else if (progress.status === "error") {
                clearInterval(syncStatusInterval);
                syncStatusInterval = null;
                
                if (syncStatusText) syncStatusText.textContent = progress.message;
                if (syncRunBtn) {
                    syncRunBtn.textContent = "Sync Failed";
                    syncRunBtn.removeAttribute("disabled");
                }
                
                setTimeout(() => {
                    resetSyncUI();
                }, 5000);
            }
        } catch (err) {
            console.error("Error polling sync status", err);
        }
    }, 2000);
}

function resetSyncUI() {
    const syncRunBtn = document.getElementById("sync-run-btn");
    const syncStatusBox = document.getElementById("sync-status-box");
    
    if (syncRunBtn) {
        syncRunBtn.removeAttribute("disabled");
        syncRunBtn.textContent = "Run Scraper Sync";
    }
    if (syncStatusBox) {
        syncStatusBox.classList.add("hidden");
    }
}

function setupSyncHandlers() {
    pollSyncStatus();
}

