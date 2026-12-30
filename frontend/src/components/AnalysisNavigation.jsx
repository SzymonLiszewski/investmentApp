/* eslint-disable react/prop-types */
import { Link, NavLink, useMatch } from 'react-router-dom';
import './styles/AnalysisNavigation.css';

const tabClass = ({ isActive }) => `analysis-tab${isActive ? ' active' : ''}`;

const AnalysisNavigation = ({ ticker }) => {
  const basePath = `/analysis/${encodeURIComponent(ticker)}`;
  const overview = useMatch('/analysis/:ticker');
  return (
    <nav className="analysis-tabs" aria-label="Stock analysis sections">
      <Link
        to={basePath}
        className={tabClass({ isActive: Boolean(overview) })}
        aria-current={overview ? 'page' : undefined}
      >
        Overview
      </Link>
      <NavLink to={`${basePath}/fundamental`} className={tabClass}>Fundamental analysis</NavLink>
      <NavLink to={`${basePath}/technical`} className={tabClass}>Technical analysis</NavLink>
      <NavLink to={`/news/${(ticker || '').toLowerCase()}`} className={tabClass}>News</NavLink>
    </nav>
  );
};

export default AnalysisNavigation;
