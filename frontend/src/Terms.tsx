import { useState } from 'react';
import './terms.css';

type Term = {
  name: string;
  definition: string;
  aliases?: string;
};

const groups: { title: string; terms: Term[] }[] = [
  {
    title: 'Economic growth and spending',
    terms: [
      { name: 'Gross domestic product (GDP)', definition: 'The value of all finished goods and services produced within a country over a period.' },
      { name: 'Real GDP growth', definition: 'How much economic output grew or shrank after removing the effect of changing prices.' },
      { name: 'Estimated real GDP growth (y/y)', definition: 'An estimate of how much output changed since the same quarter a year earlier, based on published quarterly growth rates.' },
      { name: 'Nominal GDP growth', definition: 'How much the dollar value of economic output changed, including the effect of changing prices.' },
      { name: 'GDP estimates', definition: 'The advance estimate is the first look at a quarter. The second and third estimates incorporate more information as it becomes available.' },
      { name: 'Real final sales to private domestic purchasers', definition: 'Household spending plus private business and housing investment, adjusted for changes in prices. It helps show demand from households and businesses.' },
      { name: 'Real gross domestic income (GDI)', definition: 'An inflation-adjusted measure of the income earned from U.S. production, including wages and profits.' },
      { name: 'Gross domestic purchases prices', definition: 'How prices change for goods and services bought by U.S. households, businesses and governments, including imports.' },
      { name: 'Personal income', definition: 'Income people receive from sources such as pay, investments and government benefits.' },
      {
        name: 'Personal spending and real personal spending',
        definition: 'Personal spending is what people spend on goods and services. Real spending removes price changes so you can see whether people are buying more or less.',
        aliases: 'personal consumption expenditures pce',
      },
    ],
  },
  {
    title: 'Prices and inflation',
    terms: [
      { name: 'Inflation', definition: 'A rise in prices overall over time. If inflation falls but stays above zero, prices are still rising, just more slowly.' },
      { name: 'Consumer Price Index (CPI)', definition: 'Tracks how prices change for a basket of goods and services typically bought by urban consumers.' },
      { name: 'Producer Price Index (PPI)', definition: 'Tracks how selling prices change for U.S. producers. The final demand index covers goods and services sold to end buyers.' },
      {
        name: 'Final demand goods and services PPI',
        definition: 'Two parts of producer inflation. Goods measures prices for physical products, while services measures prices for activities such as transportation and retailing.',
        aliases: 'final demand goods ppi final demand services ppi',
      },
      {
        name: 'Personal Consumption Expenditures Price Index (PCE)',
        definition: 'Tracks prices for goods and services people consume, including some items paid for on their behalf, such as health care. The Fed uses it to gauge inflation.',
        aliases: 'pce price index',
      },
      { name: 'Headline inflation', definition: 'The price change for everything included in a given index, including food and energy.', aliases: 'headline cpi headline ppi headline pce' },
      { name: 'Core CPI and core PCE', definition: 'Versions of CPI and PCE that exclude food and energy, whose prices often swing sharply.' },
      {
        name: 'PPI less food, energy, and trade services',
        definition: 'A producer-price measure that also leaves out changes in wholesale and retail margins. It can help show underlying price trends.',
        aliases: 'core ppi',
      },
    ],
  },
  {
    title: 'Jobs and wages',
    terms: [
      { name: 'Nonfarm payrolls (NFP)', definition: 'Counts jobs on U.S. payrolls outside farming. The monthly headline shows how many jobs were added or lost.' },
      { name: 'Private, manufacturing, and government payrolls', definition: 'Payroll jobs grouped by employer. Manufacturing is part of the private sector, so these figures cannot all be added together.', aliases: 'private payrolls manufacturing payrolls government payrolls' },
      { name: 'Unemployment rate', definition: 'The share of the labor force who are out of work and either looking for a job or on temporary layoff.' },
      { name: 'Labor force participation rate', definition: 'The share of the civilian population age 16 or older outside institutions who are working or looking for work.', aliases: 'labour force participation rate' },
      { name: 'Average hourly earnings', definition: 'Average pay per hour for private-sector payroll employees, before adjusting for inflation.' },
      { name: 'JOLTS job openings', definition: 'The Job Openings and Labor Turnover Survey counts vacant positions on the last business day of the month.' },
      { name: 'Job openings rate', definition: 'Vacant positions as a percentage of all filled and vacant jobs combined.' },
      { name: 'Hires, quits, layoffs, and separations', definition: 'Hires join payrolls. Separations include people who quit by choice, people let go by their employer, and people who leave for other reasons.', aliases: 'discharges turnover' },
    ],
  },
  {
    title: 'The Fed and Treasury markets',
    terms: [
      { name: 'Federal Reserve (Fed)', definition: 'The U.S. central bank. Its monetary policy aims for stable prices and maximum employment.' },
      { name: 'Federal Open Market Committee (FOMC)', definition: 'The Fed committee that sets monetary policy, including the target for overnight interest rates.' },
      { name: 'Federal funds rate target range', definition: 'The range the Fed aims for on the overnight rate that banks and other eligible institutions pay to borrow reserve balances from each other.', aliases: 'policy rate fed funds' },
      { name: 'FOMC statement and minutes', definition: 'The statement announces the decision. The minutes, released later, summarize the discussion that led to it.' },
      { name: 'Summary of Economic Projections (SEP)', definition: 'Fed officials’ individual outlooks for growth, unemployment, inflation, and interest rates. The dot plot shows their individual rate projections.', aliases: 'fed projections dot plot' },
      { name: 'Treasury yield', definition: 'An annual rate of return implied by the price of U.S. government debt. When a bond’s price falls, its yield rises.' },
      { name: 'Treasury par yield', definition: 'The annual interest rate a Treasury security of a given maturity would pay if it sold at face value. Macro Terminal uses the daily rates published by the U.S. Treasury.' },
      { name: 'Maturity', definition: 'How long until the debt is repaid. The 2Y, 10Y and 30Y labels mean two, ten and thirty years.' },
      { name: 'Yield curve', definition: 'A chart of Treasury yields for different maturities on the same date.' },
      { name: '10-year minus 2-year spread', definition: 'The 10-year Treasury yield minus the 2-year yield. The spread is negative when the longer-term yield is lower.', aliases: '10y 2y 10y–2y 2s10s yield curve inversion' },
      { name: 'Basis point (bp)', definition: 'One hundredth of a percentage point. A yield rising from 4.00% to 4.25% is up 25 basis points.', aliases: 'basis points bps' },
      { name: 'Daily move and intraday reaction', definition: 'A daily move compares published observations on different days. An intraday reaction measures a move within the day around the time of an announcement.', aliases: 'market reaction end of day' },
    ],
  },
  {
    title: 'Reading a release',
    terms: [
      { name: 'Reporting period and release date', definition: 'The reporting period is when the activity happened. The release date is when the agency published the figures.' },
      { name: 'Actual', definition: 'The value the official source reported for the period.' },
      { name: 'Consensus forecast', definition: 'A summary of what forecasters expected before the release. It appears only when a sourced forecast is available.' },
      { name: 'Previous and revised', definition: 'Previous shows the earlier period’s figure quoted in the bulletin. Revised shows its updated value when the bulletin gives both.', aliases: 'revision revisions prior period' },
      { name: 'Economic surprise', definition: 'The actual result minus the consensus forecast. It stays blank when the forecast is unavailable.' },
      { name: 'Standardized surprise', definition: 'How unusual a surprise was compared with earlier surprises for the same measure. A value of 2 means it was two standard deviations above the past average.', aliases: 'z-score z score' },
      { name: 'Vintage', definition: 'The version of a number published on a particular date, such as the first or second estimate of the same quarter’s GDP.' },
      { name: 'Change from prior estimate', definition: 'The change between two published estimates for the same reporting period. For example, a second estimate of 3.4% after a first estimate of 3.0% is up 0.4 percentage points.', aliases: 'same-period revision' },
      { name: 'Awaiting release and published', definition: 'Awaiting release means the scheduled time passed and Macro Terminal is still waiting for verified figures. Published means the official figures and a research brief are available.' },
      { name: 'Market impact', definition: 'Macro Terminal’s high, medium, or low rating of how closely investors typically watch a scheduled release.' },
    ],
  },
  {
    title: 'Time periods and statistics',
    terms: [
      { name: 'Month over month (m/m)', definition: 'Compares a figure with the immediately preceding month.', aliases: 'mom' },
      { name: 'Quarter over quarter (q/q)', definition: 'Compares a figure with the immediately preceding quarter.', aliases: 'qoq' },
      { name: 'Year over year (y/y)', definition: 'Compares a figure with the same month or quarter a year earlier.', aliases: 'yoy annual change' },
      { name: 'Annualized', definition: 'Expresses a short period’s pace as a yearly rate. For example, annualized quarterly GDP growth assumes that the quarter’s pace repeats for four quarters.', aliases: 'annualized growth saar' },
      { name: 'Seasonally adjusted and unadjusted', definition: 'Seasonal adjustment removes predictable patterns, such as holiday hiring. Unadjusted figures include those patterns.', aliases: 'seasonal adjustment sa nsa' },
      { name: 'Percentage point (pp)', definition: 'The difference between two percentages. Unemployment rising from 4% to 5% is a rise of 1 percentage point.', aliases: 'percentage points' },
      { name: 'Reported in thousands', definition: 'Multiply the displayed number by 1,000. For example, 165 on a payrolls release means 165,000 jobs.', aliases: 'thousands of jobs thousands of openings' },
      { name: 'Rolling average', definition: 'The average of the most recent readings. It updates as new data arrives and older readings drop out.', aliases: 'moving average trailing sample' },
      { name: 'Sample range', definition: 'The lowest and highest readings in the group shown.' },
      { name: 'Standard deviation', definition: 'How spread out the readings are around their average. A larger value means they vary more.', aliases: 'std deviation stdev dispersion' },
      { name: 'Percentile', definition: 'Where a reading ranks against previous readings. The 75th percentile means the figure is higher than roughly three-quarters of them.' },
      { name: 'Correlation', definition: 'Shows how closely two measures tend to move together or in opposite directions. Other evidence is needed to establish cause and effect.', aliases: 'pearson' },
    ],
  },
];

