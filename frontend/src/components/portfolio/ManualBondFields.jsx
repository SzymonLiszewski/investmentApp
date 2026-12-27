/* eslint-disable react/prop-types */
import { SelectInput, TextInput } from './FormControls';

const BOND_TYPES = [
  ['OS', 'OS - Obligacje Skarbowe'],
  ['OTS', 'OTS - Obligacje Trzymiesięczne'],
  ['EDO', 'EDO - Emerytalne Obligacje Długoterminowe'],
  ['ROR', 'ROR - Obligacje Rocznie Oprocentowane'],
  ['DOR', 'DOR - Obligacje Dwuletnie Oprocentowane Zmiennie'],
  ['TOS', 'TOS - Obligacje Trzyletnie Oprocentowane Stałe'],
  ['COI', 'COI - Obligacje Czteroletnie Oprocentowane Indeksowane'],
  ['ROS', 'ROS - Obligacje Rocznie Oprocentowane Stałe'],
  ['ROD', 'ROD - Obligacje Rocznie Oprocentowane Dwuletnie'],
];

const RATE_TYPES = [
  ['fixed', 'Fixed'],
  ['variable_wibor', 'Variable (WIBOR)'],
  ['indexed_inflation', 'Indexed (Inflation)'],
];

/** Fields describing a bond that is not in the database. */
const ManualBondFields = ({ name, onNameChange, bond, onBondChange }) => {
  const field = (key) => ({
    value: bond[key],
    onChange: (value) => onBondChange({ ...bond, [key]: value }),
  });

  return (
    <>
      <SelectInput
        label="Bond Type"
        placeholder="Choose…"
        options={BOND_TYPES}
        required
        {...field('type')}
      />
      <TextInput label="Name" required value={name} onChange={onNameChange} />
      <div className="asset-row">
        <TextInput label="Bond Series (optional)" placeholder="e.g. OS0424" {...field('series')} />
        <TextInput label="Maturity Date" type="date" required {...field('maturityDate')} />
      </div>
      <div className="asset-row">
        <SelectInput label="Interest Rate Type" options={RATE_TYPES} {...field('rateType')} />
        <TextInput
          label="Face Value (PLN)"
          type="number"
          step="0.01"
          min="0"
          {...field('faceValue')}
        />
      </div>

      {bond.rateType === 'fixed' && (
        <TextInput
          label="Interest Rate (%)"
          type="number"
          step="0.01"
          min="0"
          required
          {...field('interestRate')}
        />
      )}
      {bond.rateType === 'variable_wibor' && (
        <TextInput
          label="WIBOR Margin (%)"
          type="number"
          step="0.01"
          required
          hint="Margin added to WIBOR rate"
          {...field('wiborMargin')}
        />
      )}
      {bond.rateType === 'indexed_inflation' && (
        <div className="asset-row">
          <TextInput
            label="Base Interest Rate (%)"
            type="number"
            step="0.01"
            min="0"
            hint="First period only (optional)"
            {...field('baseInterestRate')}
          />
          <TextInput
            label="Inflation Margin (%)"
            type="number"
            step="0.01"
            required
            hint="Added to the inflation rate"
            {...field('inflationMargin')}
          />
        </div>
      )}
    </>
  );
};

export default ManualBondFields;
