import React, { Fragment } from 'react';
import './App.css';
import NavBar from './components/navbar';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import HomePage from './pages/HomePage';
import NewsPage from './pages/NewsPage';
import StockAnalysisPage from './pages/StockAnalysisPage';
import EventsCalendar from './components/EventsCalendar';
import Portfolio from './pages/Portfolio';
import ImportTransactionsPage from './pages/ImportTransactionsPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage'
import AddStocks from './components/portfolio/AddStocks';
import { AuthProvider } from './AuthContext';
import ConnectedAccounts from './components/portfolio/ConnectAccounts';
import AboutPage from './pages/AboutPage';

function LegacyAnalysisRedirect() {
    const { pathname, search, hash } = useLocation();
    const target = pathname.replace(/^\/analysis2\//i, '/analysis/');
    return <Navigate replace to={{ pathname: target, search, hash }} />;
}

const App = () => {
    return (
        <Fragment>
            <AuthProvider>
                <NavBar />
                <div className='container'>
                    <Routes>
                        <Route path='/' element={<HomePage/>}/>
                        <Route path='/news/:ticker' element={<NewsPage/>}/>
                        <Route path='/analysis' element={<Navigate replace to="/analysis/AAPL/" />}/>
                        <Route path='/analysis/:ticker/*' element={<StockAnalysisPage/>}/>
                        <Route path='/analysis2/:ticker/*' element={<LegacyAnalysisRedirect/>}/>
                        <Route path='/calendar' element={<EventsCalendar/>}/>
                        <Route path='/portfolio' element={<Portfolio/>}/>
                        <Route path='/portfolio/import-transactions' element={<ImportTransactionsPage/>}/>
                        <Route path='/login' element={<LoginPage/>}/>
                        <Route path='/register' element={<RegisterPage/>}/>
                        <Route path='/addStock' element={<AddStocks/>}/>
                        <Route path='/connectAccounts' element={<ConnectedAccounts/>}/>
                        <Route path='/about' element={<AboutPage/>}/>
                    </Routes>
                </div>
            </AuthProvider>
        </Fragment>
            
    );
};

export default App;
