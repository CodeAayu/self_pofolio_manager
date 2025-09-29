class PortfolioDashboard {
    constructor() {
        this.performanceChart = null;
        this.distributionChart = null;
        this.alertModal = new bootstrap.Modal(document.getElementById('alertModal'));
        this.stockAnalysisModal = new bootstrap.Modal(document.getElementById('stockAnalysisModal'));
        this.successToast = new bootstrap.Toast(document.getElementById('successToast'));
        this.errorToast = new bootstrap.Toast(document.getElementById('errorToast'));

        // Table sorting state
        this.sortColumn = null;
        this.sortDirection = 'asc';
        this.holdingsData = [];

        // Live analysis stream
        this.analysisEventSource = null;
        this.analysisBuffers = { gemini: '', codex: '' };

        this.init();
    }

    init() {
        this.setupEventListeners();
        this.initCharts();
        this.loadDashboardData();

        // Refresh data every minute
        setInterval(() => this.loadDashboardData(), 60000);

        // Refresh market indices every 5 minutes
        setInterval(() => this.loadMarketIndices(), 5 * 60 * 1000);

        // Clear any stale auth signal
        try { localStorage.removeItem('zerodhaAuthed'); } catch (e) {}

        // Listen for cross-tab auth success
        window.addEventListener('storage', (e) => {
            if (e.key === 'zerodhaAuthed' && e.newValue === '1') {
                this.loadSystemStatus();
            }
        });

        // Also listen for postMessage in case login used window.open
        window.addEventListener('message', (event) => {
            if (event && event.data && event.data.type === 'ZERODHA_AUTH_SUCCESS') {
                this.loadSystemStatus();
            }
        });
    }

    setupEventListeners() {
        document.getElementById('manual-poll').addEventListener('click', () => this.manualPoll());
        document.getElementById('create-alert').addEventListener('click', () => this.createAlert());
        const checkNowBtn = document.getElementById('check-alerts-now');
        if (checkNowBtn) {
            checkNowBtn.addEventListener('click', async () => {
                try {
                    checkNowBtn.disabled = true;
                    checkNowBtn.innerText = 'Checking...';
                    const res = await fetch('/api/alerts/price-alerts/check-now', { method: 'POST' });
                    if (res.ok) {
                        const data = await res.json();
                        this.loadActiveAlerts();
                        this.loadTriggeredAlerts();
                        this.showSuccess(`Checked alerts. Triggered: ${data.triggered_in_run || 0}`);
                    } else {
                        const err = await res.json().catch(() => ({}));
                        throw new Error(err.detail || 'Failed to check alerts');
                    }
                } catch (e) {
                    this.showError(e.message || 'Failed to check alerts');
                } finally {
                    setTimeout(() => { checkNowBtn.disabled = false; checkNowBtn.innerText = 'Check Now'; }, 800);
                }
            });
        }
        const reauthBtn = document.getElementById('reauth-btn');
        if (reauthBtn) {
            reauthBtn.addEventListener('click', async () => {
                try {
                    reauthBtn.disabled = true;
                    reauthBtn.innerText = 'Opening...';
                    const res = await fetch('/api/auth/login-url');
                    const data = await res.json();
                    if (data.login_url) {
                        // Prefer same-tab navigation to avoid popup blockers
                        window.location.assign(data.login_url);
                    } else {
                        this.showError('Unable to get login URL');
                    }
                } catch (e) {
                    this.showError('Failed to open login');
                } finally {
                    setTimeout(() => { reauthBtn.disabled = false; reauthBtn.innerText = 'Reconnect Zerodha'; }, 2000);
                }
            });
        }

        const reauthRetry = document.getElementById('reauth-retry');
        if (reauthRetry) {
            reauthRetry.addEventListener('click', (e) => {
                e.preventDefault();
                // Force immediate status refresh
                this.loadSystemStatus();
            });
        }

        // Symbol dropdown change handler
        document.getElementById('symbol-dropdown').addEventListener('change', (e) => {
            this.handleSymbolDropdownChange(e.target.value);
        });

        // Table header click listeners for sorting
        const tableHeaders = document.querySelectorAll('#holdings-table th');
        tableHeaders.forEach((header, index) => {
            if (index < 6) { // Skip the last column (Updated)
                header.style.cursor = 'pointer';
                header.addEventListener('click', () => this.sortTable(index));

                // Add sort indicator
                const sortIndicator = document.createElement('span');
                sortIndicator.className = 'sort-indicator ms-1';
                sortIndicator.innerHTML = '<i class="fas fa-sort text-muted"></i>';
                header.appendChild(sortIndicator);
            }
        });

        // Auto-refresh on window focus
        window.addEventListener('focus', () => this.loadDashboardData());

        // Clean up stream when modal closes
        document.getElementById('stockAnalysisModal').addEventListener('hidden.bs.modal', () => {
            this.teardownAnalysisStream();
        });
    }

    async loadDashboardData() {
        try {
            await Promise.all([
                this.loadSystemStatus(),
                this.loadPortfolioSummary(),
                this.loadPerformanceData(),
                this.loadActiveAlerts(),
                this.loadTriggeredAlerts(),
                this.loadHoldingsHistory(),
                this.loadMarketIndices()
            ]);
        } catch (error) {
            console.error('Failed to load dashboard data:', error);
            this.showError('Failed to load dashboard data');
        }
    }

    async loadSystemStatus() {
        try {
            const [authRes, sysRes] = await Promise.all([
                fetch('/api/auth/status'),
                fetch('/api/portfolio/status')
            ]);

            if (!authRes.ok || !sysRes.ok) {
                console.warn('One or more status endpoints returned error status');
            }

            const auth = await authRes.json();
            const status = await sysRes.json();

            console.log('Auth status response:', auth);
            console.log('System status response:', status);

            const isAuthed = !!auth.authenticated;
            this.updateStatusBadge('auth-status', isAuthed, 'Connected', 'Disconnected');
            this.updateStatusBadge('trading-status', status.is_trading_hours, 'Trading Hours', 'Market Closed');

            // Handle the banner display
            this.updateBannerVisibility(isAuthed, auth);

        } catch (error) {
            console.error('Failed to load system status:', error);
            // On network error, don't show the banner - could be a temporary issue
            const banner = document.getElementById('reauth-banner');
            if (banner) banner.style.display = 'none';
        }
    }

    updateStatusBadge(elementId, isActive, activeText, inactiveText) {
        const element = document.getElementById(elementId);
        const span = element.querySelector('span:last-child');
        const dot = element.querySelector('.status-dot');

        span.textContent = isActive ? activeText : inactiveText;

        if (elementId === 'auth-status') {
            element.className = `status-badge ${isActive ? 'connected' : 'disconnected'} tooltip-wrapper`;
            element.setAttribute('data-tooltip', 'Zerodha API Connection Status');
            dot.className = `status-dot ${isActive ? 'online' : 'offline'}`;
        } else {
            element.className = `status-badge ${isActive ? 'trading-hours' : 'market-closed'} tooltip-wrapper`;
            element.setAttribute('data-tooltip', 'Indian Stock Market Hours');
            dot.className = `status-dot ${isActive ? 'online' : 'offline'}`;
        }
    }

    updateBannerVisibility(isAuthed, authResponse) {
        const banner = document.getElementById('reauth-banner');
        if (!banner) return;

        // Simple, explicit logic: If authenticated = true, hide banner. Otherwise show it.
        // But be forgiving of temporary network issues
        const shouldHideBanner = isAuthed ||
            authResponse.message?.includes('Verification unavailable') ||
            authResponse.message?.includes('API temporarily unavailable') ||
            authResponse.message?.includes('Verified from saved auth');

        if (shouldHideBanner) {
            banner.style.display = 'none';
            banner.style.visibility = 'hidden';  // Double ensure it's hidden
        } else {
            banner.style.display = 'block';
            banner.style.visibility = 'visible';
        }

        // Debug logging (can be removed later)
        console.log(`Banner visibility: ${shouldHideBanner ? 'HIDDEN' : 'VISIBLE'} (isAuthed: ${isAuthed})`);
    }

    async loadPortfolioSummary() {
        try {
            const response = await fetch('/api/portfolio/summary');
            const summary = await response.json();

            this.updateSummaryCards(summary);

        } catch (error) {
            console.error('Failed to load portfolio summary:', error);
            this.showEmptyPortfolio();
        }
    }

    updateSummaryCards(summary) {
        // Portfolio Value
        document.getElementById('total-value').textContent = `₹${this.formatNumber(summary.total_value)}`;

        // Total P&L
        document.getElementById('total-pnl').textContent = `₹${this.formatNumber(summary.total_pnl)}`;
        const pnlPercentage = (summary.total_pnl / (summary.total_value - summary.total_pnl)) * 100;
        const pnlClass = summary.total_pnl >= 0 ? 'positive' : 'negative';
        const pnlIcon = summary.total_pnl >= 0 ? 'fa-arrow-up' : 'fa-arrow-down';
        document.getElementById('pnl-percentage').innerHTML = `
            <span class="percentage-badge ${pnlClass}">
                <i class="fas ${pnlIcon}"></i>
                <span>${Math.abs(pnlPercentage).toFixed(2)}%</span>
            </span>
        `;

        // Day Change
        document.getElementById('day-change').textContent = `₹${this.formatNumber(summary.total_day_change)}`;
        const dayChangeClass = summary.total_day_change >= 0 ? 'positive' : 'negative';
        const dayChangeIcon = summary.total_day_change >= 0 ? 'fa-arrow-up' : 'fa-arrow-down';
        document.getElementById('day-change-percentage').innerHTML = `
            <span class="percentage-badge ${dayChangeClass}">
                <i class="fas ${dayChangeIcon}"></i>
                <span>${Math.abs(summary.total_day_change_percentage).toFixed(2)}%</span>
            </span>
        `;

        // Holdings
        document.getElementById('total-holdings').textContent = summary.number_of_holdings;
        document.getElementById('gainers').textContent = summary.number_of_gainers;
        document.getElementById('losers').textContent = summary.number_of_losers;

        // Update card colors based on performance
        this.updateCardStyles(summary);
    }

    updateCardStyles(summary) {
        const pnlCard = document.getElementById('pnl-card');
        const dayChangeCard = document.getElementById('day-change-card');

        // P&L Card
        pnlCard.className = `summary-card ${summary.total_pnl >= 0 ? 'positive' : 'negative'}`;

        // Day Change Card
        dayChangeCard.className = `summary-card ${summary.total_day_change >= 0 ? 'positive' : 'negative'}`;

        // Update icons and colors in the change indicators
        const pnlIcon = document.querySelector('#pnl-percentage i');
        const dayChangeIcon = document.querySelector('#day-change-percentage i');

        pnlIcon.className = `fas fa-arrow-${summary.total_pnl >= 0 ? 'up' : 'down'}`;
        dayChangeIcon.className = `fas fa-arrow-${summary.total_day_change >= 0 ? 'up' : 'down'}`;
    }

    showEmptyPortfolio() {
        document.getElementById('total-value').textContent = '₹0.00';
        document.getElementById('total-pnl').textContent = '₹0.00';
        document.getElementById('day-change').textContent = '₹0.00';
        document.getElementById('total-holdings').textContent = '0';
        document.getElementById('gainers').textContent = '0';
        document.getElementById('losers').textContent = '0';
    }

    async loadPerformanceData() {
        try {
            const response = await fetch('/api/portfolio/performance?days=30');
            const performance = await response.json();

            if (this.performanceChart && !performance.error) {
                this.updatePerformanceChart(performance);
            }

            // Update distribution chart with current summary data
            const summaryResponse = await fetch('/api/portfolio/summary');
            if (summaryResponse.ok) {
                const summary = await summaryResponse.json();
                this.updateDistributionChart(summary);
            }

        } catch (error) {
            console.error('Failed to load performance data:', error);
        }
    }

    updatePerformanceChart(performance) {
        if (!performance.time_series || performance.time_series.length === 0) {
            // Fallback to single point if no time series data
            const currentValue = performance.current_value || 0;
            const labels = ['Now'];
            const data = [currentValue];

            this.performanceChart.data.labels = labels;
            this.performanceChart.data.datasets[0].data = data;
            this.performanceChart.update();
            return;
        }

        // Use actual time series data
        const timeSeries = performance.time_series;
        const labels = timeSeries.map(point => {
            const date = new Date(point.timestamp);
            return date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], {
                hour: '2-digit',
                minute: '2-digit'
            });
        });

        const data = timeSeries.map(point => point.total_value);

        // Update chart with time series data
        this.performanceChart.data.labels = labels;
        this.performanceChart.data.datasets[0].data = data;

        // Update chart options for better display with multiple points
        if (labels.length > 10) {
            this.performanceChart.options.scales.x.ticks = {
                maxTicksLimit: 10,
                callback: function(value, index) {
                    // Show every nth label to avoid crowding
                    const step = Math.ceil(labels.length / 10);
                    return index % step === 0 ? this.getLabelForValue(value) : '';
                }
            };
        }

        this.performanceChart.update();
    }

    updateDistributionChart(summary) {
        const totalGains = summary.total_gains || 0;
        const totalLosses = summary.total_losses || 0;

        // Only show gains vs losses (no neutral)
        this.distributionChart.data.datasets[0].data = [totalGains, totalLosses];
        this.distributionChart.update();
    }

    async loadActiveAlerts() {
        try {
            const response = await fetch('/api/alerts/price-alerts');
            const alerts = await response.json();

            this.renderActiveAlerts(alerts);

        } catch (error) {
            console.error('Failed to load active alerts:', error);
        }
    }

    async loadTriggeredAlerts() {
        try {
            const response = await fetch('/api/alerts/price-alerts/triggered?limit=10');
            const alerts = await response.json();

            this.renderTriggeredAlerts(alerts);

        } catch (error) {
            console.error('Failed to load triggered alerts:', error);
        }
    }

    async loadHoldingsHistory() {
        try {
            const response = await fetch('/api/portfolio/holdings/history?limit=50');
            const holdings = await response.json();

            this.renderHoldingsTable(holdings);
            // Use the filtered current holdings for the dropdown too
            const oneDayAgo = new Date();
            oneDayAgo.setDate(oneDayAgo.getDate() - 1);
            const currentHoldings = holdings.filter(holding => {
                const holdingDate = new Date(holding.timestamp);
                return holdingDate > oneDayAgo;
            });
            this.populateStockDropdown(currentHoldings);

        } catch (error) {
            console.error('Failed to load holdings history:', error);
        }
    }

    async loadMarketIndices() {
        try {
            const response = await fetch('/api/portfolio/market-indices');
            const data = await response.json();

            this.renderMarketIndices(data.indices);

            // Update last updated time
            const lastUpdated = document.getElementById('indices-last-updated');
            if (lastUpdated) {
                lastUpdated.textContent = `Updated: ${new Date().toLocaleTimeString()}`;
            }

        } catch (error) {
            console.error('Failed to load market indices:', error);
            this.showMarketIndicesError();
        }
    }

    renderMarketIndices(indices) {
        const container = document.getElementById('market-indices-container');
        const loading = document.getElementById('indices-loading');

        if (!indices || Object.keys(indices).length === 0) {
            container.innerHTML = `
                <div class="col-12 text-center text-muted">
                    <i class="fas fa-exclamation-triangle mb-2" style="font-size: 2rem; opacity: 0.5;"></i>
                    <p>Market data unavailable</p>
                    <small>Data will refresh automatically when available</small>
                </div>
            `;
            return;
        }

        // Hide loading indicator
        if (loading) loading.style.display = 'none';

        // Create index cards
        const indexCards = Object.entries(indices).map(([key, index]) => {
            // Check if this is limited data (from LTP fallback)
            const isLimitedData = index.limited_data;

            let changeDisplay = '';
            let dataSourceBadge = '';

            // Handle different data sources and conditions
            if (index.error) {
                // Error state
                changeDisplay = `
                    <div class="index-change text-muted">
                        <i class="fas fa-exclamation-triangle"></i>
                        <span>Data unavailable</span>
                    </div>
                `;
            } else if (isLimitedData && index.data_source !== 'yahoo_finance') {
                // Limited access from Zerodha API
                changeDisplay = `
                    <div class="index-change text-muted">
                        <i class="fas fa-info-circle"></i>
                        <span>Price only (limited access)</span>
                    </div>
                `;
            } else if (index.data_source === 'yahoo_finance' && index.last_price > 0) {
                // Yahoo Finance data with change information
                const isPositive = index.net_change >= 0;
                const changeClass = isPositive ? 'positive' : 'negative';
                const icon = isPositive ? 'fa-arrow-up' : 'fa-arrow-down';

                changeDisplay = `
                    <div class="index-change ${changeClass}">
                        <i class="fas ${icon}"></i>
                        <span>₹${this.formatCurrency(Math.abs(index.net_change))} (${Math.abs(index.net_change_percentage)}%)</span>
                    </div>
                `;

                // Add data source badge
                dataSourceBadge = `
                    <div class="data-source-badge">
                        <i class="fas fa-globe"></i> Yahoo Finance
                    </div>
                `;
            } else {
                // Show full change data
                const isPositive = index.net_change >= 0;
                const changeClass = isPositive ? 'positive' : 'negative';
                const icon = isPositive ? 'fa-arrow-up' : 'fa-arrow-down';

                changeDisplay = `
                    <div class="index-change ${changeClass}">
                        <i class="fas ${icon}"></i>
                        <span>₹${this.formatCurrency(Math.abs(index.net_change))} (${Math.abs(index.net_change_percentage)}%)</span>
                    </div>
                `;
            }

            return `
                <div class="col-md-4 mb-3">
                    <div class="market-index-item">
                        <div class="index-exchange">${index.exchange}</div>
                        <div class="index-name">${index.name}</div>
                        <div class="index-price">₹${this.formatCurrency(index.last_price)}</div>
                        ${changeDisplay}
                        ${dataSourceBadge}
                    </div>
                </div>
            `;
        }).join('');

        container.innerHTML = indexCards;
    }

    showMarketIndicesError() {
        const container = document.getElementById('market-indices-container');
        const loading = document.getElementById('indices-loading');

        if (loading) loading.style.display = 'none';

        container.innerHTML = `
            <div class="col-12 text-center text-muted">
                <i class="fas fa-exclamation-triangle mb-2" style="font-size: 2rem; opacity: 0.5;"></i>
                <p>Failed to load market data</p>
                <small>Check your connection or try refreshing</small>
            </div>
        `;
    }

    renderActiveAlerts(alerts) {
        const container = document.getElementById('active-alerts');

        if (alerts.length === 0) {
            container.innerHTML = `
                <div class="text-center text-muted">
                    <i class="fas fa-bell-slash mb-2" style="font-size: 2rem; opacity: 0.5;"></i>
                    <p>No active alerts</p>
                    <small>Create your first price alert using the button above</small>
                </div>
            `;
            return;
        }

        container.innerHTML = alerts.map(alert => `
            <div class="alert-item">
                <div class="alert-symbol">${alert.tradingsymbol}</div>
                <div class="alert-details">
                    ${alert.alert_type.charAt(0).toUpperCase() + alert.alert_type.slice(1)} ₹${this.formatCurrency(alert.target_price)}
                    ${alert.current_price ? `(Current: ₹${this.formatCurrency(alert.current_price)})` : ''}
                </div>
                ${alert.message ? `<div class="alert-details text-muted">${alert.message}</div>` : ''}
                <div class="alert-actions">
                    <button class="btn btn-outline-warning btn-sm" onclick="dashboard.disableAlert(${alert.id})">
                        <i class="fas fa-pause"></i> Disable
                    </button>
                    <button class="btn btn-outline-danger btn-sm" onclick="dashboard.deleteAlert(${alert.id})">
                        <i class="fas fa-trash"></i> Delete
                    </button>
                </div>
            </div>
        `).join('');
    }

    renderTriggeredAlerts(alerts) {
        const container = document.getElementById('triggered-alerts');

        if (alerts.length === 0) {
            container.innerHTML = `
                <div class="text-center text-muted">
                    <i class="fas fa-clock mb-2" style="font-size: 2rem; opacity: 0.5;"></i>
                    <p>No triggered alerts</p>
                    <small>Triggered alerts will appear here</small>
                </div>
            `;
            return;
        }

        container.innerHTML = alerts.map(alert => `
            <div class="alert-item triggered">
                <div class="alert-symbol">${alert.tradingsymbol}</div>
                <div class="alert-details">
                    ${alert.alert_type.charAt(0).toUpperCase() + alert.alert_type.slice(1)} ₹${this.formatCurrency(alert.target_price)}
                </div>
                <div class="alert-details text-success">
                    <i class="fas fa-check-circle"></i>
                    Triggered at ₹${this.formatCurrency(alert.current_price)}
                </div>
                <div class="alert-details text-muted">
                    <i class="fas fa-clock"></i>
                    ${this.formatDateTime(alert.triggered_at)}
                </div>
            </div>
        `).join('');
    }

    renderHoldingsTable(holdings) {
        // Filter out holdings older than 1 day (likely sold stocks)
        const oneDayAgo = new Date();
        oneDayAgo.setDate(oneDayAgo.getDate() - 1);

        const currentHoldings = holdings.filter(holding => {
            const holdingDate = new Date(holding.timestamp);
            return holdingDate > oneDayAgo;
        });

        // Store the filtered holdings data for sorting
        this.holdingsData = currentHoldings;

        const tbody = document.querySelector('#holdings-table tbody');

        if (currentHoldings.length === 0) {
            const totalHoldings = holdings.length;
            const filteredOut = totalHoldings - currentHoldings.length;

            tbody.innerHTML = `
                <tr>
                    <td colspan="7" class="text-center text-muted">
                        <div class="py-4">
                            <i class="fas fa-chart-line mb-2" style="font-size: 3rem; opacity: 0.3;"></i>
                            <p class="mb-1">No current holdings available</p>
                            <small>
                                ${filteredOut > 0
                                    ? `${filteredOut} old holdings filtered out (sold stocks)`
                                    : 'Click "Refresh Data" to fetch your portfolio'
                                }
                            </small>
                        </div>
                    </td>
                </tr>
            `;
            return;
        }

        this.renderSortedHoldings(currentHoldings);

        // Show filtering info if some holdings were filtered out
        const filteredOut = holdings.length - currentHoldings.length;
        if (filteredOut > 0) {
            console.log(`Filtered out ${filteredOut} old holdings (older than 1 day)`);
        }
    }

    renderSortedHoldings(holdings) {
        const tbody = document.querySelector('#holdings-table tbody');

        tbody.innerHTML = holdings.map(holding => `
            <tr>
                <td>
                    <strong class="text-primary stock-clickable" onclick="dashboard.openStockAnalysis('${holding.tradingsymbol}')" style="cursor: pointer; text-decoration: underline;" title="Click for AI Analysis">${holding.tradingsymbol}</strong>
                    <small class="d-block text-muted">${holding.exchange}</small>
                </td>
                <td class="text-end">${holding.quantity.toLocaleString()}</td>
                <td class="text-end money-value">₹${holding.average_price.toFixed(2)}</td>
                <td class="text-end money-value">₹${holding.last_price.toFixed(2)}</td>
                <td class="text-end">
                    <span class="${holding.pnl >= 0 ? 'text-success' : 'text-danger'} money-value">
                        <i class="fas fa-arrow-${holding.pnl >= 0 ? 'up' : 'down'}"></i>
                        ₹${Math.abs(holding.pnl).toFixed(2)}
                    </span>
                    <div class="percentage-badge ${holding.pnl >= 0 ? 'positive' : 'negative'}" style="font-size: 0.7rem; margin-top: 2px;">
                        ${this.calculatePnLPercentage(holding)}%
                    </div>
                </td>
                <td class="text-end">
                    <div class="${holding.day_change >= 0 ? 'text-success' : 'text-danger'} money-value">
                        <i class="fas fa-arrow-${holding.day_change >= 0 ? 'up' : 'down'}"></i>
                        ₹${Math.abs(holding.day_change).toFixed(2)}
                        <span class="${holding.day_change >= 0 ? 'text-success' : 'text-danger'}" style="font-size: 0.8rem;">
                            (₹${Math.abs(holding.quantity * holding.day_change).toFixed(2)})
                        </span>
                    </div>
                    <span class="percentage-badge ${holding.day_change >= 0 ? 'positive' : 'negative'}" style="font-size: 0.7rem;">
                        ${Math.abs(holding.day_change_percentage).toFixed(2)}%
                    </span>
                </td>
                <td class="text-muted">
                    <small>${this.formatDateTime(holding.timestamp)}</small>
                </td>
            </tr>
        `).join('');
    }

    populateStockDropdown(holdings) {
        const dropdown = document.getElementById('symbol-dropdown');

        // Keep the default options and clear any previously added holdings
        dropdown.innerHTML = `
            <option value="">Select a stock symbol</option>
            <option value="OTHER">📝 Other (Enter manually)</option>
        `;

        // Add holdings to dropdown, sorted by symbol
        const sortedHoldings = holdings.sort((a, b) => a.tradingsymbol.localeCompare(b.tradingsymbol));

        sortedHoldings.forEach(holding => {
            const option = document.createElement('option');
            option.value = holding.tradingsymbol;
            option.textContent = `${holding.tradingsymbol} (₹${holding.last_price.toFixed(2)})`;
            dropdown.appendChild(option);
        });
    }

    handleSymbolDropdownChange(value) {
        const customSymbolGroup = document.getElementById('custom-symbol-group');
        const customSymbolInput = document.getElementById('custom-symbol');

        if (value === 'OTHER') {
            customSymbolGroup.style.display = 'block';
            customSymbolInput.required = true;
        } else {
            customSymbolGroup.style.display = 'none';
            customSymbolInput.required = false;
            customSymbolInput.value = '';
        }
    }

    sortTable(columnIndex) {
        if (this.holdingsData.length === 0) return;

        const columns = ['tradingsymbol', 'quantity', 'average_price', 'last_price', 'pnl', 'day_change'];
        const column = columns[columnIndex];

        // Toggle direction if same column, otherwise set to ascending
        if (this.sortColumn === columnIndex) {
            this.sortDirection = this.sortDirection === 'asc' ? 'desc' : 'asc';
        } else {
            this.sortColumn = columnIndex;
            this.sortDirection = 'asc';
        }

        // Sort the data
        const sortedData = [...this.holdingsData].sort((a, b) => {
            let aVal = a[column];
            let bVal = b[column];

            // Handle string sorting (symbol)
            if (typeof aVal === 'string') {
                aVal = aVal.toLowerCase();
                bVal = bVal.toLowerCase();
                return this.sortDirection === 'asc' ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
            }

            // Special handling for day_change - sort by total position change (quantity * day_change)
            if (column === 'day_change') {
                aVal = a.quantity * a.day_change;
                bVal = b.quantity * b.day_change;
            }

            // Handle numeric sorting
            return this.sortDirection === 'asc' ? aVal - bVal : bVal - aVal;
        });

        // Update sort indicators
        this.updateSortIndicators(columnIndex);

        // Re-render table with sorted data
        this.renderSortedHoldings(sortedData);
    }

    updateSortIndicators(activeColumn) {
        const headers = document.querySelectorAll('#holdings-table th .sort-indicator');
        headers.forEach((indicator, index) => {
            if (index === activeColumn) {
                const icon = this.sortDirection === 'asc' ? 'fa-sort-up' : 'fa-sort-down';
                indicator.innerHTML = `<i class="fas ${icon} text-primary"></i>`;
            } else {
                indicator.innerHTML = '<i class="fas fa-sort text-muted"></i>';
            }
        });
    }

    initCharts() {
        // Performance Chart
        const ctx1 = document.getElementById('performance-chart').getContext('2d');
        this.performanceChart = new Chart(ctx1, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Portfolio Value (₹)',
                    data: [],
                    borderColor: '#2563eb',
                    backgroundColor: 'rgba(37, 99, 235, 0.1)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 4,
                    pointHoverRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    }
                },
                scales: {
                    y: {
                        beginAtZero: false,
                        grid: {
                            color: '#f1f5f9'
                        },
                        ticks: {
                            callback: function(value) {
                                return '₹' + value.toLocaleString();
                            }
                        }
                    },
                    x: {
                        grid: {
                            color: '#f1f5f9'
                        }
                    }
                }
            }
        });

        // Distribution Chart
        const ctx2 = document.getElementById('distribution-chart').getContext('2d');
        this.distributionChart = new Chart(ctx2, {
            type: 'doughnut',
            data: {
                labels: ['Total Gains', 'Total Losses'],
                datasets: [{
                    data: [0, 0],
                    backgroundColor: ['#10b981', '#ef4444'],
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            padding: 20,
                            usePointStyle: true
                        }
                    },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                const label = context.label || '';
                                const value = context.parsed;
                                const formatted = '₹' + Math.abs(value).toLocaleString('en-IN', {
                                    minimumFractionDigits: 2,
                                    maximumFractionDigits: 2
                                });
                                return label + ': ' + formatted;
                            }
                        }
                    }
                }
            }
        });
    }

    async manualPoll() {
        const button = document.getElementById('manual-poll');
        const icon = button.querySelector('i');
        const text = button.querySelector('.btn-text');

        // Show loading state
        button.disabled = true;
        icon.className = 'fas fa-spinner fa-spin';
        text.textContent = 'Refreshing...';

        try {
            const response = await fetch('/api/portfolio/poll', { method: 'POST' });
            const result = await response.json();

            if (response.ok) {
                this.showSuccess('Portfolio data refreshed successfully');
                // Refresh dashboard after a short delay
                setTimeout(() => this.loadDashboardData(), 2000);
            } else {
                throw new Error(result.detail || 'Refresh failed');
            }

        } catch (error) {
            console.error('Manual poll failed:', error);
            this.showError('Failed to refresh portfolio data');
        } finally {
            // Reset button state
            button.disabled = false;
            icon.className = 'fas fa-sync-alt';
            text.textContent = 'Refresh Data';
        }
    }

    async createAlert() {
        const symbolDropdown = document.getElementById('symbol-dropdown').value;
        const customSymbol = document.getElementById('custom-symbol').value.trim().toUpperCase();
        const alertType = document.getElementById('alert-type').value;
        const targetPrice = parseFloat(document.getElementById('target-price').value);
        const message = document.getElementById('message').value.trim();

        // Determine which symbol to use
        let symbol = '';
        if (symbolDropdown === 'OTHER') {
            symbol = customSymbol;
        } else if (symbolDropdown) {
            symbol = symbolDropdown;
        }

        if (!symbol || !alertType || !targetPrice) {
            this.showError('Please fill in all required fields');
            return;
        }

        try {
            const response = await fetch('/api/alerts/price-alerts', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    tradingsymbol: symbol,
                    alert_type: alertType,
                    target_price: targetPrice,
                    message: message || null
                })
            });

            if (response.ok) {
                this.alertModal.hide();
                document.getElementById('alert-form').reset();
                this.loadActiveAlerts();
                this.showSuccess(`Price alert created for ${symbol}`);
            } else {
                const error = await response.json();
                throw new Error(error.detail || 'Failed to create alert');
            }

        } catch (error) {
            console.error('Failed to create alert:', error);
            this.showError(error.message);
        }
    }

    async disableAlert(alertId) {
        try {
            const response = await fetch(`/api/alerts/price-alerts/${alertId}/disable`, {
                method: 'PUT'
            });

            if (response.ok) {
                this.loadActiveAlerts();
                this.showSuccess('Alert disabled successfully');
            } else {
                throw new Error('Failed to disable alert');
            }

        } catch (error) {
            console.error('Failed to disable alert:', error);
            this.showError('Failed to disable alert');
        }
    }

    async deleteAlert(alertId) {
        if (confirm('Are you sure you want to delete this alert?')) {
            try {
                const response = await fetch(`/api/alerts/price-alerts/${alertId}`, {
                    method: 'DELETE'
                });

                if (response.ok) {
                    this.loadActiveAlerts();
                    this.showSuccess('Alert deleted successfully');
                } else {
                    throw new Error('Failed to delete alert');
                }

            } catch (error) {
                console.error('Failed to delete alert:', error);
                this.showError('Failed to delete alert');
            }
        }
    }

    showSuccess(message) {
        const toast = document.getElementById('successToast');
        toast.querySelector('.toast-body').textContent = message;
        this.successToast.show();
    }

    showError(message) {
        const toast = document.getElementById('errorToast');
        toast.querySelector('.toast-body').textContent = message;
        this.errorToast.show();
    }

    formatNumber(num) {
        // Ensure consistent 2 decimal places for all monetary values
        if (num >= 10000000) {
            return (num / 10000000).toFixed(2) + 'Cr';
        } else if (num >= 100000) {
            return (num / 100000).toFixed(2) + 'L';
        } else if (num >= 1000) {
            return (num / 1000).toFixed(2) + 'K';
        }
        return num.toFixed(2);
    }

    // Helper function to format currency with consistent 2 decimal places
    formatCurrency(num) {
        return num.toFixed(2);
    }

    // Calculate P&L percentage for holdings
    calculatePnLPercentage(holding) {
        // P&L percentage = (P&L / Investment) * 100
        // Investment = quantity * average_price
        const investment = holding.quantity * holding.average_price;

        if (investment === 0) return '0.00';

        const pnlPercentage = (holding.pnl / investment) * 100;
        return Math.abs(pnlPercentage).toFixed(2);
    }

    formatDateTime(dateString) {
        const date = new Date(dateString);
        const now = new Date();
        const diffMinutes = Math.floor((now - date) / (1000 * 60));

        if (diffMinutes < 1) return 'Just now';
        if (diffMinutes < 60) return `${diffMinutes}m ago`;
        if (diffMinutes < 1440) return `${Math.floor(diffMinutes / 60)}h ago`;

        return date.toLocaleDateString() + ' ' + date.toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit'
        });
    }

    async openStockAnalysis(symbol) {
        // Show modal with loading state
        this.stockAnalysisModal.show();

        // Reset modal content
        document.getElementById('analysis-stock-symbol').textContent = symbol;
        document.getElementById('analysis-error').style.display = 'none';
        // Set initial friendly status
        const progressBar = document.getElementById('analysis-progress-bar');
        if (progressBar) progressBar.style.width = '0%';
        const status = document.getElementById('analysis-status-text');
        if (status) status.textContent = 'Connecting to analysis stream...';
        // Hide pretty section until final result
        const pretty = document.getElementById('analysis-pretty');
        if (pretty) pretty.style.display = 'none';
        // Ensure progress bar reset
        if (progressBar) progressBar.style.width = '0%';

        // Reset buffers
        this.analysisBuffers = { gemini: '', codex: '' };
        const pill = document.getElementById('recommendation-pill');
        if (pill) { pill.style.display = 'none'; pill.className = 'badge recommendation-badge'; pill.textContent = ''; }

        try {
            // Start the AI analysis pipeline
            const response = await fetch('/api/portfolio/stock-analysis', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbol: symbol })
            });

            if (!response.ok) {
                throw new Error('Failed to start analysis');
            }

            const result = await response.json();

            // Start streaming logs
            if (result.stream_url) {
                this.initAnalysisStream(result.stream_url);
            } else {
                throw new Error('Stream URL missing');
            }

        } catch (error) {
            console.error('Stock analysis failed:', error);

            // Show error state
            document.getElementById('analysis-error').style.display = 'block';
            document.getElementById('error-message').textContent = error.message;
        }
    }

    initAnalysisStream(streamUrl) {
        this.teardownAnalysisStream();
        try {
            const es = new EventSource(streamUrl);
            this.analysisEventSource = es;

            // Simple step ordering for progress (Codex/Claude skipped)
            const steps = ['gemini_research', 'completion'];
            const progressBar = document.getElementById('analysis-progress-bar');
            const status = document.getElementById('analysis-status-text');

            es.onmessage = (evt) => {
                if (!evt.data) return;
                let payload;
                try {
                    payload = JSON.parse(evt.data);
                } catch (e) {
                    return;
                }

                // Keep-alive ping
                if (payload.type === 'ping') return;

                // Error event
                if (payload.error) {
                    this.showAnalysisError(payload.error);
                    this.teardownAnalysisStream();
                    return;
                }

                // Completion sentinel
                if (payload.completed) {
                    this.teardownAnalysisStream();
                    return;
                }

                const step = payload.step || '';
                const level = payload.level || 'INFO';
                const message = payload.message || '';

                // Update progress
                const idx = Math.max(steps.indexOf(step), 0);
                const percent = Math.min(((idx + 1) / steps.length) * 100, 100);
                if (progressBar) progressBar.style.width = `${percent}%`;

                // Structured final result
                if (level === 'RESULT' && payload.data) {
                    this.renderFinalResult(payload.data);
                    return;
                }

                // Update friendly status instead of dumping raw lines
                if (status) {
                    const friendly = step === 'gemini_research'
                        ? 'Collecting latest market insights...'
                        : (step === 'completion' ? 'Finalizing...' : 'Working...');
                    status.textContent = friendly;
                }
            };

            es.onerror = () => {
                // Keep the UI visible; error may be transient
                console.warn('EventSource error');
            };
        } catch (e) {
            this.showAnalysisError('Failed to open live stream');
        }
    }

    teardownAnalysisStream() {
        if (this.analysisEventSource) {
            try { this.analysisEventSource.close(); } catch (_) {}
            this.analysisEventSource = null;
        }
    }

    showAnalysisError(msg) {
        document.getElementById('analysis-error').style.display = 'block';
        document.getElementById('error-message').textContent = msg || 'Analysis failed';
    }

    renderFinalResult(data) {
        // Show pretty container
        const pretty = document.getElementById('analysis-pretty');
        if (pretty) pretty.style.display = 'block';
        const status = document.getElementById('analysis-status-text');
        if (status) status.textContent = 'Analysis complete';

        const si = data.stock_info || {};
        const overview = [];
        if (si.current_price !== undefined) overview.push(`Current Price: ₹${this.formatCurrency(si.current_price)}`);
        if (si.day_change !== undefined) overview.push(`Day Change: ₹${this.formatCurrency(si.day_change)}`);
        if (si.day_change_percentage !== undefined) overview.push(`Day Change %: ${this.formatCurrency(si.day_change_percentage)}%`);
        if (si.pnl !== undefined) overview.push(`Your P&L: ₹${this.formatCurrency(si.pnl)}`);
        // Title and subtitle
        const titleEl = document.getElementById('pretty-title');
        const subtitleEl = document.getElementById('pretty-subtitle');
        if (titleEl) titleEl.textContent = `Analysis for ${data.symbol}`;
        if (subtitleEl) subtitleEl.textContent = new Date().toLocaleString();

        // Snapshot list
        const snapshotRow = document.getElementById('snapshot-row');
        const list = document.getElementById('snapshot-list');
        if (list) {
            list.innerHTML = '';
            if (overview.length) {
                overview.forEach(item => {
                    const li = document.createElement('li');
                    li.textContent = item;
                    list.appendChild(li);
                });
                if (snapshotRow) snapshotRow.style.display = 'flex';
            } else {
                if (snapshotRow) snapshotRow.style.display = 'none';
            }
        }

        // Render markdown analysis nicely
        if (data.gemini_research) {
            const md = document.getElementById('analysis-markdown');
            if (md) md.innerHTML = this.renderMarkdown(data.gemini_research);
        }

        if (data.recommendation) {
            const pill = document.getElementById('recommendation-pill');
            const action = (data.recommendation.action || 'HOLD').toUpperCase();
            if (pill) {
                pill.textContent = action;
                pill.style.display = 'inline-block';
                pill.className = `badge recommendation-badge ${action.toLowerCase()}`;
            }
            const recText = document.getElementById('recommendation-text');
            const recConf = document.getElementById('recommendation-confidence');
            if (recText) recText.textContent = data.recommendation.summary || '';
            if (recConf) recConf.textContent = `Confidence: ${data.recommendation.confidence || 'N/A'}`;
        }
        // Fill in symbol in title if available
    }

    // Enhanced markdown renderer for improved readability
    renderMarkdown(text) {
        if (!text || typeof text !== 'string') {
            return '<p class="text-muted">No analysis available</p>';
        }

        // Escape HTML
        const escape = (s) => s
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');

        let t = escape(text);

        // Handle code blocks first (before other processing)
        t = t.replace(/```([\s\S]*?)```/g, '<pre class="bg-light p-2 rounded"><code>$1</code></pre>');

        // Handle inline code
        t = t.replace(/`([^`]+)`/g, '<code class="bg-light px-1 rounded">$1</code>');

        // Headings (with better styling)
        t = t.replace(/^### (.*)$/gm, '<h5 class="mt-3 mb-2 text-primary">$1</h5>');
        t = t.replace(/^## (.*)$/gm, '<h4 class="mt-3 mb-2 text-primary">$1</h4>');
        t = t.replace(/^# (.*)$/gm, '<h3 class="mt-3 mb-2 text-primary">$1</h3>');

        // Bold/italic
        t = t.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        t = t.replace(/\*(.*?)\*/g, '<em>$1</em>');

        // Process lists (before converting line breaks)
        // Convert lines starting with - to list items
        t = t.replace(/^- (.*)$/gm, '<li>$1</li>');
        // Wrap contiguous list items with <ul> tags
        t = t.replace(/(<li>.*<\/li>\s*)+/g, (match) => {
            return `<ul class="mb-2">${match}</ul>`;
        });

        // Convert numbered lists
        t = t.replace(/^\d+\. (.*)$/gm, '<li>$1</li>');
        t = t.replace(/(<li>.*<\/li>\s*)+/g, (match) => {
            // Check if this is already wrapped in <ul> (from bullet lists)
            if (match.includes('<ul')) {
                return match;
            }
            return `<ol class="mb-2">${match}</ol>`;
        });

        // Convert double line breaks to paragraphs
        t = t.replace(/\n\n+/g, '</p><p class="mb-2">');
        t = '<p class="mb-2">' + t + '</p>';

        // Clean up empty paragraphs
        t = t.replace(/<p[^>]*><\/p>/g, '');

        // Convert single line breaks to <br> only within paragraphs (not in lists)
        t = t.replace(/<p([^>]*)>([^<]*(?:<(?!\/p>|li>|ul>|ol>)[^<]*)*)<\/p>/g, (match, attrs, content) => {
            const processedContent = content.replace(/\n/g, '<br>');
            return `<p${attrs}>${processedContent}</p>`;
        });

        return t;
    }
    
}

// Initialize dashboard when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    window.dashboard = new PortfolioDashboard();
});
