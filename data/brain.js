window.BRAIN = {
 "updated_at": "2026-12-17T02:27:41Z",
 "lessons": [],
 "regime_notes": [
  {
   "regime": "High inflation and high yields (CPI > 5% and 10y > 7%)",
   "description": "Matching years (computed from macro_yearly.json): 1990. Next-year returns (year: return): 1991: +30.5%. Next-year S&P 500 total return averaged +30.5% (1 of 1 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1990
   ]
  },
  {
   "regime": "Recession years (recession_flag = true)",
   "description": "Matching years (computed from macro_yearly.json): 1990, 1991, 2001, 2008, 2009, 2020. Next-year returns (year: return): 1991: +30.5%; 1992: +7.6%; 2002: -22.1%; 2009: +26.5%; 2010: +15.1%; 2021: +28.7%. Next-year S&P 500 total return averaged +14.4% (5 of 6 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1990,
    1991,
    2001,
    2008,
    2009,
    2020
   ]
  },
  {
   "regime": "Zero-rate years (Fed funds year-end < 0.5%)",
   "description": "Matching years (computed from macro_yearly.json): 2008, 2009, 2010, 2011, 2012, 2013, 2014, 2015, 2020, 2021. Next-year returns (year: return): 2009: +26.5%; 2010: +15.1%; 2011: +2.1%; 2012: +16.0%; 2013: +32.4%; 2014: +13.7%; 2015: +1.4%; 2016: +12.0%; 2021: +28.7%; 2022: -18.1%. Next-year S&P 500 total return averaged +13.0% (9 of 10 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    2008,
    2009,
    2010,
    2011,
    2012,
    2013,
    2014,
    2015,
    2020,
    2021
   ]
  },
  {
   "regime": "S&P 500 down years (total return < 0)",
   "description": "Matching years (computed from macro_yearly.json): 1990, 2000, 2001, 2002, 2008, 2018, 2022. Next-year returns (year: return): 1991: +30.5%; 2001: -11.9%; 2002: -22.1%; 2003: +28.7%; 2009: +26.5%; 2019: +31.5%; 2023: +26.3%. Next-year S&P 500 total return averaged +15.6% (5 of 7 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1990,
    2000,
    2001,
    2002,
    2008,
    2018,
    2022
   ]
  },
  {
   "regime": "Deep in-year drawdown (worst drop 20% or more)",
   "description": "Matching years (computed from macro_yearly.json): 2001, 2002, 2008, 2009, 2020, 2022. Next-year returns (year: return): 2002: -22.1%; 2003: +28.7%; 2009: +26.5%; 2010: +15.1%; 2021: +28.7%; 2023: +26.3%. Next-year S&P 500 total return averaged +17.2% (5 of 6 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    2001,
    2002,
    2008,
    2009,
    2020,
    2022
   ]
  },
  {
   "regime": "Short rate above long yield (Fed funds > 10y yield, inversion proxy)",
   "description": "Matching years (computed from macro_yearly.json): 1995, 1998, 2000, 2006, 2007, 2022, 2023. Next-year returns (year: return): 1996: +23.0%; 1999: +21.0%; 2001: -11.9%; 2007: +5.5%; 2008: -37.0%; 2023: +26.3%; 2024: +25.0%. Next-year S&P 500 total return averaged +7.4% (5 of 7 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1995,
    1998,
    2000,
    2006,
    2007,
    2022,
    2023
   ]
  },
  {
   "regime": "Cool inflation and low unemployment (CPI < 2.5% and unemployment < 5%)",
   "description": "Matching years (computed from macro_yearly.json): 1997, 1998, 2016, 2017, 2018, 2019. Next-year returns (year: return): 1998: +28.6%; 1999: +21.0%; 2017: +21.8%; 2018: -4.4%; 2019: +31.5%; 2020: +18.4%. Next-year S&P 500 total return averaged +19.5% (5 of 6 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1997,
    1998,
    2016,
    2017,
    2018,
    2019
   ]
  },
  {
   "regime": "Very strong S&P 500 years (total return > 25%)",
   "description": "Matching years (computed from macro_yearly.json): 1991, 1995, 1997, 1998, 2003, 2009, 2013, 2019, 2021, 2023, 2024. Next-year returns (year: return): 1992: +7.6%; 1996: +23.0%; 1998: +28.6%; 1999: +21.0%; 2004: +10.9%; 2010: +15.1%; 2014: +13.7%; 2020: +18.4%; 2022: -18.1%; 2024: +25.0%; 2025: +17.9%. Next-year S&P 500 total return averaged +14.8% (10 of 11 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1991,
    1995,
    1997,
    1998,
    2003,
    2009,
    2013,
    2019,
    2021,
    2023,
    2024
   ]
  },
  {
   "regime": "High 10-year yield (year-end >= 4.5%, 1990 onward)",
   "description": "Matching years (computed from macro_yearly.json): 1990, 1991, 1992, 1993, 1994, 1995, 1996, 1997, 1998, 1999, 2000, 2001, 2006, 2024. Next-year returns (year: return): 1991: +30.5%; 1992: +7.6%; 1993: +10.1%; 1994: +1.3%; 1995: +37.6%; 1996: +23.0%; 1997: +33.4%; 1998: +28.6%; 1999: +21.0%; 2000: -9.1%; 2001: -11.9%; 2002: -22.1%; 2007: +5.5%; 2025: +17.9%. Next-year S&P 500 total return averaged +12.4% (11 of 14 next years were positive). Small sample, history only, not a forecast.",
   "historical_years": [
    1990,
    1991,
    1992,
    1993,
    1994,
    1995,
    1996,
    1997,
    1998,
    1999,
    2000,
    2001,
    2006,
    2024
   ]
  }
 ]
};
