'use strict';

module.exports = function render(place, today, setting, phase, value, via, daily) {
  const useF = setting === 'F' || (setting === 'auto' && place.country === 'US');
  const degrees = c => {
    const rounded = Math.round(Number(c));
    return useF ? Math.round(rounded * 9 / 5 + 32) : rounded;
  };
  const dates = (daily?.time || []).filter(date => date > today);
  const days = dates.slice(0, 3).map((day, i) => [
    day, degrees(daily.temperature_2m_min?.[i]), degrees(daily.temperature_2m_max?.[i]),
  ]);
  return { name: place.name, phase, unit: useF ? 'F' : 'C',
    current: value == null ? null : degrees(value), via, days };
};
