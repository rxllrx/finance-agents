type Amount = number | null | undefined;

const amountWithoutCurrencyFormatter = new Intl.NumberFormat("en-GB", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const signedAmountFormatter = new Intl.NumberFormat("en-GB", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});

const fractionAsPercentFormatter = new Intl.NumberFormat("en-GB", {
  style: "percent",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const formatFractionAsPercent = (fraction: Amount) =>
  fraction == null ? "—" : fractionAsPercentFormatter.format(fraction);

const formatPercent = (percentValue: Amount) =>
  percentValue == null
    ? "—"
    : `${amountWithoutCurrencyFormatter.format(percentValue)}%`;

const formatAmountWithSignedValue = (amount: Amount) =>
  amount == null ? "—" : signedAmountFormatter.format(amount);

const formatAmountWithoutCurrency = (amount: Amount) =>
  amount == null ? "—" : amountWithoutCurrencyFormatter.format(amount);

const formatAmountWithCurrency = (
  amount: Amount,
  currency: string | null | undefined,
) => {
  if (amount == null) return "—";
  // Intl.NumberFormat throws without a currency code, so fall back to a plain amount.
  if (!currency) return formatAmountWithoutCurrency(amount);

  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency,
  }).format(amount);
};

const filingNumberFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 4,
});

const filingDollarFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 0,
  maximumFractionDigits: 4,
});

// Scaled dollar units the model may write, such as "USD millions".
const dollarScaleWords: Record<string, string> = {
  "USD thousands": "thousand",
  "USD millions": "million",
  "USD billions": "billion",
};

// Dollar units read as "$83,055 million"; other units, such as shares, are kept as written.
const formatFilingValue = (value: number, unit: string | null) => {
  if (unit === "USD") return filingDollarFormatter.format(value);
  if (unit === "USD/shares") {
    return `${filingDollarFormatter.format(value)} per share`;
  }
  if (unit && unit in dollarScaleWords) {
    return `${filingDollarFormatter.format(value)} ${dollarScaleWords[unit]}`;
  }
  const formattedNumber = filingNumberFormatter.format(value);
  return unit ? `${formattedNumber} ${unit}` : formattedNumber;
};

// Filing dates are calendar dates, so they are formatted in UTC to avoid a day shift.
const filingDateFormatter = new Intl.DateTimeFormat("en-US", {
  year: "numeric",
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

// A null start date marks an instant balance, reported as of the end date.
const formatFilingPeriod = (startDate: string | null, endDate: string) =>
  startDate
    ? filingDateFormatter.formatRange(new Date(startDate), new Date(endDate))
    : `as of ${filingDateFormatter.format(new Date(endDate))}`;

// XBRL concept names are CamelCase, such as PaymentsToAcquirePropertyPlantAndEquipment.
const describeConcept = (concept: string) => {
  const words = concept.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

// A summary claim is the model's point followed by the sentence it quotes in double quotes.
const splitClaimQuotation = (
  claimText: string,
): { point: string; quotation: string | null } => {
  const quotationMatch = claimText.match(/["“]([\s\S]+)["”]/);
  if (!quotationMatch || quotationMatch.index === undefined) {
    return { point: claimText, quotation: null };
  }
  const textBeforeQuotation = claimText
    .slice(0, quotationMatch.index)
    .trim()
    .replace(/[:,]$/, "");
  const textAfterQuotation = claimText
    .slice(quotationMatch.index + quotationMatch[0].length)
    .trim();
  return {
    point: textBeforeQuotation || textAfterQuotation,
    quotation: quotationMatch[1],
  };
};

const relativeTimeFormatter = new Intl.RelativeTimeFormat("en-US", {
  numeric: "auto",
});

// Largest unit first, with its length in seconds.
const relativeTimeUnits: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60],
];

// Reads as "2 minutes ago", "1 hour ago" or "yesterday".
const formatRelativeTime = (isoTime: string) => {
  const secondsAgo = (Date.now() - new Date(isoTime).getTime()) / 1000;
  for (const [unit, unitSeconds] of relativeTimeUnits) {
    if (secondsAgo >= unitSeconds) {
      return relativeTimeFormatter.format(
        -Math.floor(secondsAgo / unitSeconds),
        unit,
      );
    }
  }
  return "just now";
};

export {
  describeConcept,
  formatRelativeTime,
  splitClaimQuotation,
  formatFilingPeriod,
  formatFilingValue,
  formatAmountWithCurrency,
  formatAmountWithoutCurrency,
  formatAmountWithSignedValue,
  formatFractionAsPercent,
  formatPercent,
};
