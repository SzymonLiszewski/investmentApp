/* eslint-disable react/prop-types */
import { useId } from 'react';

/** Labelled input styled like the login form; extra props go to the <input>. */
export const TextInput = ({ label, hint, onChange, ...inputProps }) => {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className="asset-field">
      <label className="asset-label" htmlFor={id}>{label}</label>
      <input
        {...inputProps}
        id={id}
        className="auth-input"
        aria-describedby={hint ? hintId : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && <p id={hintId} className="auth-hint">{hint}</p>}
    </div>
  );
};

/** Labelled native select. `options` is a list of [value, label] pairs. */
export const SelectInput = ({ label, options, placeholder, onChange, ...selectProps }) => {
  const id = useId();
  return (
    <div className="asset-field">
      <label className="asset-label" htmlFor={id}>{label}</label>
      <select
        {...selectProps}
        id={id}
        className="auth-input asset-select"
        onChange={(e) => onChange(e.target.value)}
      >
        {placeholder && <option value="" disabled>{placeholder}</option>}
        {options.map(([value, text]) => (
          <option key={value} value={value}>{text}</option>
        ))}
      </select>
    </div>
  );
};

/** Radio group drawn as a segmented switch. `options` as in SelectInput. */
export const SegmentedControl = ({ label, options, value, onChange }) => {
  const name = useId();
  return (
    <fieldset className="asset-segmented">
      <legend className="asset-label">{label}</legend>
      <div className="asset-segments">
        {options.map(([optionValue, text]) => (
          <label key={optionValue} className="asset-segment">
            <input
              type="radio"
              name={name}
              value={optionValue}
              checked={value === optionValue}
              onChange={() => onChange(optionValue)}
            />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
};
