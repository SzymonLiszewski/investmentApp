import { marketFetch } from '../api/client';
/* eslint-disable react/prop-types */
import "../components/styles/StockAnalysisPage.css"
import FundamentalAnalysis from "../components/FundamentalAnalysis"
import AnalysisNavigation from "../components/AnalysisNavigation"
import TechnicalAnalysis from "../components/TechnicalAnalysis";
import { Route, Routes, useParams } from 'react-router-dom';
import ForecastView from "../components/ForecastView";
import { useState, useEffect } from "react";
import Watchlist from "../components/Watchlist";
import { stockLogo } from "../utils/stockLogo";

const isNumeric = (value) =>
    value !== null && value !== 'N/A' && !isNaN(Number(value));

function StockAnalysisPage() {
    const { ticker } = useParams();

    const [companyName, setCompanyName] = useState('');
    const [currentPrice, setCurrentPrice] = useState(null);
    const [priceChange, setPriceChange] = useState(null);
    const [logoFailed, setLogoFailed] = useState(false);

    useEffect(() => {
        const getData = async () => {
            const response = await marketFetch(`/api/basic/${ticker}/`);
            if (response.status === 429) return;
            const data = await response.json();
            setCompanyName(data['Company Name']);
            setCurrentPrice(data['Current Price']);
            setPriceChange(data['Percent Change']);
        };
        setLogoFailed(false);
        getData();
    }, [ticker]);

    const symbol = (ticker || '').toUpperCase();
    const changeUp = isNumeric(priceChange) && Number(priceChange) >= 0;
    const logoUrl = stockLogo(symbol, companyName);

    return (
        <div className="stock-page">
            <Watchlist activeSymbol={symbol} />

            <div className="stock-head">
                <div className="stock-identity">
                    <div className="stock-logo">
                        {logoUrl && !logoFailed ? (
                            <img src={logoUrl} alt="" onError={() => setLogoFailed(true)} />
                        ) : (
                            <span>{symbol ? symbol[0] : '?'}</span>
                        )}
                    </div>
                    <div>
                        <h1 className="stock-name">{companyName || symbol}</h1>
                        <div className="stock-sub">{symbol}</div>
                    </div>
                </div>
                <div className="stock-quote">
                    <div className="stock-price">
                        {isNumeric(currentPrice) ? `$${Number(currentPrice).toFixed(2)}` : 'N/A'}
                    </div>
                    {isNumeric(priceChange) && (
                        <div className={`stock-change ${changeUp ? 'up' : 'down'}`}>
                            {changeUp ? '+' : '−'}{Math.abs(Number(priceChange)).toFixed(2)}% today
                        </div>
                    )}
                </div>
            </div>

            <AnalysisNavigation ticker={symbol} />
            <Routes>
                <Route path='/' element={<ForecastView ticker={ticker} />} />
                <Route path='/fundamental/' element={<FundamentalAnalysis ticker={ticker} />} />
                <Route path='/technical/' element={<TechnicalAnalysis ticker={ticker} />} />
            </Routes>
        </div>
    )
}

export default StockAnalysisPage
