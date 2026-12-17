function shortageBand(probability) {
  const p = Number(probability);
  if (p >= 0.5) return {level: 'high', color: '#d9534f', label: 'Shortage likely'};
  if (p >= 0.25) return {level: 'medium', color: '#e8a33d', label: 'Possible shortage'};
  return {level: 'low', color: '#3f9d78', label: 'No shortage expected'};
}
