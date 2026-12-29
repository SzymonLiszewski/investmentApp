/* eslint-disable react/prop-types */
import { useId } from 'react';
import { Autocomplete } from '@mui/material';
import { useAssetSearch } from '../../hooks/useAssetSearch';

const optionLabel = (option) =>
  typeof option === 'string' ? option : option.symbol || option.name;

/** Asset search box with suggestions from the database. */
const AssetSearchField = ({ assetType, query, selected, onQueryChange, onSelect, hint }) => {
  const id = useId();
  const hintId = `${id}-hint`;
  // After a pick the box holds the picked symbol; no need to search for it again.
  const suggestions = useAssetSearch(selected ? '' : query, { assetType, includePrivate: true });

  return (
    <div className="asset-field">
      <label className="asset-label" id={`${id}-label`} htmlFor={id}>
        Search by Symbol or Name
      </label>
      <Autocomplete
        id={id}
        freeSolo
        options={suggestions}
        filterOptions={(options) => options} // already filtered and ranked by the API
        getOptionLabel={optionLabel}
        isOptionEqualToValue={(option, value) => option.id === value.id}
        value={selected}
        inputValue={query}
        onInputChange={(_event, value, reason) => {
          if (reason === 'input') onQueryChange(value);
        }}
        onChange={(_event, value, reason) => {
          if (reason === 'selectOption') onSelect(value);
        }}
        renderInput={(params) => (
          <div ref={params.InputProps.ref}>
            <input
              {...params.inputProps}
              className="auth-input"
              placeholder="Start typing…"
              aria-describedby={hint ? hintId : undefined}
            />
          </div>
        )}
        renderOption={(props, option) => (
          <li {...props} key={option.id}>
            <span className="asset-option">
              {option.symbol && <span className="asset-option-symbol">{option.symbol}</span>}
              <span className="asset-option-name">{option.name}</span>
            </span>
          </li>
        )}
      />
      {hint && <p id={hintId} className="auth-hint">{hint}</p>}
    </div>
  );
};

export default AssetSearchField;