function normalize(text: string) {
  return text.toLowerCase().replace(/\b([mqy])\/\1\b/g, '$1o$1').replace(/[^a-z0-9]+/g, ' ').trim();
}

export default function Terms() {
  const [query, setQuery] = useState('');
  const words = normalize(query).split(' ').filter(Boolean);
  const matches = groups.map(group => ({
    ...group,
    terms: group.terms.filter(term => {
      const searchable = normalize(`${group.title} ${term.name} ${term.definition} ${term.aliases ?? ''}`);
      return words.every(word => word.length < 3
        ? searchable.split(' ').includes(word)
        : searchable.includes(word));
    }),
  })).filter(group => group.terms.length);
  const count = matches.reduce((total, group) => total + group.terms.length, 0);

  return <section className="terms-page" aria-labelledby="terms-title">
    <div className="title-row">
      <div>
        <h1 id="terms-title">Terms</h1>
        <p>Plain-language definitions for the figures and reports in Macro Terminal.</p>
      </div>
    </div>
    <div className="terms-search">
      <label htmlFor="term-search">Search terms</label>
      <input id="term-search" type="search" value={query} onChange={event => setQuery(event.target.value)}
        placeholder="GDP, basis points, or revision" />
    </div>
    {words.length > 0 && <p className="terms-status" role="status">
      {count === 1 ? '1 matching term' : count > 1 ? `${count} matching terms` : 'No matching terms'}
    </p>}
    <div className="terms-list">
      {matches.map(group => <section key={group.title} className="card terms-group"
        aria-label={group.title}>
        <h2>{group.title}</h2>
        <dl>
          {group.terms.map(term => <div key={term.name}>
            <dt>{term.name}</dt>
            <dd>{term.definition}</dd>
          </div>)}
        </dl>
      </section>)}
    </div>
  </section>;
}
