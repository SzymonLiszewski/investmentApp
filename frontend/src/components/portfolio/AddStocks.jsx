import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import apiClient from '../../api/client';
import AssetSearchField from './AssetSearchField';
import ManualBondFields from './ManualBondFields';
import { SegmentedControl, TextInput } from './FormControls';
import '../login/AuthForm.css';
import '../styles/AddStocks.css';

const REDIRECT_DELAY_MS = 1200;

const ASSET_TYPES = [
  ['stocks', 'Stocks'],
  ['bonds', 'Bonds'],
  ['cryptocurrencies', 'Cryptocurrencies'],
];
const BOND_MODES = [
  ['search', 'Search from Database'],
  ['manual', 'Enter Manually'],
];
const TRANSACTION_TYPES = [
  ['B', 'Buy'],
  ['S', 'Sell'],
];

const SEARCH_HINTS = {
  stocks: 'Stocks and ETFs. Not on the list? Fill in the symbol and name yourself.',
  bonds: 'Not on the list? Switch to "Enter Manually".',
  cryptocurrencies: 'Not on the list? Use a pair as the symbol, e.g. BTC-USD (needed for valuation).',
};

const priceHint = (assetType, transactionType) => {
  if (assetType !== 'bonds') return 'Leave empty to use the closing price for the selected date';
  return transactionType === 'S'
    ? 'Leave empty to use the face value plus interest accrued by the selected date'
    : 'Leave empty to use the face value';
};

const EMPTY_ASSET = { query: '', selected: null, symbol: '', name: '' };
const EMPTY_BOND = {
  type: '',
  series: '',
  maturityDate: '',
  rateType: 'fixed',
  interestRate: '',
  wiborMargin: '',
  inflationMargin: '',
  baseInterestRate: '',
  faceValue: '100',
};

const numberOrNull = (value) => (value === '' ? null : parseFloat(value));

const bondPayload = (bond) => ({
  bond_type: bond.type,
  bond_series: bond.series || null,
  maturity_date: bond.maturityDate,
  interest_rate_type: bond.rateType,
  face_value: parseFloat(bond.faceValue) || 100,
  ...(bond.rateType === 'fixed' && { interest_rate: numberOrNull(bond.interestRate) }),
  ...(bond.rateType === 'variable_wibor' && { wibor_margin: numberOrNull(bond.wiborMargin) }),
  ...(bond.rateType === 'indexed_inflation' && {
    inflation_margin: numberOrNull(bond.inflationMargin),
    base_interest_rate: numberOrNull(bond.baseInterestRate),
  }),
});

const AddStocks = () => {
  const [assetType, setAssetType] = useState('stocks');
  const [asset, setAsset] = useState(EMPTY_ASSET);
  const [bondMode, setBondMode] = useState('search');
  const [bond, setBond] = useState(EMPTY_BOND);
  const [quantity, setQuantity] = useState('');
  const [transactionType, setTransactionType] = useState('B');
  const [price, setPrice] = useState('');
  const [date, setDate] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [added, setAdded] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    if (!added) return undefined;
    const timer = setTimeout(() => navigate('/'), REDIRECT_DELAY_MS);
    return () => clearTimeout(timer);
  }, [added, navigate]);

  const isManualBond = assetType === 'bonds' && bondMode === 'manual';

  const changeAssetType = (value) => {
    setAssetType(value);
    setAsset(EMPTY_ASSET);
    setBondMode('search');
    setBond(EMPTY_BOND);
  };

  const changeBondMode = (value) => {
    setBondMode(value);
    setAsset(EMPTY_ASSET);
  };

  // Typing after a pick drops the picked asset, so its symbol can't be
  // submitted under a different search text.
  const changeQuery = (query) =>
    setAsset((prev) => (prev.selected ? { ...EMPTY_ASSET, query } : { ...prev, query }));

  const selectAsset = (selected) =>
    setAsset({
      query: selected.symbol || selected.name,
      selected,
      symbol: selected.symbol || '',
      name: selected.name,
    });

  const setName = (name) => setAsset((prev) => ({ ...prev, name }));
  const setSymbol = (symbol) => setAsset((prev) => ({ ...prev, symbol }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await apiClient.post('/api/portfolio/transactions/', {
        quantity: parseFloat(quantity),
        transactionType,
        price: numberOrNull(price),
        date: date || new Date().toISOString().split('T')[0],
        asset_type: assetType,
        name: asset.name,
        // Names may repeat between the catalog and the user's own bonds
        ...(asset.selected && { product: asset.selected.id }),
        ...(asset.symbol && { symbol: asset.symbol }),
        ...(isManualBond && bondPayload(bond)),
      });
      setAdded(true);
    } catch (err) {
      // The backend reports e.g. overselling as { quantity: [message] }
      const { quantity: quantityError, price: priceError } = err.response?.data ?? {};
      setError(quantityError?.[0] ?? priceError?.[0] ?? err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="add-asset-page">
      <div className="auth-card add-asset-card">
        <h1 className="auth-title">Add Assets</h1>
        <form className="auth-form" onSubmit={handleSubmit}>
          <SegmentedControl
            label="Asset Type"
            options={ASSET_TYPES}
            value={assetType}
            onChange={changeAssetType}
          />
          {assetType === 'bonds' && (
            <SegmentedControl
              label="Bond Entry Mode"
              options={BOND_MODES}
              value={bondMode}
              onChange={changeBondMode}
            />
          )}

          {isManualBond ? (
            <ManualBondFields
              name={asset.name}
              onNameChange={setName}
              bond={bond}
              onBondChange={setBond}
            />
          ) : (
            <>
              <AssetSearchField
                key={assetType}
                assetType={assetType}
                query={asset.query}
                selected={asset.selected}
                onQueryChange={changeQuery}
                onSelect={selectAsset}
                hint={SEARCH_HINTS[assetType]}
              />
              <div className="asset-row">
                <TextInput
                  label={assetType === 'bonds' ? 'Symbol (optional)' : 'Symbol'}
                  required={assetType !== 'bonds'}
                  value={asset.symbol}
                  onChange={setSymbol}
                  disabled={!!asset.selected}
                />
                <TextInput
                  label="Name"
                  required
                  value={asset.name}
                  onChange={setName}
                  disabled={!!asset.selected}
                />
              </div>
            </>
          )}

          <SegmentedControl
            label="Transaction Type"
            options={TRANSACTION_TYPES}
            value={transactionType}
            onChange={setTransactionType}
          />
          <div className="asset-row">
            <TextInput
              label="Quantity"
              type="number"
              step="any"
              min="0"
              required
              value={quantity}
              onChange={setQuantity}
            />
            <TextInput
              label="Date"
              type="date"
              hint="Empty = today"
              value={date}
              onChange={setDate}
            />
          </div>
          <TextInput
            label="Price (optional)"
            type="number"
            step="any"
            min="0"
            hint={priceHint(assetType, transactionType)}
            value={price}
            onChange={setPrice}
          />

          {error && <div className="auth-error" role="alert">{error}</div>}
          {added && (
            <div className="auth-success" role="status">Asset added successfully</div>
          )}
          <button type="submit" className="auth-button" disabled={submitting || added}>
            {submitting ? 'Adding…' : 'Add Assets'}
          </button>
        </form>
      </div>
    </div>
  );
};

export default AddStocks;
