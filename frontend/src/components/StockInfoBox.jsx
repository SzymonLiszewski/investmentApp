import { marketFetch } from '../api/client';
import React from 'react';
import './styles/StockInfoBox.css';
import { Link } from 'react-router-dom';
import { useEffect, useState } from 'react';
import downtrend from '../assets/downtrend.png';
import uptrend from '../assets/uptrend.png';

const StockInfoBox = ({ name, price, change, ticker }) => {
  let [CurrentPrice, setCurrentPrice] = useState(0)
    let [PriceChange, setPriceChange] = useState(0)

    let getData = async () =>{
      let response = await marketFetch(`/api/basic/${ticker}/`)
      if (response.status === 429) return;
      let data = await response.json()
      setCurrentPrice(data['Current Price'])
      setPriceChange(data['Percent Change'])
  }

  useEffect(()=>{
    getData()
}, [])
  return (
    <Link to={`/analysis2/${ticker}`} className="stock-info-box">

      <h3 style = {{color: parseFloat(PriceChange) >=0 ? '#3ae307' : 'red'}}>{name}</h3>
      <p style = {{color: parseFloat(PriceChange) >=0 ? '#3ae307' : 'red'}}>Price: ${CurrentPrice.toFixed(2)}</p>
      <p style = {{color: parseFloat(PriceChange) >=0 ? '#3ae307' : 'red'}} id="change">Change: {PriceChange.toFixed(2)}%</p>
      <img src={parseFloat(PriceChange) >=0 ? uptrend : downtrend} id='trendIcon'></img>

    </Link>
  );
};

export default StockInfoBox;
