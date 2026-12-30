/* eslint-disable react/prop-types */
import { NavLink } from 'react-router-dom';
import './styles/AnalysisNavigation.css';

const tabClass = ({ isActive }) => `analysis-tab${isActive ? ' active' : ''}`;

const AnalysisNavigation = ({ ticker }) => {
  // Absolute links: React Router 7 resolves relative ones against the open tab.
  const base = `/analysis2/${encodeURIComponent(ticker || '')}`;

  return (
    <nav className="analysis-tabs" aria-label="Stock analysis sections">
      <NavLink end to={base} className={tabClass}>Overview</NavLink>
      <NavLink to={`${base}/fundamental`} className={tabClass}>Fundamental analysis</NavLink>
      <NavLink to={`${base}/technical`} className={tabClass}>Technical analysis</NavLink>
      <NavLink to={`/news/${(ticker || '').toLowerCase()}`} className={tabClass}>News</NavLink>
    </nav>
  );
};

export default AnalysisNavigation;
