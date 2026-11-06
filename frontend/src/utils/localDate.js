// The user's LOCAL calendar date as YYYY-MM-DD. new Date().toISOString() is UTC and is a day behind in Tanzania
// (UTC+3) between 00:00 and 03:00 (KI-19); the unit endpoints expect the date the user actually sees.
export const localDate = (d = new Date()) => {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
