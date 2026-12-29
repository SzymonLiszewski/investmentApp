import "../components/styles/Portfolio.css"
import UserEarningsChart from "../components/portfolio/UserEarningsChart"
import UserStocksChart from "../components/portfolio/UserStocksChart"
import AssetClassAllocationChart from "../components/portfolio/AssetClassAllocationChart"
import IndicatorsGaugeChart from "../components/portfolio/IndicatorsGaugeChart"
import CurrencySelector from "../components/portfolio/CurrencySelector"
import ActivePositionsTable from "../components/portfolio/ActivePositionsTable"
import HistoryStatus from "../components/portfolio/HistoryStatus"
import { Fragment, useState } from 'react';
import { Link } from "react-router-dom"
import useValueHistory from "../hooks/useValueHistory"

function Portfolio(){
    const [selectedCurrency, setSelectedCurrency] = useState(() => {
        return localStorage.getItem('preferredCurrency') || 'PLN';
    })
    const { history, indicators, status, missingDays, retry } = useValueHistory(selectedCurrency)
    const { sharpe: sharpeRatio, sortino: sortinoRatio, alpha } = indicators

    //  value interpretation
    const interpretSharpe = sharpeRatio < 1 ? "Low return relative to its risk."
    : (sharpeRatio >= 1 && sharpeRatio < 2) ? "Decent return for its risk."
    : "Optimal return for its risk.";

    const interpretSortino = sortinoRatio < 0.5 ? "High downside risk relative to its return."
    : (sortinoRatio >= 0.5 && sortinoRatio < 1) ? "Moderate downside risk."
    : "Low downside risk relative to its return.";

    const interpretAlpha = alpha < 0 ? "Underperforms compared to the benchmark"
    : (alpha >= 0 && alpha < 0.02) ? "Performs similarly to the benchmark"
    : "Outperforms the benchmark";

    const handleCurrencyChange = (currency) => {
        setSelectedCurrency(currency);
    };

    return (
        <Fragment>
        <div className="portfolioToolbar">
            <div className="portfolioToolbarLinks">
                <Link className="portfolioActionBtn portfolioActionBtn--primary" to="/addStock">Add assets</Link>
                <Link className="portfolioActionBtn" to="/portfolio/import-transactions">Import transactions</Link>
                <Link className="portfolioActionBtn" to="/connectAccounts">Connected accounts</Link>
            </div>
            <CurrencySelector onCurrencyChange={handleCurrencyChange} />
        </div>
        <div className="portfolio">
            <div className="portfolioDiv" id="return">
                <HistoryStatus
                    status={status}
                    currency={selectedCurrency}
                    missingDays={missingDays}
                    onRetry={retry}
                />
                {/* Until it is known that there is no history, don't say so */}
                {(history.length > 0 || status === 'idle') && (
                    <h1><UserEarningsChart data={history} currency={selectedCurrency} /></h1>
                )}
            </div>
            <div className="portfolioDiv" id="composition">
                <UserStocksChart currency={selectedCurrency} />
            </div>
            <div className="portfolioDiv" id="compositionByClass">
                <AssetClassAllocationChart currency={selectedCurrency} />
            </div>
            <div className="portfolioDiv" id="indicators">
                <div className="indicatorsRow">
                    <IndicatorsGaugeChart data={sharpeRatio} range={[-1, 3]} name="Sharpe Ratio" interpretation={interpretSharpe}/>
                    <IndicatorsGaugeChart data={sortinoRatio} range={[-0.5, 2]} name="Sortino Ratio" interpretation={interpretSortino}/>
                    <IndicatorsGaugeChart data={alpha} range={[-0.2, 0.2]} name="Alpha" interpretation={interpretAlpha}/>
                </div>
            </div>
            <div className="portfolioDiv" id="positions">
                <ActivePositionsTable currency={selectedCurrency} />
            </div>
        </div>
        </Fragment>
    )
}
    

export default Portfolio